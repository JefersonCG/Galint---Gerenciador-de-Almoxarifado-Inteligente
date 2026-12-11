"""Aba Custódia Diária da página de Ferramentas, o PDF dela e o fornecedor pelo CNPJ no Ler NF (07/12/2026).

Pedidos do usuário:
- "preciso que crie essa aba de custódia diária de todos funcionários que estão com ferramentas em suas posses. e um
  histórico de todas as ferramentas que o mesmo retirou, e devolveu e não devolveu, as perdidas e quebradas. e que nessa
  aba gere um relatório de custódia diária, permanentes, devoluções e perdas, locais e datas.. nesse relatórios coloca
  as fotos das ferramentas. e coloque valores de tudo de cada mês redondo, isso durante todo o periodo de custódias";
- "aqui o sistema poderia buscar automatico o fornecedor do material com a api de busca" (conferência da NF lida).
Erro achado junto: a cópia da retirada (gravada junto com a saída) seguia "em uso" depois da devolução pelo app, e a
ficha mostrava a ferramenta em posse (PONTEIRO SEXTAVADO do VICTOR, devolvido às 10:21 de 07/12/2026).
"""
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from PIL import Image as PILImage
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import FinanceSupplier, InventarioEvento, Item, RetiradaFerramenta, Saida, Usuario

ANA, BETO, RONALDO = "1001", "1002", "1003"
AGORA = datetime(2026, 12, 20, 12, 0)


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="custodia", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


def _saida(codigo, matricula, quando, *, tipo="temporaria", local="BLOCO 1", observacao=None):
    saida = Saida(codigo_item=codigo, matricula=matricula, quantidade=1, data_saida=quando, tipo_custodia=tipo,
                  local_servico=local, observacao=observacao)
    db.session.add(saida)
    db.session.flush()
    return saida


def _evento(codigo, matricula, quando, tipo="devolucao_ferramenta", descricao="Devolução"):
    db.session.add(InventarioEvento(codigo_item=codigo, matricula=matricula, tipo=tipo, quantidade=1, descricao=descricao,
                                    data_evento=quando))


def _retirada(codigo, matricula, quando, status, *, local="BLOCO 2", devolucao=None):
    retirada = RetiradaFerramenta(codigo_item=codigo, matricula=matricula, quantidade=1, local_servico=local, status=status)
    retirada.data_retirada = quando
    retirada.data_devolucao = devolucao
    db.session.add(retirada)
    db.session.flush()
    return retirada


def _cenario():
    from galint_flask.services.registros_de_teste import MARCADOR

    db.session.add_all([
        Usuario(matricula=ANA, nome="ANA", setor="ZELADORIA"),
        Usuario(matricula=BETO, nome="BETO", setor="ZELADORIA", excluido_em=datetime(2026, 12, 1)),
        Usuario(matricula=RONALDO, nome="RONALDO", setor="ZELADORIA"),
        Item(codigo_item="FUR", descricao="FURADEIRA", unidade="Unidade", categoria="Ferramentas", setor="ALMOX",
             preco_compra_unitario=450.0, foto_path="uploads/itens/fur.png"),
        Item(codigo_item="ESC", descricao="ESCADA", unidade="Unidade", categoria="Ferramentas", setor="ALMOX",
             preco_reposicao_unitario=200.0),
        Item(codigo_item="MAR", descricao="MARTELO", unidade="Unidade", categoria="Ferramentas", setor="ALMOX"),
        Item(codigo_item="CIM", descricao="CIMENTO", unidade="Quilo", categoria="Material", setor="ALMOX", preco_compra_unitario=1.0),
    ])
    db.session.flush()
    s = {}
    s["a"] = _saida("FUR", ANA, datetime(2026, 10, 5, 8))  # devolvida no dia seguinte
    _evento("FUR", ANA, datetime(2026, 10, 6, 17))
    s["b"] = _saida("FUR", ANA, datetime(2026, 11, 10, 8))  # aberta há 40 dias: atrasada
    _retirada("FUR", ANA, datetime(2026, 11, 10, 8, 2), "em_uso")  # cópia da saída b
    s["c"] = _saida("ESC", ANA, datetime(2026, 9, 1, 8), tipo="permanente", local="FICOU SOB RESPONSABILIDADE")
    s["d"] = _saida("MAR", BETO, datetime(2026, 11, 1, 8))
    _evento("MAR", BETO, datetime(2026, 11, 15, 9), tipo="quebra_ferramenta",
            descricao=f"Tipo: Perdida | Motivo: sumiu na obra | saida:{s['d'].id_saida}")
    s["teste"] = _saida("ESC", RONALDO, datetime(2026, 12, 5, 18), observacao=MARCADOR)
    _saida("CIM", ANA, datetime(2026, 11, 2, 8))  # material: fora
    _retirada("ESC", BETO, datetime(2026, 10, 20, 8), "devolvida", devolucao=datetime(2026, 10, 22, 16))
    _retirada("MAR", ANA, datetime(2026, 1, 29, 12), "atrasada", local="FICOU SOB RESPONSABILIDADE")  # cópia antiga
    s["j"] = _retirada("MAR", RONALDO, datetime(2026, 12, 18, 9), "em_uso", local="PORTARIA")
    # Como o PONTEIRO do VICTOR: saída e retirada juntas, devolução pelo app fecha só a saída.
    s["l"] = _saida("FUR", RONALDO, datetime(2026, 12, 1, 10))
    s["m"] = _retirada("FUR", RONALDO, datetime(2026, 12, 1, 10, 0, 1), "em_uso")
    _evento("FUR", RONALDO, datetime(2026, 12, 1, 15))
    db.session.commit()
    return s


def test_cada_retirada_tem_o_desfecho_e_em_posse_bate_com_a_ficha(app, monkeypatch):
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.services.tool_custody_service import ToolCustodyService
    from galint_flask.utils.time_service import TimeService

    s = _cenario()
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: AGORA))
    todas = cf.carregar(AGORA)

    por_chave = {(c.origem, c.registro): c for c in todas}
    assert len(todas) == 7  # a, b, c, d, a retirada do BETO, j e l: sem material, sem saída de teste, sem as cópias
    assert por_chave[("saida", s["a"].id_saida)].situacao == "devolvida"
    assert por_chave[("saida", s["a"].id_saida)].desfecho_em == datetime(2026, 10, 6, 17)
    b = por_chave[("saida", s["b"].id_saida)]
    assert (b.situacao, b.tipo, b.dias, b.atrasada, b.valor_total) == ("posse", "diaria", 40, True, 450.0)
    c = por_chave[("saida", s["c"].id_saida)]
    assert (c.situacao, c.tipo, c.valor_total, c.estimado) == ("posse", "permanente", 200.0, True)
    d = por_chave[("saida", s["d"].id_saida)]
    assert (d.situacao, d.ex_funcionario, d.valor_total) == ("perdida", True, None)
    assert por_chave[("saida", s["l"].id_saida)].situacao == "devolvida"
    assert por_chave[("retirada_ferramenta", s["j"].id)].situacao == "posse"
    assert ("retirada_ferramenta", s["m"].id) not in por_chave

    # A ficha (saídas + custódia diária do Dashboard) mostra as mesmas em posse, tirando a saída de teste.
    for matricula in (ANA, BETO, RONALDO):
        ficha = {("saida", t["saida_id"]) for t in ToolCustodyService._get_active_tools_for_employee(matricula)}
        ficha |= {(f["source"], f["id"]) for f in ToolCustodyService.get_daily_custody_feed_items() if f["matricula_full"] == matricula}
        ficha.discard(("saida", s["teste"].id_saida))
        nova = {(c.origem, c.registro) for c in todas if c.matricula == matricula and c.em_posse}
        assert nova == ficha, matricula


def test_custodia_diaria_do_dashboard_nao_mostra_a_copia_da_retirada_ja_devolvida(app, monkeypatch):
    from galint_flask.services.tool_custody_service import ToolCustodyService
    from galint_flask.utils.time_service import TimeService

    s = _cenario()
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: AGORA))
    feed = {(f["source"], f["id"]) for f in ToolCustodyService.get_daily_custody_feed_items()}
    assert ("retirada_ferramenta", s["m"].id) not in feed  # antes aparecia "em uso" depois da devolução pelo app
    assert ("retirada_ferramenta", s["j"].id) in feed


def test_dados_imagem_posse_agrupa_por_colaborador_com_detalhe(app, monkeypatch):
    """09/12/2026: a lista em imagem da aba Custódia Diária traz um bloco por colaborador que está com ferramenta, com
    a matrícula (para o setor/avatar no desenho) e a linha "DIÁRIA/PERMANENTE · N DIAS"."""
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.utils.time_service import TimeService

    _cenario()
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: AGORA))
    painel = cf.montar(agora=AGORA, so_com_ferramenta=True)
    dados = cf.dados_imagem_posse(painel, registrado_por="JEFERSON")
    assert dados["tipo"] == "lista" and dados["titulo"] == "FERRAMENTAS EM POSSE"
    por_pessoa = {g["pessoa"]: g for g in dados["grupos"]}
    assert set(por_pessoa) == {"ANA", "RONALDO"}  # BETO (ex, só com perda) fica de fora
    assert por_pessoa["ANA"]["matricula"] == ANA
    assert {i["descricao"] for i in por_pessoa["ANA"]["itens"]} == {"FURADEIRA", "ESCADA"}
    fur = next(i for i in por_pessoa["ANA"]["itens"] if i["descricao"] == "FURADEIRA")
    assert fur["detalhe"].startswith("DIÁRIA ·") and "ATRASADA" in fur["detalhe"] and fur["ferramenta"] is True
    assert por_pessoa["RONALDO"]["itens"][0]["descricao"] == "MARTELO"


def test_aba_soma_cada_mes_e_filtra_quem_esta_com_ferramenta(app, monkeypatch):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    painel = cf.montar(agora=AGORA)
    assert (painel["inicio"], painel["fim"]) == (date(2026, 9, 1), date(2026, 12, 20))
    t = painel["totais"]
    assert t["diarias"] == {"qtd": 2, "valor": 450.0}
    assert t["permanentes"] == {"qtd": 1, "valor": 200.0}
    assert t["atrasadas"] == 1
    assert t["devolvidas"] == {"qtd": 3, "valor": 1100.0}
    assert t["perdidas"] == {"qtd": 1, "valor": 0.0}
    assert t["quebradas"]["qtd"] == 0

    meses = {m["rotulo"]: m for m in painel["meses"]}
    assert list(meses) == ["SET/2026", "OUT/2026", "NOV/2026", "DEZ/2026"]
    assert (meses["SET/2026"]["retiradas_qtd"], meses["SET/2026"]["posse_qtd"], meses["SET/2026"]["posse_valor"]) == (1, 1, 200.0)
    assert (meses["OUT/2026"]["retiradas_valor"], meses["OUT/2026"]["devolvidas_qtd"], meses["OUT/2026"]["devolvidas_valor"]) == (650.0, 2, 650.0)
    assert (meses["NOV/2026"]["perdas_qtd"], meses["NOV/2026"]["posse_qtd"], meses["NOV/2026"]["posse_valor"]) == (1, 2, 650.0)
    assert meses["DEZ/2026"]["aberto"] and (meses["DEZ/2026"]["devolvidas_valor"], meses["DEZ/2026"]["posse_qtd"]) == (450.0, 3)
    assert isinstance(meses["DEZ/2026"]["posse_qtd"], int)

    assert [c.nome for c in painel["colaboradores"]] == ["ANA", "RONALDO", "BETO"]  # ex-funcionário por último
    so_posse = cf.montar(agora=AGORA, so_com_ferramenta=True)
    assert [c.nome for c in so_posse["colaboradores"]] == ["ANA", "RONALDO"]
    assert so_posse["totais"] == painel["totais"]  # o filtro da lista não muda os totais
    ana = so_posse["colaboradores"][0]
    assert (ana.diarias, ana.permanentes, ana.atrasadas, ana.retiradas, ana.devolvidas, ana.valor_em_posse) == (1, 1, 1, 3, 1, 650.0)
    assert [c.em_posse for c in ana.custodias] == [True, True, False]  # em posse primeiro

    novembro = cf.montar(agora=AGORA, inicio=date(2026, 11, 1), fim=date(2026, 11, 30))
    assert sorted(c.descricao for col in novembro["colaboradores"] for c in col.custodias) == ["ESCADA", "FURADEIRA", "MARTELO"]
    assert [c.descricao for c in novembro["perdas"]] == ["MARTELO"] and not novembro["devolucoes"]
    assert [m["rotulo"] for m in novembro["meses"]] == ["NOV/2026"]

    so_beto = cf.montar(agora=AGORA, matricula=BETO)
    assert [c.nome for c in so_beto["colaboradores"]] == ["BETO"] and so_beto["totais"]["diarias"]["qtd"] == 0
    assert [o["nome"] for o in cf.opcoes_de_colaborador(cf.carregar(AGORA))] == ["ANA", "RONALDO", "BETO"]


def test_pdf_sai_com_a_foto_e_nao_le_arquivo_fora_da_pasta(app, tmp_path):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    pasta = tmp_path / "static" / "uploads" / "itens"
    pasta.mkdir(parents=True)
    PILImage.new("RGB", (600, 400), (200, 30, 30)).save(pasta / "fur.png")
    (tmp_path / "segredo.png").write_bytes(b"x")
    raiz = tmp_path / "static"

    assert cf._caminho_da_foto("uploads/itens/fur.png", raiz) == (pasta / "fur.png").resolve()
    assert cf._caminho_da_foto("static/uploads/itens/fur.png", raiz) == (pasta / "fur.png").resolve()
    assert cf._caminho_da_foto("../segredo.png", raiz) is None
    assert cf._caminho_da_foto("uploads/itens/nao-existe.png", raiz) is None

    painel = cf.montar(agora=AGORA)
    pdf = cf.gerar_pdf(painel, raiz_static=raiz, gerado_por="JEFERSON", filtro="")
    assert pdf.startswith(b"%PDF")
    assert pdf.count(b"/Subtype /Image") == 1  # a mesma foto da FURADEIRA vai uma vez só no arquivo


def test_pagina_mostra_a_aba_e_o_historico_da_linha():
    from test_colaborador_pagina import _ambiente

    from galint_flask.services import custodia_ferramentas as cf

    app, _ = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: True
    agora = datetime(2026, 12, 20, 12, 0)
    furadeira = cf.Custodia(
        origem="saida", registro=1, matricula=ANA, colaborador="ANA", ex_funcionario=False, codigo="FUR",
        descricao="FURADEIRA", marca="BOSCH", foto_path="uploads/itens/fur.png", quantidade=1, tipo="diaria",
        local="BLOCO 3", retirada_em=agora - timedelta(days=40), situacao="posse", valor_unitario=450.0,
        fonte_valor="NF/compra", agora=agora,
    )
    escada = cf.Custodia(
        origem="saida", registro=2, matricula=ANA, colaborador="ANA", ex_funcionario=False, codigo="ESC",
        descricao="ESCADA", marca="", foto_path=None, quantidade=1, tipo="diaria", local="",
        retirada_em=agora - timedelta(days=60), situacao="quebrada", desfecho_em=agora - timedelta(days=50),
        valor_unitario=200.0, fonte_valor="Reposição", agora=agora,
    )
    painel = cf.montar(agora=agora, custodias=[furadeira, escada], so_com_ferramenta=True)
    with app.test_request_context("/ferramentas/?aba=custodia"):
        html = app.jinja_env.get_template("ferramentas/index.html").render(
            aba="custodia", resumo={}, pode_gerir=True, filtros={"matricula": "", "situacao": "posse"},
            opcoes_colaborador=cf.opcoes_de_colaborador([furadeira, escada]), custodia=painel,
        )
        parcial = app.jinja_env.get_template("ferramentas/_custodia_historico.html").render(colaborador=painel["colaboradores"][0])
    assert ">Custódia Diária</a>" in html
    assert "/ferramentas.custodia_pdf" in html and "/ferramentas.custodia_colaborador" in html
    assert "<strong>ANA</strong>" in html and "OUT/2026" in html and "DEZ/2026" in html
    assert "data-cus-abrir" in html
    assert "EM POSSE · 40 D" in parcial and "QUEBRADA" in parcial and "/static" in parcial
    with app.test_request_context("/ferramentas/?aba=custodia"):
        sem_admin = app.jinja_env.get_template("ferramentas/index.html").render(
            aba="custodia", resumo={}, pode_gerir=False, filtros={"matricula": "", "situacao": "posse"},
            opcoes_colaborador=[], custodia=painel,
        )
    assert "/ferramentas.custodia_pdf" not in sem_admin  # o PDF com valores é só do administrador


def test_conferencia_da_nf_busca_o_fornecedor_pelo_cnpj(app, monkeypatch):
    from galint_flask.services import finance_service as financeiro
    from galint_flask.services import nf_leitura_service as service

    chamadas = []

    def consulta(cnpj):
        chamadas.append(cnpj)
        if cnpj == "45659211000179":
            return {"razao_social": "Four Seasons Importacao Ltda", "nome_fantasia": "FOUR SEASONS"}
        raise RuntimeError("Falha ao consultar CNPJ")

    monkeypatch.setattr(financeiro.FinanceService, "fetch_supplier_by_cnpj", staticmethod(consulta))
    service._NOMES_CONSULTADOS.clear()
    db.session.add(FinanceSupplier(razao_social="LOJA DO BAIRRO LTDA", cnpj="11.222.333/0001-81"))
    db.session.commit()

    assert service.nome_do_fornecedor("11222333000181") == "LOJA DO BAIRRO LTDA"  # cadastro primeiro, sem consulta
    assert chamadas == []
    assert service.nome_do_fornecedor("45.659.211/0001-79") == "FOUR SEASONS IMPORTACAO LTDA"
    assert service.nome_do_fornecedor("45659211000179") == "FOUR SEASONS IMPORTACAO LTDA"
    assert chamadas == ["45659211000179"]  # a segunda vez vem da memória
    assert service.nome_do_fornecedor("99999999000199") is None  # sem resposta: o campo fica para digitar
    assert service.nome_do_fornecedor("123") is None

    tela = (Path(__file__).parents[1] / "galint_flask" / "templates" / "nf" / "leitura_conferir.html").read_text(encoding="utf-8")
    assert "nf_leitura.fornecedor_do_cnpj" in tela and "getElementById('nfCnpj')" in tela
