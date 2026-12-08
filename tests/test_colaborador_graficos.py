"""Página do colaborador com fotos, abas Custódia diária e Perdas, pizzas, modal na aba Custódia Diária e o PDF
individual e coletivo com cartões, pizzas, fotos, mais e menos usadas, perdas e atrasos (07/12/2026).

Pedido do usuário (print da ficha do ANTONIO): "colocar a foto ... de cada item"; na Custódia Diária, clicar no
colaborador abre "um modal" com "as ferramentas que o cara tem na bolsa, ou seja, o kit", "a custódia diária, e a
custódia permanente", o que "perdeu", com "valor em tudo"; na página dele, abas de "custódia diária" e de "perdas" e um
"card de um gráfico de pizza, das ferramentas que ele mais usou, das que mais ele perde"; e o PDF "individual e ...
coletivo" com "cards", "pizza", "imagens", "a quantidade de movimento de cada uma", "porcentagem", "mais usadas",
"menos usadas", "perderam", "quebraram" e as que "mais ficam em custódia diária em atraso".
"""
from datetime import date, datetime, timedelta

import pytest
from flask import Flask
from PIL import Image as PILImage

from galint_flask.extensions import db
from galint_flask.models import Usuario
from galint_flask.utils.time_service import TimeService
from test_custodia_ferramentas import AGORA, ANA, BETO, RONALDO, _cenario, app  # noqa: F401 - fixture


def _custodia(cf, codigo, descricao, situacao="devolvida", *, matricula=ANA, dias=1, tipo="diaria", valor=100.0, obs=""):
    retirada = AGORA - timedelta(days=dias + 5)
    return cf.Custodia(
        origem="saida", registro=hash((codigo, situacao, dias)) % 100000, matricula=matricula, colaborador=matricula,
        ex_funcionario=False, codigo=codigo, descricao=descricao, marca="", foto_path=None, quantidade=1, tipo=tipo,
        local="", retirada_em=retirada, situacao=situacao,
        desfecho_em=None if situacao == "posse" else retirada + timedelta(days=dias), desfecho_obs=obs,
        valor_unitario=valor, fonte_valor="NF/compra", agora=AGORA,
    )


# ---------- números ----------

def test_uso_por_ferramenta_conta_retiradas_percentual_perdas_e_atrasos(app):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    uso = cf.montar(agora=AGORA)["uso"]
    por_codigo = {u.codigo: u for u in uso["ferramentas"]}

    assert uso["total_retiradas"] == 7
    assert [u.codigo for u in uso["ferramentas"]] == ["FUR", "MAR", "ESC"]  # empate: quem perde mais vem antes
    fur = por_codigo["FUR"]
    assert (fur.retiradas, fur.devolvidas, fur.em_posse, fur.percentual) == (3, 2, 1, 42.9)
    assert (fur.diarias, fur.atrasos, fur.atrasadas_agora, fur.maior_atraso, fur.media_dias_diaria) == (3, 1, 1, 40, 13.7)
    mar = por_codigo["MAR"]
    assert (mar.retiradas, mar.perdidas, mar.quebradas, mar.perdas, mar.em_posse, mar.percentual) == (2, 1, 0, 1, 1, 28.6)
    esc = por_codigo["ESC"]
    assert (esc.retiradas, esc.devolvidas, esc.em_posse, esc.atrasos) == (2, 1, 1, 0)

    assert [u.codigo for u in uso["mais_usadas"]] == ["FUR", "MAR", "ESC"]
    assert uso["menos_usadas"] == []  # com até 5 ferramentas, as menos usadas já estão nas mais usadas
    assert [u.codigo for u in uso["perdidas"]] == ["MAR"]
    assert [u.codigo for u in uso["atrasadas"]] == ["FUR"]
    assert [(f["rotulo"], f["valor"], f["pct"]) for f in uso["pizza_uso"]] == [
        ("FURADEIRA", 3, 42.9), ("MARTELO", 2, 28.6), ("ESCADA", 2, 28.6),
    ]
    assert [(f["rotulo"], f["pct"]) for f in uso["pizza_perdas"]] == [("MARTELO", 100.0)]
    assert [f["rotulo"] for f in uso["pizza_perdas_colaborador"]] == ["BETO"]

    # Novembro: só o que saiu ou fechou em novembro, mais o que segue em posse.
    novembro = cf.montar(agora=AGORA, inicio=date(2026, 11, 1), fim=date(2026, 11, 30))["uso"]
    assert {u.codigo: u.retiradas for u in novembro["ferramentas"]} == {"FUR": 1, "MAR": 1, "ESC": 0}
    assert novembro["total_retiradas"] == 2


def test_menos_usadas_nao_repetem_as_mais_usadas():
    from galint_flask.services import custodia_ferramentas as cf

    custodias = []
    for i, vezes in enumerate((6, 5, 4, 3, 3, 2, 1, 1)):
        custodias += [_custodia(cf, f"T{i}", f"FERRAMENTA {i}") for _ in range(vezes)]
    uso = cf.estatisticas(custodias)
    assert [u.codigo for u in uso["mais_usadas"]] == ["T0", "T1", "T2", "T3", "T4"]
    assert [u.codigo for u in uso["menos_usadas"]] == ["T6", "T7", "T5"]
    assert sum(u.percentual for u in uso["ferramentas"]) == pytest.approx(100, abs=0.5)


def test_fatias_tem_cores_fixas_e_juntam_o_resto_em_outras():
    from galint_flask.services import custodia_ferramentas as cf

    lista = cf.fatias([(f"F{i}", 10 - i) for i in range(8)])
    assert [f["rotulo"] for f in lista] == ["F0", "F1", "F2", "F3", "F4", "Outras (3)"]
    assert [f["cor"] for f in lista] == [*cf.CORES_PIZZA, cf.COR_OUTRAS]
    assert lista[-1]["valor"] == 12
    assert sum(f["pct"] for f in lista) == pytest.approx(100, abs=0.2)
    assert lista[0]["deslocamento"] == 25 and lista[1]["deslocamento"] == pytest.approx(25 - 10 / 52 * 100, abs=0.01)
    assert lista[0]["arco"] == pytest.approx(10 / 52 * 100 - 0.8, abs=0.01)  # o vão entre as fatias

    # Uma só sobrando não vira "Outras": entra com o nome, em cinza (a paleta não recomeça).
    seis = cf.fatias([(f"F{i}", 6 - i) for i in range(6)])
    assert [f["rotulo"] for f in seis][-1] == "F5" and seis[-1]["cor"] == cf.COR_OUTRAS
    assert cf.fatias([("A", 0), ("B", None)]) == []
    unica = cf.fatias([("A", 3)])
    assert unica[0]["arco"] == 100 and unica[0]["pct_txt"] == "100,0"


def test_leitura_por_matricula_e_a_mesma_da_leitura_completa(app):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    todas = cf.carregar(AGORA)
    for matricula in (ANA, BETO, RONALDO):
        so_dele = cf.carregar(AGORA, matricula=matricula)
        assert [(c.origem, c.registro, c.situacao) for c in so_dele] == [
            (c.origem, c.registro, c.situacao) for c in todas if c.matricula == matricula
        ], matricula


def test_resumo_da_diaria_do_colaborador(app):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    ana = cf.montar(agora=AGORA, matricula=ANA)["colaboradores"][0]
    d = cf.resumo_diaria(ana.custodias)
    assert [c.em_posse for c in d["lista"]] == [True, False]  # a permanente (ESCADA) não entra
    assert d["abertas"] == {"qtd": 1, "valor": 450.0} and d["atrasadas"] == {"qtd": 1, "valor": 450.0}
    assert (d["fechadas"], d["passaram"], d["media_dias"], d["maior_prazo"]) == (1, 1, 20.5, 40)
    assert cf.resumo_diaria([])["media_dias"] is None


def test_motivo_da_perda_vem_da_descricao():
    from galint_flask.services import custodia_ferramentas as cf

    perdida = _custodia(cf, "M", "MARTELO", "perdida", obs="Tipo: Perdida | Motivo: sumiu na obra | saida:4")
    assert perdida.motivo == "sumiu na obra"
    assert _custodia(cf, "M", "MARTELO", "devolvida", obs="Motivo: x").motivo == ""


# ---------- PDF ----------

def test_pdf_individual_e_coletivo_com_cartoes_pizzas_e_fotos(app, tmp_path):
    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    raiz = tmp_path / "static"
    (raiz / "uploads" / "itens").mkdir(parents=True)
    (raiz / "uploads" / "funcionarios").mkdir(parents=True)
    PILImage.new("RGB", (600, 400), (200, 30, 30)).save(raiz / "uploads" / "itens" / "fur.png")
    PILImage.new("RGB", (300, 300), (30, 30, 200)).save(raiz / "uploads" / "funcionarios" / "ana.png")

    coletivo = cf.gerar_pdf(cf.montar(agora=AGORA), raiz_static=raiz, gerado_por="JEFERSON")
    assert coletivo.startswith(b"%PDF")
    assert coletivo.count(b"/Subtype /Image") == 1  # a foto da FURADEIRA aparece em várias tabelas e vai uma vez só

    painel = cf.montar(agora=AGORA, matricula=ANA, custodias=cf.carregar(AGORA, matricula=ANA))
    pessoa = {"matricula": ANA, "nome": "ANA", "cargo": "ZELADORA", "setor": "ZELADORIA", "ex": False,
              "foto_path": "uploads/funcionarios/ana.png"}
    individual = cf.gerar_pdf(painel, raiz_static=raiz, gerado_por="JEFERSON", filtro="ANA (1001)", colaborador=pessoa)
    assert individual.startswith(b"%PDF")
    assert individual.count(b"/Subtype /Image") == 2  # a foto da ANA + a da FURADEIRA

    # Sem nenhuma retirada: as pizzas viram aviso e o PDF sai.
    vazio = cf.gerar_pdf(cf.montar(agora=AGORA, custodias=[]), raiz_static=raiz, colaborador={"matricula": "9", "nome": "X"})
    assert vazio.startswith(b"%PDF")


# ---------- rotas ----------

def _rotas(app, monkeypatch):
    from flask_login import LoginManager

    from galint_flask.utils.formatters import format_currency_br
    from galint_flask.views import ferramentas, tool_custody

    app.template_folder = str(__import__("pathlib").Path(__file__).parents[1] / "galint_flask" / "templates")
    app.jinja_env.filters["currency_br"] = format_currency_br
    app.register_blueprint(ferramentas.blueprint)
    app.register_blueprint(tool_custody.bp)
    db.session.add(Usuario(matricula="9", nome="ADM", setor="ADM", is_admin=1))
    db.session.commit()
    login = LoginManager(app)
    quem = {"matricula": "9"}
    login.request_loader(lambda _request: db.session.get(Usuario, quem["matricula"]))
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: AGORA))
    return app.test_client(), quem


def test_modal_do_colaborador_traz_kit_custodias_perdas_e_pizzas(app, monkeypatch):
    _cenario()
    cliente, _ = _rotas(app, monkeypatch)
    resposta = cliente.get(f"/ferramentas/custodia/colaborador/{ANA}/resumo?de=2026-09-01&ate=2026-12-20")
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'data-titulo="ANA"' in html
    for trecho in ("Bolsa · kit", "Custódia diária", "Custódia permanente", "Perdas · quebras", "Mais usadas",
                   "Mais perdidas e quebradas", "ferr-pizza-svg", "FURADEIRA", "ESCADA", "R$ 450,00", "R$ 200,00*",
                   "/static/uploads/itens/fur.png", f"/controle-ferramentas/funcionario/{ANA}",
                   f"/ferramentas/custodia.pdf?matricula={ANA}"):
        assert trecho in html, trecho
    assert "EM POSSE · 40 D" in html


def test_pdf_individual_pela_rota_aceita_as_datas_do_modal_de_periodo(app, monkeypatch):
    _cenario()
    cliente, quem = _rotas(app, monkeypatch)
    resposta = cliente.get(f"/ferramentas/custodia.pdf?matricula={ANA}&data_inicio=2026-11-01&data_fim=2026-11-30")
    assert resposta.status_code == 200 and resposta.mimetype == "application/pdf"
    assert f"CUSTODIA-FERRAMENTAS-20261101-20261130-{ANA}.pdf" in resposta.headers["Content-Disposition"]
    assert resposta.data.startswith(b"%PDF")

    from flask import g

    g.pop("_login_user", None)  # o contexto do teste fica aberto entre as chamadas e guardaria o administrador
    quem["matricula"] = ANA  # não administrador: sem PDF com valores
    assert cliente.get(f"/ferramentas/custodia.pdf?matricula={ANA}").status_code == 302


# ---------- telas ----------

def test_pagina_do_colaborador_tem_fotos_pizzas_e_as_abas_novas(app):
    from test_colaborador_pagina import _ambiente, _employee

    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    painel = cf.montar(agora=AGORA, matricula=ANA, custodias=cf.carregar(AGORA, matricula=ANA))
    diaria = cf.resumo_diaria(painel["colaboradores"][0].custodias)
    pagina, chamados = _ambiente()
    employee = _employee()
    employee["active_tools"][0]["foto_path"] = "uploads/itens/fur.png"
    comum = dict(employee=employee, pode_gerir=True, excluido_em=None, valor_em_posse=450.0, extrato=None, cadastro=None,
                 setores=[], telegram_ativo=False, relatorio_inicio_padrao="2026-12-01", relatorio_fim_padrao="2026-12-20",
                 painel=painel, diaria=diaria)
    html = {}
    for aba in ("ferramentas", "diaria", "perdas"):
        with pagina.test_request_context("/"):
            html[aba] = pagina.jinja_env.get_template("tool_custody/detail.html").render(aba=aba, **comum)
    assert chamados == []
    for texto in html.values():
        assert ">Custódia diária" in texto and ">Perdas" in texto
        assert "Completo (fotos e gráficos)" in texto and 'name="matricula"' in texto

    ferramentas = html["ferramentas"]
    assert 'class="ferr-foto is-md" src="/static"' in ferramentas  # foto da FURADEIRA (url_for falso do teste)
    assert "ferr-foto-vazia is-md" in ferramentas  # a ESCADA sem foto fica com o espaço
    assert "Ferramentas que mais usou · 3 retiradas" in ferramentas and "As que mais perde e quebra" in ferramentas
    assert 'data-acao="devolver"' in ferramentas  # as ações continuam

    assert "As que mais ficam em atraso" in html["diaria"] and "ATRASADA" in html["diaria"]
    assert "Passaram do prazo" in html["diaria"] and "20,5 d" in html["diaria"]
    assert "Nenhuma perda ou quebra." in html["perdas"]

    # Sem histórico (falha na leitura), a página abre igual, sem as pizzas.
    with pagina.test_request_context("/"):
        sem = pagina.jinja_env.get_template("tool_custody/detail.html").render(aba="ferramentas", **{**comum, "painel": None})
    assert "ferr-pizzas" not in sem and 'data-acao="devolver"' in sem


def test_perdas_do_colaborador_mostram_motivo_e_valor(app):
    from test_colaborador_pagina import _ambiente, _employee

    from galint_flask.services import custodia_ferramentas as cf

    _cenario()
    painel = cf.montar(agora=AGORA, matricula=BETO, custodias=cf.carregar(AGORA, matricula=BETO))
    pagina, _ = _ambiente()
    with pagina.test_request_context("/"):
        html = pagina.jinja_env.get_template("tool_custody/detail.html").render(
            employee=_employee(), aba="perdas", pode_gerir=False, excluido_em=None, valor_em_posse=0.0, extrato=None,
            cadastro=None, setores=[], telegram_ativo=False, painel=painel,
            diaria=cf.resumo_diaria(painel["colaboradores"][0].custodias),
        )
    assert "MARTELO" in html and "sumiu na obra" in html and "PERDIDA" in html
    assert "50,0%" in html  # 1 perda em 2 retiradas
    assert "Completo (fotos e gráficos)" not in html  # PDF com valores só para administrador


def test_aba_custodia_abre_o_modal_ao_clicar_no_colaborador():
    from pathlib import Path

    html = (Path(__file__).parents[1] / "galint_flask" / "templates" / "ferramentas" / "index.html").read_text(encoding="utf-8")
    assert "data-cus-resumo=\"{{ url_for('ferramentas.custodia_colaborador_resumo'" in html
    assert 'id="cusResumoModal"' in html and "evento.ctrlKey || evento.metaKey" in html
    assert "formaction=\"{{ url_for('ferramentas.custodia_pdf') }}\"" in html
