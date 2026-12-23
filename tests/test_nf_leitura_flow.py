"""Ler NF → conferir → lançar no pré-cadastro (24/11/2026), pelas rotas reais em banco SQLite.

O DANFE de exemplo tem texto no PDF (lido sem OCR, rápido). O cadastro de teste tem um item com o mesmo
código de uma linha da NF (DISJUNTOR) e outro de nome parecido (FITA ISOLANTE). No lançamento:
- linha ligada a item existente: linha na NF e entrada no estoque;
- linha "Item novo": item criado em PRÉ-CADASTRO (origem nf) e ligado à linha da NF;
- vínculo fornecedor + código do produto guardado para a próxima NF.
"""
from pathlib import Path

import pytest
from flask import Flask
from flask_login import LoginManager
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem, Item, NFItemVinculo, NFLeitura, Usuario
from galint_flask.views import inventory, nf, nf_leitura
from tests.danfe_sample import ACCESS_KEY, SUPPLIER_CNPJ, build_danfe_pdf


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def client(tmp_path, monkeypatch):
    import galint_flask

    templates = str(Path(galint_flask.__file__).parent / "templates")
    app = Flask(__name__, instance_path=str(tmp_path), template_folder=templates)  # página de impressão
    app.config.update(
        SECRET_KEY="nf-leitura-flow",
        TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        GALINT_DISABLE_BACKGROUND_SERVICES=True,
    )
    from galint_flask.services import notification_router

    monkeypatch.setattr(notification_router.NotificationRouterService, "route_item_created", staticmethod(lambda *args, **kwargs: None))
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add(Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True))
        db.session.add(Item(codigo_item="7891234567895", descricao="DISJUNTOR DIN MONOPOLAR 20A", unidade="Unidade", categoria="Material Elétrico", marca="SCHNEIDER", setor="ALMOXARIFADO"))
        db.session.add(Item(codigo_item="FITA001", descricao="FITA ISOLANTE 19MM 20M", unidade="Unidade", categoria="Material Elétrico", marca="3M", setor="ALMOXARIFADO"))
        db.session.commit()
        manager = LoginManager(app)
        manager.request_loader(lambda request: db.session.get(Usuario, "9001"))
        app.register_blueprint(inventory.blueprint)
        app.register_blueprint(nf_leitura.blueprint)
        # 17/12/2026: lançar uma NF com itens novos leva para a aba Pré-cadastrados dos Documentos Fiscais
        # (antes era um modal na página de Itens), então o blueprint das notas precisa existir aqui.
        app.register_blueprint(nf.blueprint)
        client = app.test_client()
        yield client
        db.session.remove()


_COPIAS = iter(range(1, 10_000))


def _send_sample(client, data=None):
    """Envia o DANFE de exemplo. Sem `data`, cada envio é um ARQUIVO diferente da mesma NF (o reportlab grava a
    hora no PDF, e dois no mesmo segundo sairiam iguais: a marca no fim deixa cada cópia diferente)."""
    from io import BytesIO

    if data is None:
        data = build_danfe_pdf() + f"\n%copia {next(_COPIAS)}\n".encode()
    response = client.post("/nf/leitura/enviar", data={"arquivos": (BytesIO(data), "nf 12345.pdf")}, content_type="multipart/form-data")
    assert response.status_code == 302
    return NFLeitura.query.order_by(NFLeitura.id.desc()).first()


def _flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get("_flashes", [])]


def _documento_sem_leitura():
    """NF que entrou no GALINT por Documentos Fiscais (sem arquivo lido): mesma chave do DANFE de exemplo."""
    documento = DocumentoEntradaEstoque(tipo_documento="nf", numero_documento="12345", chave_acesso=ACCESS_KEY)
    db.session.add(documento)
    db.session.commit()
    return documento


def _launch_form(reading, overrides=None):
    from galint_flask.services.nf_leitura_service import load_result

    result = load_result(reading)
    form = {
        "numero": "12345",
        "chave": ACCESS_KEY,
        "cnpj": SUPPLIER_CNPJ,
        "fornecedor": "FERRAGENS SAO JOSE LTDA",
        "data_emissao": "2026-11-18",
        "data_recebimento": "2026-11-19",
    }
    for item in result["itens"]:
        n = item["n"]
        form.update(
            {
                f"incluir_{n}": "1",
                f"acao_{n}": item["acao"],
                f"descricao_{n}": item["descricao"],
                f"unidade_{n}": item["unidade"],
                f"quantidade_{n}": str(item["quantidade"]).replace(".", ","),
                f"valor_unitario_{n}": str(item["valor_unitario"]).replace(".", ","),
            }
        )
    form.update(overrides or {})
    return form


def test_reading_suggests_galint_items(client):
    reading = _send_sample(client)
    from galint_flask.services.nf_leitura_service import load_result

    result = load_result(reading)
    assert reading.status == "lida" and reading.fonte == "texto_pdf"
    assert reading.numero_documento == "12345" and reading.valor_total == 1501.9
    items = {item["n"]: item for item in result["itens"]}
    assert len(items) == 6
    assert items[2]["acao"] == "7891234567895"  # mesmo código do item
    assert items[2]["sugestoes"][0]["motivo"] == "mesmo código"
    assert "FITA001" in [suggestion["codigo"] for suggestion in items[4]["sugestoes"]]  # nome parecido
    assert items[1]["acao"] == "novo"


def test_launch_sends_new_items_to_pre_registration(client):
    reading = _send_sample(client)
    response = client.post(f"/nf/leitura/{reading.id}/lancar", data=_launch_form(reading, {"acao_4": "outro", "outro_4": "FITA001", "incluir_6": ""}))

    assert response.status_code == 302
    # 17/12/2026: os pré-cadastrados viraram aba dos Documentos Fiscais (antes, modal na página de Itens).
    assert response.headers["Location"].endswith("/nf/pre-cadastrados?numero=12345")
    with client.session_transaction() as session:
        messages = [message for _, message in session.get("_flashes", [])]
    assert "NF 12345 lançada: 3 item(ns) novo(s) no pré-cadastro e 2 com entrada no estoque." in messages, messages
    assert not [message for message in messages if "falhou" in message or "não foi registrado" in message], messages

    document = DocumentoEntradaEstoque.query.one()
    assert document.chave_acesso == ACCESS_KEY
    lines = DocumentoEntradaEstoqueItem.query.order_by(DocumentoEntradaEstoqueItem.id_documento_item).all()
    assert len(lines) == 5  # o item 6 ficou desmarcado
    new_items = Item.query.filter(Item.pre_cadastro_pendente.is_(True)).all()
    assert sorted(item.descricao for item in new_items) == [
        "CABO FLEXIVEL 2,5MM AZUL ROLO 100M",
        "LUVA NITRILICA AZUL TAMANHO G CAIXA COM 100 UNIDADES",
        "TINTA ACRILICA FOSCA BRANCO 18L",
    ]
    assert all(item.pre_cadastro_origem == "nf" and item.pre_cadastro_documento_item_id for item in new_items)
    assert all(item.codigo_item.startswith("2") for item in new_items)  # código interno (o da NF não é EAN)
    assert db.session.get(Item, "FITA001").pre_cadastro_pendente in (False, None)
    # Última compra no item (25/11/2026: o cloro ficou na NF 3740 depois de a 3891 ser lançada pelo Ler NF).
    disjuntor = db.session.get(Item, "7891234567895")
    assert (disjuntor.preco_compra_documento, disjuntor.preco_compra_chave_acesso) == ("12345", ACCESS_KEY)
    assert (disjuntor.preco_compra_data_emissao.isoformat(), disjuntor.preco_compra_data_recebimento.isoformat()) == ("2026-11-18", "2026-11-19")
    assert disjuntor.preco_compra_fonte == "compra_nf" and disjuntor.preco_compra_unitario > 0
    links = {row.codigo_fornecedor: row.codigo_item for row in NFItemVinculo.query.all()}
    assert links["000555"] == "FITA001" and links["7891234567895"] == "7891234567895"
    assert db.session.get(NFLeitura, reading.id).status == "lancada"


def test_nf_ean_is_saved_on_item_and_google_search_uses_nf_identifiers(client, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from galint_flask.services import nf_leitura_service as service
    from galint_flask.services.nf_leitura_service import load_result
    from galint_flask.views import nf_leitura as view

    reading = _send_sample(client)
    result = load_result(reading)
    result["itens"][0]["descricao"] += " - EAN 7891234567895"
    service._save_result(reading, result)
    db.session.commit()

    rendered = {}
    monkeypatch.setattr(view, "render_template", lambda _template, **context: (rendered.update(context), "ok")[1])
    response = client.get(f"/nf/leitura/{reading.id}")
    assert response.get_data(as_text=True) == "ok"
    line = next(item for item in rendered["items"] if item["n"] == 1)
    query = parse_qs(urlsplit(line["google_search_url"]).query)["q"][0]
    assert "CABO FLEXIVEL 2,5MM AZUL ROLO 100M" in query
    assert "NCM 85444900" in query and "EAN 7891234567895" in query and "código 000123" in query

    response = client.post(
        f"/nf/leitura/{reading.id}/lancar",
        data=_launch_form(reading, {"descricao_1": "CABO FLEXIVEL 2,5MM AZUL ROLO 100M"}),
    )
    assert response.status_code == 302
    item = Item.query.filter_by(ean="7891234567895").one()
    assert item.pre_cadastro_pendente is True
    assert item.to_dict()["ean"] == "7891234567895"


def test_nf_ean_finds_existing_item_by_ean_in_search_stock_and_launch(client, monkeypatch):
    from galint_flask.services import nf_leitura_service as service
    from galint_flask.views import nf_leitura as view

    db.session.add(Item(
        codigo_item="SIFAO001",
        descricao="SIFÃO AJUSTÁVEL",
        unidade="Unidade",
        categoria="Hidráulica",
        setor="ALMOXARIFADO",
        ean="7898482242246",
    ))
    db.session.commit()
    reading = _send_sample(client)
    result = service.load_result(reading)
    result["itens"][0]["descricao"] += " - EAN 7898482242246"
    service._save_result(reading, result)
    db.session.commit()

    refreshed = service.load_result(reading)
    service.suggest_catalog_items(refreshed)
    assert refreshed["itens"][0]["acao"] == "SIFAO001"
    assert refreshed["itens"][0]["sugestoes"][0]["descricao"] == "SIFÃO AJUSTÁVEL"
    rendered = {}
    monkeypatch.setattr(view, "render_template", lambda _template, **context: (rendered.update(context), "ok")[1])
    page = client.get(f"/nf/leitura/{reading.id}")
    assert page.get_data(as_text=True) == "ok"
    assert [item["n"] for item in rendered["items"][:2]] == [1, 2]

    search = client.get("/nf/leitura/itens?q=7898482242246")
    assert search.status_code == 200
    assert search.get_json()[0]["codigo"] == "SIFAO001"
    assert search.get_json()[0]["descricao"] == "SIFÃO AJUSTÁVEL"

    stock = client.get("/nf/leitura/estoque/7898482242246")
    assert stock.status_code == 200
    assert stock.get_json()["codigo"] == "SIFAO001"

    form = _launch_form(reading, {
        "acao_1": "outro",
        "outro_1": "7898482242246",
        **{f"incluir_{n}": "" for n in range(2, 7)},
    })
    response = client.post(f"/nf/leitura/{reading.id}/lancar", data=form)
    assert response.status_code == 302
    assert not [message for message in _flashes(client) if "item do GALINT não encontrado" in message]
    assert DocumentoEntradaEstoqueItem.query.one().codigo_item == "SIFAO001"


def test_same_nf_cannot_be_launched_twice(client):
    reading = _send_sample(client)
    client.post(f"/nf/leitura/{reading.id}/lancar", data=_launch_form(reading))

    again = client.post(f"/nf/leitura/{reading.id}/lancar", data=_launch_form(reading))
    assert again.status_code == 302 and again.headers["Location"].endswith(f"/nf/leitura/{reading.id}")
    second = _send_sample(client)
    from galint_flask.services.nf_leitura_service import load_result

    assert load_result(second)["ja_lancada"]["numero"] == "12345"
    assert second.status == "duplicada"
    blocked = client.post(f"/nf/leitura/{second.id}/lancar", data=_launch_form(second))
    messages = _flashes(client)
    assert blocked.headers["Location"].endswith(f"/nf/leitura/{second.id}")
    assert any("NF 12345" in message and "já consta no sistema" in message for message in messages), messages
    assert DocumentoEntradaEstoque.query.count() == 1


def test_nf_already_in_galint_is_kept_as_the_physical_nf(client):
    """Pedido do usuário (25/11/2026): NF que já existe vira a prova da NF física, para ver e imprimir;
    não abre conferência nem lança de novo. Desde 26/11/2026, uma segunda cópia avisa que já consta."""
    from galint_flask.views.nf_leitura import nf_fisica

    document = _documento_sem_leitura()
    copy = _send_sample(client)
    assert (copy.status, copy.documento_id, copy.numero_documento) == ("arquivada", document.id_documento, "12345")
    review = client.get(f"/nf/leitura/{copy.id}")
    assert review.status_code == 302 and review.headers["Location"].endswith("/nf/leitura/uploads")  # 09/12/2026: volta para Uploads NFs
    assert DocumentoEntradaEstoqueItem.query.count() == 0

    again = _send_sample(client)
    assert again.status == "duplicada" and "NF 12345" in again.mensagem and "já consta no sistema" in again.mensagem
    with client.application.test_request_context():
        assert [row.id for row in nf_fisica(document.id_documento)] == [copy.id]
        assert nf_fisica(None) == [] and nf_fisica(document.id_documento + 1) == []

    printed = client.get(f"/nf/leitura/{copy.id}/imprimir")
    assert printed.status_code == 200
    assert f'<iframe id="nf" src="/nf/leitura/{copy.id}/arquivo"' in printed.get_data(as_text=True)
    assert client.get(f"/nf/leitura/{copy.id}/arquivo").data[:4] == b"%PDF"


def test_reading_waiting_for_review_becomes_proof_when_the_nf_enters_first(client):
    """Leitura pronta para conferir cuja NF entrou depois por Documentos Fiscais: ao abrir, vira a NF física."""
    first = _send_sample(client)
    assert first.status == "lida"
    _documento_sem_leitura()

    response = client.get(f"/nf/leitura/{first.id}")
    assert response.status_code == 302 and response.headers["Location"].endswith("/nf/leitura/uploads")
    assert "NF 12345 já está no GALINT: o arquivo ficou guardado como NF física." in _flashes(client)
    assert db.session.get(NFLeitura, first.id).status == "arquivada"
    assert DocumentoEntradaEstoque.query.count() == 1


def _pdf_de_varias_nfs(*numeros):
    import io

    import pypdfium2 as pdfium

    novo = pdfium.PdfDocument.new()
    for numero in numeros:
        novo.import_pages(pdfium.PdfDocument(build_danfe_pdf(numero)))
    saida = io.BytesIO()
    novo.save(saida)
    return saida.getvalue()


def _enviar(client, data, nome):
    from io import BytesIO

    return client.post("/nf/leitura/enviar", data={"arquivos": (BytesIO(data), nome)}, content_type="multipart/form-data")


def _pdf_relatorio_qualquer(paginas=3):
    """Um PDF que NÃO é nota fiscal: várias páginas só com números soltos, sem chave de acesso, CNPJ ou itens."""
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    _, altura = A4
    for n in range(paginas):
        page.setFont("Helvetica", 10)
        page.drawString(40, altura - 40, f"RELATORIO DOUGLAS - PAGINA {n + 1}")
        y = altura - 70
        for linha in range(20):
            page.drawString(40, y, f"{5280022 + linha * 7} {789000010 + linha} {100902712 + linha * 3} {85702642 + linha}")
            y -= 18
        page.showPage()
    page.save()
    return buffer.getvalue()


def test_pdf_qualquer_nao_vira_nf_nem_se_multiplica(client):
    """09/12/2026: "mandei um pdf qualquer e ainda multiplicou no sistema". Um PDF que não é NF (sem chave de acesso)
    não pode virar várias NFs "pronta para conferir"; vira uma leitura só, com erro claro."""
    _enviar(client, _pdf_relatorio_qualquer(3), "RELATORIO DOUGLAS.pdf")
    leituras = NFLeitura.query.all()
    assert len(leituras) == 1  # NÃO multiplicou
    assert leituras[0].status == "erro"
    assert "chave de acesso" in (leituras[0].mensagem or "").lower()
    assert leituras[0].numero_documento is None


def test_pdf_sem_chave_de_acesso_e_recusado_mesmo_com_numero_e_itens(client, monkeypatch):
    """09/12/2026: "o sistema tesseract tem que recusar todo e qualquer pdf sem chave de acesso". Mesmo um PDF com
    número e itens, mas sem a chave de 44 dígitos, não é aceito como NF."""
    from galint_flask.services import nf_leitura_service as service

    parsed = {
        "cabecalho": {"numero": "12345", "emitente": "FULANO", "cnpj_emitente": "12345678000195"},
        "itens": [{"descricao": "ITEM QUALQUER"}],
        "paginas_do_arquivo": [0],
    }
    monkeypatch.setattr(service.nf_ocr, "read_and_parse_nfs", lambda data, nome: [parsed])
    _enviar(client, _pdf_relatorio_qualquer(1), "sem-chave.pdf")
    leituras = NFLeitura.query.all()
    assert len(leituras) == 1 and leituras[0].status == "erro"
    assert "chave de acesso" in (leituras[0].mensagem or "").lower()


def test_pdf_with_several_nfs_becomes_one_reading_per_nf(client):
    """Pedido do usuário (26/11/2026): "o sistema leia o PDF inteiro mesmo sendo agregadas muitas outras NFs, e
    divida as NFs e fiquem individuais". Caso: 8 NFs da AC Milan num PDF só, das quais só a 1ª tinha entrado."""
    import pypdfium2 as pdfium

    from galint_flask.services.nf_leitura_service import reading_file_path

    data = _pdf_de_varias_nfs(12345, 12346, 12347)
    _enviar(client, data, "MERCADO LIVRE R$ 955,12.pdf")
    leituras = NFLeitura.query.order_by(NFLeitura.id).all()
    assert [(r.numero_documento, r.status) for r in leituras] == [("12345", "lida"), ("12346", "lida"), ("12347", "lida")]
    assert leituras[1].arquivo_nome == "MERCADO LIVRE R$ 955,12 · NF 12346.pdf"
    assert all(len(pdfium.PdfDocument(reading_file_path(r).read_bytes())) == 1 for r in leituras)
    # 09/12/2026: parte sem a hora do PDFium (senão os bytes mudam a cada segundo e o reenvio não é reconhecido)
    assert all(b"/CreationDate(D:20000101000000" in reading_file_path(r).read_bytes() for r in leituras)

    client.post(f"/nf/leitura/{leituras[0].id}/lancar", data=_launch_form(leituras[0]))
    _enviar(client, data, "MERCADO LIVRE R$ 955,12.pdf")  # o mesmo PDF de novo: nenhuma parte entra
    aviso = _flashes(client)[-1]
    assert aviso.startswith("NF 12345 já consta no sistema. ")
    assert "NF 12346 (enviada em " in aviso and "NF 12347 (enviada em " in aviso and "pronta para conferir" in aviso
    assert NFLeitura.query.count() == 3 and NFLeitura.query.filter_by(status="lida").count() == 2
    assert DocumentoEntradaEstoque.query.count() == 1


def test_reenvio_de_pdf_com_varias_nfs_e_reconhecido_em_outro_segundo():
    """09/12/2026: o teste acima falhava às vezes. O PDFium carimbava a hora (em segundos) em cada parte: no mesmo
    segundo o reenvio era reconhecido; no seguinte, as partes entravam de novo e só viravam "duplicada" depois de
    lidas."""
    import time

    from galint_flask.services import nf_ocr

    data = _pdf_de_varias_nfs(12345, 12346)
    antes = [parte["data"] for parte in nf_ocr.split_pdf_by_access_key(data)]
    time.sleep(1.05)  # o PDFium usa o relógio do sistema: passa para o segundo seguinte
    assert [parte["data"] for parte in nf_ocr.split_pdf_by_access_key(data)] == antes


def test_scanned_pdf_with_several_nfs_is_split_while_reading(client, monkeypatch):
    """PDF sem texto (escaneado) não se separa no envio: a leitura, depois de ler todas as páginas, fica com a 1ª
    NF e cria uma leitura para cada uma das outras, cada uma com o seu pedaço do PDF."""
    import pypdfium2 as pdfium

    from galint_flask.services import nf_leitura_service as service

    monkeypatch.setattr(service, "_partes_do_pdf", lambda name, data: None)
    _enviar(client, _pdf_de_varias_nfs(12345, 12346), "escaneado.pdf")
    leituras = NFLeitura.query.order_by(NFLeitura.id).all()
    assert [(r.numero_documento, r.status, r.arquivo_nome) for r in leituras] == [
        ("12345", "lida", "escaneado · NF 12345.pdf"),
        ("12346", "lida", "escaneado · NF 12346.pdf"),
    ]
    assert all(len(pdfium.PdfDocument(service.reading_file_path(r).read_bytes())) == 1 for r in leituras)


def test_copy_saved_before_the_rule_becomes_duplicate_on_the_list(client):
    """Cópia guardada pela regra antiga (2ª "arquivada" do mesmo documento, como a cópia de teste da NF 28498):
    ao abrir a lista vira "Já consta no sistema"; a lançada continua sendo a NF física."""
    from galint_flask.services import nf_leitura_service as service

    first = _send_sample(client)
    client.post(f"/nf/leitura/{first.id}/lancar", data=_launch_form(first))
    documento = DocumentoEntradaEstoque.query.one()
    copia = _send_sample(client)
    NFLeitura.query.filter_by(id=copia.id).update({"status": "arquivada", "documento_id": documento.id_documento, "mensagem": None})
    db.session.commit()

    service.listar_leituras()
    assert db.session.get(NFLeitura, first.id).status == "lancada"
    marcada = db.session.get(NFLeitura, copia.id)
    assert marcada.status == "duplicada" and "NF 12345" in marcada.mensagem and "já consta no sistema" in marcada.mensagem


def test_same_nf_sent_again_warns_that_it_is_already_there(client):
    """Pedido do usuário (26/11/2026): "o sistema não pode duplicar NF ao ler se for colocada por engano; tem que
    avisar que aquela NF já consta no sistema". Mesmo arquivo: nem entra. Outro arquivo da mesma NF: aviso."""
    data = build_danfe_pdf()
    first = _send_sample(client, data)
    assert first.status == "lida"

    client.post("/nf/leitura/enviar", data={"arquivos": (__import__("io").BytesIO(data), "copia.pdf")}, content_type="multipart/form-data")
    assert NFLeitura.query.count() == 1
    assert any("NF 12345" in m and "já está na lista, pronta para conferir" in m for m in _flashes(client))

    other_file = _send_sample(client)
    assert other_file.status == "duplicada" and "já está na lista" in other_file.mensagem
    review = client.get(f"/nf/leitura/{other_file.id}")
    assert review.status_code == 302 and any("NF 12345" in m for m in _flashes(client))

    client.post(f"/nf/leitura/{first.id}/lancar", data=_launch_form(first))
    client.post("/nf/leitura/enviar", data={"arquivos": (__import__("io").BytesIO(data), "de novo.pdf")}, content_type="multipart/form-data")
    assert any("NF 12345" in m and "já consta no sistema" in m for m in _flashes(client))
    assert DocumentoEntradaEstoque.query.count() == 1


def test_queue_resumes_a_reading_interrupted_by_a_restart(client):
    """Fila (25/11/2026): leitura que ficou "lendo" fora da fila (servidor religado) volta uma vez; se cair
    de novo, vira erro. Antes, 20 minutos esperando na fila já marcava "interrompida"."""
    from datetime import timedelta

    from galint_flask.services import nf_leitura_service as service
    from galint_flask.utils.time_service import TimeService

    reading = _send_sample(client)
    old = TimeService.now_db() - timedelta(minutes=30)
    NFLeitura.query.filter_by(id=reading.id).update({"status": "lendo", "mensagem": None, "atualizado_em": old})
    db.session.commit()
    service.listar_leituras()  # nos testes a leitura roda na hora
    resumed = db.session.get(NFLeitura, reading.id)
    assert (resumed.status, resumed.mensagem) == ("lida", None)

    NFLeitura.query.filter_by(id=reading.id).update({"status": "lendo", "mensagem": service.RESUMED_MESSAGE, "atualizado_em": old})
    db.session.commit()
    service.listar_leituras()
    failed = db.session.get(NFLeitura, reading.id)
    assert failed.status == "erro" and "duas vezes" in failed.mensagem

    queued = _send_sample(client)
    NFLeitura.query.filter_by(id=queued.id).update({"status": "lendo", "atualizado_em": old})
    db.session.commit()
    service._QUEUED.add(queued.id)  # esperando a vez na fila deste servidor: não mexe
    try:
        service.listar_leituras()
    finally:
        service._QUEUED.discard(queued.id)
    assert db.session.get(NFLeitura, queued.id).status == "lendo"


def _paper_cupom(total):
    """Cupom de balcão digitado do papel: sem chave e com o número impresso no cupom (outro número)."""
    from datetime import date

    from galint_flask.models import FinanceSupplier

    supplier = FinanceSupplier(razao_social="FERRAGENS SAO JOSE LTDA", cnpj="12.345.678/0001-95")
    db.session.add(supplier)
    db.session.flush()
    cupom = DocumentoEntradaEstoque(tipo_documento="cupom", numero_documento="555", fornecedor_id=supplier.id,
                                    data_emissao=date(2026, 11, 19), data_recebimento=date(2026, 11, 19))
    db.session.add(cupom)
    db.session.flush()
    db.session.add(DocumentoEntradaEstoqueItem(documento_id=cupom.id_documento, codigo_item="FITA001", quantidade=1, valor_total=total))
    db.session.commit()
    return cupom


def test_paper_cupom_is_suggested_and_the_pdf_becomes_its_physical_nf(client):
    """25/11/2026: cupom digitado do papel (sem chave, número do cupom) e a NFC-e em PDF da mesma venda,
    com outro número. O Ler NF sugere a compra (fornecedor, data e total) e, confirmada, o PDF vira a NF
    física dela, sem lançar de novo; o cupom ganha a chave."""
    from galint_flask.services.nf_leitura_service import load_result

    cupom = _paper_cupom(1501.9)
    reading = _send_sample(client)
    assert reading.status == "lida"
    assert [(doc["id"], doc["numero"], doc["total"]) for doc in load_result(reading)["parecidas"]] == [(cupom.id_documento, "555", 1501.9)]

    response = client.post(f"/nf/leitura/{reading.id}/unir", data={"documento_id": cupom.id_documento})
    assert response.status_code == 302 and response.headers["Location"].endswith("/nf/leitura/uploads")
    joined = db.session.get(NFLeitura, reading.id)
    assert (joined.status, joined.documento_id) == ("arquivada", cupom.id_documento)
    assert db.session.get(DocumentoEntradaEstoque, cupom.id_documento).chave_acesso == ACCESS_KEY
    assert DocumentoEntradaEstoque.query.count() == 1 and DocumentoEntradaEstoqueItem.query.count() == 1
    assert _send_sample(client).status == "duplicada"  # a próxima cópia acha pela chave e avisa que já consta


def test_purchase_with_another_total_is_not_suggested(client):
    from galint_flask.services.nf_leitura_service import load_result

    _paper_cupom(100.0)
    assert load_result(_send_sample(client))["parecidas"] == []


def test_missing_selected_item_explains_which_nf_line_and_how_to_fix(client):
    """Item escolhido que saiu do cadastro: a mensagem diz a linha da NF e o que fazer (07/12/2026)."""
    reading = _send_sample(client)
    response = client.post(
        f"/nf/leitura/{reading.id}/lancar",
        data=_launch_form(reading, {"acao_2": "ITEM-REMOVIDO"}),
    )

    assert response.status_code == 302
    message = next(message for message in _flashes(client) if "não existe mais no cadastro do GALINT" in message)
    assert "Item 2 da NF" in message and "DISJUNTOR" in message
    assert "código na NF: 7891234567895" in message and "ITEM-REMOVIDO" in message
    assert "Item novo (pré-cadastro)" in message
    assert NFLeitura.query.filter_by(id=reading.id).one().status == "lida"


def test_discarded_reading_goes_back_to_the_list_with_the_reason(client):
    """08/12/2026: a leitura 61 da NF 2057 foi descartada e relida (62, lançada); o "Voltar" do navegador reabriu
    /nf/leitura/61 e caiu na página de erro 404. Agora volta para a lista com o motivo."""
    first = _send_sample(client)
    first_id = first.id
    client.post(f"/nf/leitura/{first_id}/descartar")
    _flashes(client)  # limpa

    back = client.get(f"/nf/leitura/{first_id}")
    assert back.status_code == 302 and back.headers["Location"].endswith("/nf/leitura/uploads")
    messages = _flashes(client)
    assert any(message.startswith("Leitura descartada em ") for message in messages), messages

    second = _send_sample(client)
    client.post(f"/nf/leitura/{second.id}/lancar", data=_launch_form(second))
    _flashes(client)
    again = client.get(f"/nf/leitura/{first_id}")
    assert again.status_code == 302
    messages = _flashes(client)
    assert any("A NF 12345 já foi lançada em " in message for message in messages), messages

    # descartar de novo (duplo clique) também volta para a lista, sem erro
    assert client.post(f"/nf/leitura/{first_id}/descartar").status_code == 302
    missing = client.get("/nf/leitura/999999")
    assert missing.status_code == 302
    assert "A leitura 999999 não existe." in _flashes(client)
    # o arquivo de uma leitura descartada segue fora do ar
    assert client.get(f"/nf/leitura/{first_id}/arquivo").status_code == 404


# --------------------------------------------------------------------------------------------------
# 23/12/2026: chave digitada, fornecedor pelo CNPJ da chave, itens digitados ("+ ITEM") e a consulta da SEFAZ.
# Pedido do usuário: "Mesmo que os itens não sejam lidos ou identificados por nome, o sistema tem que deixar a nf
# entrar. então edito os itens manualmente.... mais as nf tem que ser lidas pelo menos o numero da NF e a chave de
# acesso, e puxar os restos dos dados da nf na pesquisa".
# --------------------------------------------------------------------------------------------------


def _scan_sem_itens(monkeypatch, cabecalho):
    """Leitor simulado: a NF escaneada com o cabeçalho dado e nenhum item lido; o nome do fornecedor vem do CNPJ."""
    import copy

    from galint_flask.services import nf_leitura_service as service

    parsed = {
        "cabecalho": {"numero": None, "emitente": None, "cnpj_emitente": None, "data_emissao": "2026-12-21", **cabecalho},
        "itens": [],
        "avisos": ["Nenhum item lido: confira se a página dos produtos está nítida."],
        "fonte": "ocr",
        "paginas_do_arquivo": [0],
    }
    monkeypatch.setattr(service.nf_ocr, "read_and_parse_nfs", lambda data, nome: [copy.deepcopy(parsed)])
    monkeypatch.setattr(service, "nome_do_fornecedor", lambda cnpj: "HIMATER MATERIAIS E EQUIPAMENTOS LTDA" if cnpj else None)


def test_chave_digitada_deixa_a_nf_entrar(client, monkeypatch):
    """Sem chave lida, a NF fica em erro com o campo da chave na lista; digitada (em grupos ou com a máscara), vira NF
    pronta para conferir, com número, série e CNPJ da chave e o fornecedor pelo CNPJ. Chave errada não entra."""
    from galint_flask.services.nf_leitura_service import load_result

    _scan_sem_itens(monkeypatch, {"chave": None})
    _enviar(client, _pdf_relatorio_qualquer(1), "NF digitalizada.pdf")
    leitura = NFLeitura.query.one()
    assert (leitura.status, leitura.mensagem) == ("erro", "CHAVE DE ACESSO NÃO LIDA.")

    errada = ACCESS_KEY[:-1] + str((int(ACCESS_KEY[-1]) + 1) % 10)
    client.post(f"/nf/leitura/{leitura.id}/chave", data={"chave": errada})
    assert any("CHAVE NÃO CONFERE" in mensagem for mensagem in _flashes(client))
    client.post(f"/nf/leitura/{leitura.id}/chave", data={"chave": ACCESS_KEY[:40]})
    assert any("CHAVE COM 40 NÚMEROS" in mensagem for mensagem in _flashes(client))
    db.session.expire_all()
    assert db.session.get(NFLeitura, leitura.id).status == "erro"

    grupos = " ".join(ACCESS_KEY[i:i + 4] for i in range(0, 44, 4))
    resposta = client.post(f"/nf/leitura/{leitura.id}/chave", data={"chave": grupos})
    assert resposta.headers["Location"].endswith(f"/nf/leitura/{leitura.id}")
    db.session.expire_all()
    leitura = db.session.get(NFLeitura, leitura.id)
    assert (leitura.status, leitura.numero_documento, leitura.fornecedor_nome) == ("lida", "12345", "HIMATER MATERIAIS E EQUIPAMENTOS LTDA")
    cabecalho = load_result(leitura)["cabecalho"]
    assert (cabecalho["chave"], cabecalho["cnpj_emitente"], cabecalho["serie"], cabecalho["chave_origem"]) == (ACCESS_KEY, SUPPLIER_CNPJ, "1", "digitada")


def test_nf_sem_itens_lidos_entra_com_os_itens_digitados(client, monkeypatch):
    """A NF com a chave lida e nenhum item abre a conferência com a linha "+ ITEM"; o item digitado vai para o
    pré-cadastro como os lidos e fica guardado na leitura (volta na tela se o lançamento parar no meio)."""
    from galint_flask.services.nf_leitura_service import load_result

    _scan_sem_itens(monkeypatch, {"chave": ACCESS_KEY, "numero": "12345", "cnpj_emitente": SUPPLIER_CNPJ})
    _enviar(client, _pdf_relatorio_qualquer(1), "NF digitalizada.pdf")
    leitura = NFLeitura.query.one()
    assert (leitura.status, leitura.fornecedor_nome) == ("lida", "HIMATER MATERIAIS E EQUIPAMENTOS LTDA")

    form = {
        "numero": "12345",
        "chave": ACCESS_KEY,
        "cnpj": SUPPLIER_CNPJ,
        "fornecedor": "HIMATER MATERIAIS E EQUIPAMENTOS LTDA",
        "data_emissao": "2026-12-21",
        "data_recebimento": "2026-12-22",
        "manual_1": "1",
        "incluir_1": "1",
        "descricao_nf_1": "abraçadeira nylon 200mm",
        "unidade_1": "pct",
        "quantidade_1": "2",
        "valor_unitario_1": "12,50",
        "acao_1": "novo",
        "descricao_1": "",
        "manual_2": "1",  # linha acrescentada e deixada em branco: não entra
        "descricao_nf_2": "",
        "quantidade_2": "",
        "acao_2": "novo",
    }
    client.post(f"/nf/leitura/{leitura.id}/lancar", data=form)
    db.session.expire_all()
    leitura = db.session.get(NFLeitura, leitura.id)
    assert leitura.status == "lancada", _flashes(client)
    item = Item.query.filter(Item.descricao == "ABRAÇADEIRA NYLON 200MM").one()
    assert item.pre_cadastro_pendente
    resultado = load_result(leitura)
    assert [(linha["n"], linha.get("manual"), linha["descricao"], linha["unidade"], linha["valor_total"]) for linha in resultado["itens"]] == [
        (1, True, "ABRAÇADEIRA NYLON 200MM", "PCT", 25.0)
    ]
    assert resultado["lancamento"]["linhas"] == [1]
    assert not any(aviso.startswith("Nenhum item lido") for aviso in resultado["avisos"])


def test_nf_ja_baixada_da_sefaz_vem_com_os_itens_do_xml(client, monkeypatch):
    """Com o certificado A1 (Documentos Fiscais > SEFAZ), a NF baixada pela chave completa a leitura: emitente, total e
    os itens exatos do XML no lugar do que o OCR não leu."""
    import json
    from datetime import date

    from galint_flask.models import NFeDistributionDocument
    from galint_flask.services.nf_leitura_service import load_result

    itens_xml = [{"codigo": "A1", "descricao": "LUVA NITRILICA G", "ncm": "40151900", "cfop": "5102", "unidade": "par", "quantidade": 3.0, "valor_unitario": 12.5, "valor_total": 37.5}]
    db.session.add(
        NFeDistributionDocument(
            cnpj_destinatario="22474014000180", nsu="1", schema_documento="procNFe_v4.00.xsd", chave_acesso=ACCESS_KEY,
            numero_documento="12345", serie="1", cnpj_emitente=SUPPLIER_CNPJ, emitente="FERRAGENS SAO JOSE LTDA",
            data_emissao=date(2026, 11, 18), valor_total=37.5, resumo=False, itens_json=json.dumps(itens_xml), xml_original="<nfeProc/>",
        )
    )
    db.session.commit()
    _scan_sem_itens(monkeypatch, {"chave": ACCESS_KEY, "numero": "12345", "cnpj_emitente": SUPPLIER_CNPJ})
    _enviar(client, _pdf_relatorio_qualquer(1), "NF digitalizada.pdf")
    leitura = NFLeitura.query.one()
    resultado = load_result(leitura)
    assert resultado["itens_origem"] == "sefaz"
    assert [(i["n"], i["descricao"], i["unidade"], i["quantidade"], i["confere"]) for i in resultado["itens"]] == [(1, "LUVA NITRILICA G", "PAR", 3.0, True)]
    assert (resultado["cabecalho"]["emitente"], resultado["cabecalho"]["data_emissao"], leitura.valor_total) == ("FERRAGENS SAO JOSE LTDA", "2026-11-18", 37.5)
    assert not any("item" in aviso.lower() for aviso in resultado["avisos"])
