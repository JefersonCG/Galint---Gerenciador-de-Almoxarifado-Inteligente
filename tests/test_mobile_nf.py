"""Ler NF pelo app (2.9.0, 02/12/2026): chave na conferência, PDF para o Ler NF, conferência e lançamento no app, foto
nos pré-cadastrados.

Pedido do usuário: "que a conferência do apk possa ler, identificar e cadastrar NF via chave de acesso ... pegar o pdf
no android e enviar para LER NF e o LER NF já rode e confira e retorne os itens contidos na NF e pelo APK mesmo após o
cadastro dos itens e finalizado possamos depois em pré-cadastrados colocar a foto". Quem usa: administrador ou "Pode
alterar o estoque" (resposta dele). Rotas reais em SQLite, com o DANFE de exemplo dos testes do Ler NF.
"""
from io import BytesIO

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoque, FinanceSupplier, Item, NFLeitura, Usuario
from galint_flask.services import nf_mobile
from galint_flask.views import api_mobile, inventory
from tests.danfe_sample import ACCESS_KEY, SUPPLIER_CNPJ, build_danfe_pdf

TOKENS = {"admin": "9001", "estoque": "7001", "zelador": "8001"}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _auth(nome):
    return {"Authorization": f"Bearer {nome}"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # root_path no tmp: a foto do item é gravada em <root>/static/uploads/itens (fora do repositório).
    app = Flask(__name__, instance_path=str(tmp_path / "instance"), root_path=str(tmp_path))
    app.config.update(SECRET_KEY="mobile-nf", TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, GALINT_DISABLE_BACKGROUND_SERVICES=True)
    from galint_flask.services import notification_router

    monkeypatch.setattr(notification_router.NotificationRouterService, "route_item_created", staticmethod(lambda *a, **k: None))
    app.register_blueprint(api_mobile.blueprint)
    app.register_blueprint(inventory.blueprint)  # links do pré-cadastro
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True),
            Usuario(matricula="7001", nome="ESTOQUISTA", pode_ajustar_estoque=True),
            Usuario(matricula="8001", nome="ZELADOR", app_so_retirada=1),
            Item(codigo_item="7891234567895", descricao="DISJUNTOR DIN MONOPOLAR 20A", unidade="Unidade",
                 categoria="Material Elétrico", marca="SCHNEIDER", setor="ALMOXARIFADO"),
        ])
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: db.session.get(Usuario, TOKENS[token]) if token in TOKENS else None)
        yield app.test_client()
        db.session.remove()


def test_access_key_from_barcode_qr_or_typed():
    assert nf_mobile.extrair_chave(ACCESS_KEY) == ACCESS_KEY
    qr = f"https://consultadfe.fazenda.rj.gov.br/consultaNFCe/QRCode?p={ACCESS_KEY}|2|1|1|A1B2C3"
    assert nf_mobile.extrair_chave(qr) == ACCESS_KEY
    espacada = " ".join(ACCESS_KEY[i:i + 4] for i in range(0, 44, 4))
    assert nf_mobile.extrair_chave(espacada) == ACCESS_KEY
    errada = ACCESS_KEY[:-1] + str((int(ACCESS_KEY[-1]) + 1) % 10)
    assert nf_mobile.extrair_chave(errada) is None  # dígito verificador


def test_key_identifies_supplier_and_says_when_it_is_already_in(client):
    resposta = client.post("/api/mobile/nf/chave", json={"chave": "123"}, headers=_auth("admin"))
    assert resposta.status_code == 400 and "inválida" in resposta.get_json()["message"]

    dados = client.post("/api/mobile/nf/chave", json={"chave": ACCESS_KEY}, headers=_auth("estoque")).get_json()["data"]
    assert dados["cnpj_emitente"] == SUPPLIER_CNPJ and dados["numero"] == "12345" and dados["modelo"] == "55"
    assert dados["fornecedor"] is None and "ja_consta" not in dados and dados["leitura"] is None

    db.session.add(FinanceSupplier(razao_social="FERRAGENS SAO JOSE LTDA", nome_fantasia="SAO JOSE", cnpj="12.345.678/0001-95"))
    db.session.add(DocumentoEntradaEstoque(tipo_documento="nf", numero_documento="12345", chave_acesso=ACCESS_KEY))
    db.session.commit()
    dados = client.post("/api/mobile/nf/chave", json={"chave": ACCESS_KEY}, headers=_auth("admin")).get_json()["data"]
    assert dados["fornecedor"] == "SAO JOSE" and dados["ja_consta"]["numero"] == "12345"


def test_only_admin_or_who_can_change_stock(client):
    assert client.post("/api/mobile/nf/chave", json={"chave": ACCESS_KEY}, headers=_auth("zelador")).status_code == 403
    assert client.get("/api/mobile/pre-cadastrados", headers=_auth("zelador")).status_code == 403


def test_pdf_from_phone_is_read_checked_launched_and_gets_a_photo(client):
    from PIL import Image

    # 1) o PDF (escolhido, digitalizado ou compartilhado) entra no Ler NF; em teste a leitura roda na hora
    resposta = client.post("/api/mobile/nf/ler", headers=_auth("estoque"), content_type="multipart/form-data",
                           data={"arquivo": (BytesIO(build_danfe_pdf()), "NF 12345.pdf")})
    assert resposta.status_code == 200, resposta.get_json()
    leitura_id = resposta.get_json()["data"]["leituras"][0]

    # 2) a leitura volta com o cabeçalho e os itens, cada um com a sugestão de item do GALINT
    dados = client.get(f"/api/mobile/nf/leituras/{leitura_id}", headers=_auth("estoque")).get_json()["data"]
    assert dados["status"] == "lida" and dados["cabecalho"]["chave"] == ACCESS_KEY and dados["cabecalho"]["numero"] == "12345"
    itens = dados["itens"]
    assert itens and all(item["quantidade"] for item in itens)
    disjuntor = next(item for item in itens if item["acao"] == "7891234567895")  # mesmo código: ligado direto
    assert disjuntor["sugestoes"][0]["codigo"] == "7891234567895"

    # a chave lida depois na conferência acha a leitura que espera conferência
    chave = client.post("/api/mobile/nf/chave", json={"chave": ACCESS_KEY}, headers=_auth("admin")).get_json()["data"]
    assert chave["leitura"] == {"id": leitura_id, "status": "lida"}

    # 3) conferido no app: o disjuntor entra no estoque, o resto vira pré-cadastro
    linhas = [{"n": item["n"], "incluir": True, "acao": item["acao"], "quantidade": item["quantidade"],
               "valor_unitario": item["valor_unitario"]} for item in itens]
    resposta = client.post(f"/api/mobile/nf/leituras/{leitura_id}/lancar", headers=_auth("estoque"),
                           json={"data_emissao": "2026-11-18", "linhas": linhas})
    assert resposta.status_code == 200, resposta.get_json()
    feito = resposta.get_json()["data"]
    assert feito["numero"] == "12345" and feito["existentes"] == ["7891234567895"] and feito["novos"]
    assert db.session.get(NFLeitura, leitura_id).status == "lancada"
    assert client.post(f"/api/mobile/nf/leituras/{leitura_id}/lancar", headers=_auth("estoque"),
                       json={"linhas": linhas}).status_code == 400  # não lança duas vezes

    # 4) pré-cadastrados: os novos aparecem sem foto; a foto do celular grava no item
    pre = client.get("/api/mobile/pre-cadastrados?codigos=" + ",".join(feito["novos"]), headers=_auth("estoque")).get_json()["data"]
    assert pre[0]["numero"] == "12345" and {i["codigo"] for i in pre[0]["itens"]} == set(feito["novos"])
    assert all(i["foto_url"] is None for i in pre[0]["itens"])
    imagem = BytesIO()
    Image.new("RGB", (64, 48), (200, 30, 30)).save(imagem, "JPEG")
    codigo = feito["novos"][0]
    resposta = client.post(f"/api/mobile/itens/{codigo}/foto", headers=_auth("estoque"), content_type="multipart/form-data",
                           data={"foto": (BytesIO(imagem.getvalue()), "foto.jpg")})
    assert resposta.status_code == 200, resposta.get_json()
    assert db.session.get(Item, codigo).foto_path and resposta.get_json()["foto_url"]


# ---------- Uploads NFs pelo app (09/12/2026) ----------
# Pedido do usuário: "coloca o upload NFs no apk!". Mesma fila e mesmo envio da página Uploads NFs do site: só PDF, um
# por pedido; manda quem é administrador, "Pode alterar o estoque" ou "Pode enviar NF"; conferir é de quem lê NF.

def test_upload_nfs_pelo_app_manda_pdf_e_mostra_a_fila(client, monkeypatch):
    db.session.add(Usuario(matricula="6001", nome="JENIFER", pode_enviar_nf=1))
    db.session.commit()
    monkeypatch.setitem(TOKENS, "nf", "6001")
    enviar = lambda quem, conteudo, nome="nf.pdf": client.post(
        "/api/mobile/nf/uploads", data={"arquivo": (BytesIO(conteudo), nome)},
        content_type="multipart/form-data", headers=_auth(quem))

    assert client.get("/api/mobile/nf/uploads", headers=_auth("zelador")).status_code == 403
    assert enviar("zelador", build_danfe_pdf()).status_code == 403

    pdf = build_danfe_pdf()
    resposta = enviar("nf", pdf)
    assert resposta.status_code == 200 and resposta.get_json()["success"]
    repetida = enviar("nf", pdf, "de novo.pdf")
    assert repetida.status_code == 409 and repetida.get_json()["repetida"] and "12345" in repetida.get_json()["message"]
    assert enviar("nf", b"\xff\xd8\xff", "nf.jpg").get_json()["message"] == "Só PDF."
    assert enviar("nf", b"nao e pdf", "nf.pdf").status_code == 400

    dados = client.get("/api/mobile/nf/uploads", headers=_auth("nf")).get_json()["data"]
    assert dados["pode_conferir"] is False and dados["pendentes"] == 1
    linha = dados["itens"][0]
    assert linha["enviado_por"] == "JENIFER" and linha["numero"] == "12345" and linha["status"] == "lida"
    assert linha["situacao"] == "PRONTA PARA CONFERIR" and linha["itens"] >= 1 and linha["quando"]
    assert client.get("/api/mobile/nf/uploads", headers=_auth("admin")).get_json()["data"]["pode_conferir"] is True
    assert client.get("/api/mobile/nf/uploads", headers=_auth("estoque")).status_code == 200

    lancada = db.session.get(NFLeitura, linha["id"])
    lancada.status = "lancada"
    db.session.commit()
    assert client.get("/api/mobile/nf/uploads", headers=_auth("nf")).get_json()["data"]["itens"] == []  # lançada sai da fila


def test_login_do_app_diz_quem_pode_enviar_nf():
    from types import SimpleNamespace

    assert nf_mobile.pode_enviar_nf(SimpleNamespace(is_admin=0, pode_ajustar_estoque=0, pode_enviar_nf=1))
    assert nf_mobile.pode_enviar_nf(SimpleNamespace(is_admin=1, pode_ajustar_estoque=0, pode_enviar_nf=0))
    assert not nf_mobile.pode_enviar_nf(SimpleNamespace(is_admin=0, pode_ajustar_estoque=0, pode_enviar_nf=0))
    assert not nf_mobile.pode_enviar_nf(None)
    assert "_pode_enviar_nf_no_app(user)" in open(api_mobile.__file__, encoding="utf-8").read()


def test_foto_que_nao_abriu_no_app_fica_registrada(client):
    """App 2.9.9 (components/FotoItem.js): a foto que não abriu nem sem cache nem pelo outro endereço vem com o motivo."""
    import json
    from pathlib import Path

    from flask import current_app

    url = "https://galint-almoxarifado.com.br/static/uploads/itens/273169302241_20260928_103905.webp"
    assert client.post("/api/mobile/foto-falhou", json={"url": url}).status_code == 401
    assert client.post("/api/mobile/foto-falhou", json={}, headers=_auth("zelador")).status_code == 400
    resposta = client.post("/api/mobile/foto-falhou", headers=_auth("zelador"),
                           json={"url": url, "erro": "Unexpected HTTP code Response{code=404}", "tentativas": 3,
                                 "base": "https://galint-almoxarifado.com.br"})
    assert resposta.status_code == 200
    linhas = (Path(current_app.instance_path) / "fotos_app_falhas.jsonl").read_text(encoding="utf-8").splitlines()
    registro = json.loads(linhas[-1])
    assert registro["matricula"] == "8001" and registro["url"] == url and registro["tentativas"] == 3
    assert "404" in registro["erro"] and registro["quando"]
