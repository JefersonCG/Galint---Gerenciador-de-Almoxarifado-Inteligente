"""Relatório da custódia de ferramentas em Excel, com abas (07/12/2026).

Pedido do usuário: "cria um relatório em xls com abas tanto de cada colaborador, e com o coletivo, com estimativas e
porcetagem de alto uso. de ferramentas que mais saem. com as fotos em miniatura para melhor entendimento. Igual ao pdf,
sendo que com as abas para o melhor entendimento."

O openpyxl não calcula fórmulas: aqui se confere que elas existem e apontam para as linhas certas. A conta em si foi
conferida no Excel (recalcular e ler de volta, 0 erros) ao fazer o relatório.
"""
from io import BytesIO

from openpyxl import load_workbook
from PIL import Image as PILImage

from test_colaborador_graficos import _rotas
from test_custodia_ferramentas import AGORA, ANA, BETO, RONALDO, _cenario, app  # noqa: F401 - fixture

FIXAS = ["Coletivo", "Colaboradores", "Em posse", "Perdas e quebras", "Meses", "Histórico"]


def _raiz_com_foto(tmp_path):
    raiz = tmp_path / "static"
    (raiz / "uploads" / "itens").mkdir(parents=True)
    PILImage.new("RGB", (600, 400), (200, 30, 30)).save(raiz / "uploads" / "itens" / "fur.png")
    return raiz


def _linhas_da_tabela(ws, primeira):
    """Linhas de dados a partir de `primeira`, até a linha "Total"."""
    linhas = []
    r = primeira
    while ws.cell(row=r, column=2).value not in (None, "Total") and ws.cell(row=r, column=1).value != "Total":
        linhas.append(r)
        r += 1
    return linhas, r


def test_excel_coletivo_tem_aba_de_cada_colaborador_formulas_fotos_e_roscas(app, tmp_path):
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.services import custodia_xlsx as rx

    _cenario()
    dados = rx.gerar_xlsx(cf.montar(agora=AGORA), raiz_static=_raiz_com_foto(tmp_path), gerado_por="JEFERSON")
    wb = load_workbook(BytesIO(dados))

    assert wb.sheetnames[:6] == FIXAS
    pessoas = wb.sheetnames[6:]
    assert set(pessoas) == {"ANA", "RONALDO", "X BETO"}
    assert pessoas[-1] == "X BETO"  # ex-funcionário por último, com a aba em vermelho
    assert wb["X BETO"].sheet_properties.tabColor.rgb.endswith("DC2626")

    ws = wb["Coletivo"]
    primeira = rx.LINHA_USO + 2
    linhas, total = _linhas_da_tabela(ws, primeira)
    assert [ws.cell(row=r, column=3).value for r in linhas] == ["FUR", "MAR", "ESC"]  # da que mais sai à que menos sai
    assert ws.cell(row=primeira, column=4).value == 3
    assert ws.cell(row=total, column=4).value == f"=SUM(D{primeira}:D{total - 1})"
    # % do uso, % acumulado, classe ABC e estimativas: fórmulas (mudam se a premissa mudar).
    assert ws.cell(row=primeira, column=5).value == f"=IF($D${total}=0,0,D{primeira}/$D${total})"
    assert ws.cell(row=primeira, column=6).value == f"=SUM(E${primeira}:E{primeira})"
    classe = ws.cell(row=primeira, column=7).value
    assert classe.startswith("=IF(") and "A · Alto uso" in classe and "$C$6" in classe and "$C$7" in classe
    assert ws.cell(row=primeira, column=8).value == f"=D{primeira}/$F$5"
    assert ws.cell(row=primeira, column=9).value == f"=H{primeira}*12"
    # Cartão de retiradas puxa o total da tabela; estimativas puxam os cartões e os meses.
    assert ws.cell(row=rx.LINHA_CARTOES + 1, column=4).value == f"=D{total}"
    assert ws.cell(row=rx.LINHA_ESTIMATIVAS + 1, column=3).value == f"=D{rx.LINHA_CARTOES + 1}/$F$5"
    assert ws["F5"].value.startswith("=MAX(1,(D5-C5+1)/")
    # Premissas em azul sobre amarelo, com nota explicando.
    for celula in ("C6", "C7", "C8"):
        assert ws[celula].font.color.rgb.endswith(rx.ENTRADA_COR) and ws[celula].comment is not None
    assert (ws["C6"].value, ws["C7"].value) == (rx.LIMITE_ALTO_USO, rx.LIMITE_USO_MEDIO)

    # Fotos em miniatura (só a FURADEIRA tem foto: uso e atrasadas) e 3 roscas (usadas, perdidas, quem mais perde).
    assert len(ws._images) == 2
    assert len(ws._charts) == 3
    assert ws.column_dimensions["X"].hidden and ws.column_dimensions["Y"].hidden  # apoio das roscas, fora da impressão
    assert all(grafico.visible_cells_only is False for grafico in ws._charts)
    assert len(wb["X BETO"]._charts) == 2  # perdeu o MARTELO: rosca de uso e de perdas
    assert len(wb["ANA"]._charts) == 1  # não perdeu nada: no lugar da rosca de perdas vai o aviso
    assert any(c.value == "Mais perdidas e quebradas: Nenhuma perda ou quebra no período."
               for linha in wb["ANA"].iter_rows(min_row=rx.LINHA_GRAFICOS, max_row=rx.LINHA_GRAFICOS + 3) for c in linha)
    assert len(wb["Meses"]._charts) == 1

    # Colaboradores: o nome leva para a aba da pessoa e o % é fórmula sobre o total.
    colab = wb["Colaboradores"]
    links = {c.value: c.hyperlink.location for c in colab["A"] if c.hyperlink is not None}
    assert links["ANA"] == "'ANA'!A1" and links["X BETO"] == "'X BETO'!A1"
    linha_ana = next(c.row for c in colab["A"] if c.value == "ANA")
    assert colab.cell(row=linha_ana, column=5).value.startswith(f"=IF(")
    # A aba da pessoa volta para Colaboradores.
    voltar = next(c for linha in wb["ANA"].iter_rows(max_row=3) for c in linha if c.value == "← Colaboradores")
    assert voltar.hyperlink.location == "'Colaboradores'!A1"

    # Tudo em Arial.
    fontes = {c.font.name for aba in wb.worksheets for linha in aba.iter_rows() for c in linha if c.value is not None}
    assert fontes == {"Arial"}


def test_excel_individual_tem_a_aba_da_pessoa_meses_e_historico(app, tmp_path):
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.services import custodia_xlsx as rx

    _cenario()
    painel = cf.montar(agora=AGORA, matricula=ANA, custodias=cf.carregar(AGORA, matricula=ANA))
    pessoa = {"matricula": ANA, "nome": "ANA", "cargo": "ZELADORA", "setor": "ZELADORIA", "ex": False}
    wb = load_workbook(BytesIO(rx.gerar_xlsx(painel, raiz_static=_raiz_com_foto(tmp_path), filtro="ANA (1001)", colaborador=pessoa)))

    assert wb.sheetnames == ["ANA", "Meses", "Histórico"]
    ws = wb["ANA"]
    assert ws["A1"].value == "ANA · custódia de ferramentas"
    assert "Matrícula 1001" in ws["A3"].value and "ZELADORA" in ws["A3"].value
    assert not any(c.value == "← Colaboradores" for linha in ws.iter_rows(max_row=3) for c in linha)
    assert len(ws._charts) == 1  # a ANA não perdeu nada: só a rosca de uso
    assert len(ws._images) >= 1  # a foto da FURADEIRA
    textos = {c.value for linha in ws.iter_rows() for c in linha if isinstance(c.value, str)}
    assert any(t.startswith("Em posse agora · ") for t in textos)
    assert any(t.startswith("Perdas e quebras no período · ") for t in textos)
    assert "Quem mais perde e quebra" not in textos  # só no coletivo

    # Sem nenhuma custódia o Excel sai mesmo assim, com os avisos no lugar das roscas.
    vazio = cf.montar(agora=AGORA, custodias=[])
    wb = load_workbook(BytesIO(rx.gerar_xlsx(vazio, raiz_static=tmp_path, colaborador={"matricula": "9", "nome": "X"})))
    assert wb.sheetnames == ["X", "Meses", "Histórico"] and wb["X"]._charts == []


def test_totais_de_cada_pessoa_somam_o_coletivo(app):
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.services.custodia_xlsx import _janela

    _cenario()
    painel = cf.montar(agora=AGORA)
    inicio_dt, fim_dt = _janela(painel)
    todas = [c for col in painel["colaboradores"] for c in col.custodias]
    assert cf.totais(todas, inicio_dt, fim_dt) == painel["totais"]
    por_pessoa = [cf.totais(col.custodias, inicio_dt, fim_dt) for col in painel["colaboradores"]]
    for chave in ("retiradas", "devolvidas", "perdidas", "quebradas", "diarias", "permanentes"):
        assert sum(t[chave]["qtd"] for t in por_pessoa) == painel["totais"][chave]["qtd"], chave
    assert sum(cf.estatisticas(col.custodias, inicio_dt, fim_dt)["total_retiradas"] for col in painel["colaboradores"]) \
        == painel["uso"]["total_retiradas"]


def test_nome_de_aba_valido_e_unico():
    from galint_flask.services.custodia_xlsx import _Livro

    livro = _Livro(raiz_static=None)
    assert livro.reservar("Coletivo") == "Coletivo"
    assert livro.reservar("coletivo") == "coletivo (2)"  # o Excel não diferencia maiúsculas
    assert livro.reservar("JOÃO/SILVA [OBRA]: A*B?") == "JOÃO SILVA OBRA A B"
    longo = livro.reservar("MARIA APARECIDA DOS SANTOS OLIVEIRA DE SOUZA")
    assert len(longo) <= 31
    outro = livro.reservar("MARIA APARECIDA DOS SANTOS OLIVEIRA DE SOUZA")
    assert len(outro) <= 31 and outro.endswith("(2)") and outro != longo
    assert livro.reservar("") == "Aba"


def test_rota_do_excel_individual_e_coletivo_so_para_administrador(app, monkeypatch):
    _cenario()
    cliente, quem = _rotas(app, monkeypatch)
    tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    resposta = cliente.get(f"/ferramentas/custodia.xlsx?matricula={ANA}&data_inicio=2026-11-01&data_fim=2026-11-30")
    assert resposta.status_code == 200 and resposta.mimetype == tipo
    assert f"CUSTODIA-FERRAMENTAS-20261101-20261130-{ANA}.xlsx" in resposta.headers["Content-Disposition"]
    assert load_workbook(BytesIO(resposta.data)).sheetnames == ["ANA", "Meses", "Histórico"]

    resposta = cliente.get("/ferramentas/custodia.xlsx?de=2026-09-01&ate=2026-12-20")
    assert resposta.status_code == 200
    assert "CUSTODIA-FERRAMENTAS-20260901-20261220.xlsx" in resposta.headers["Content-Disposition"]
    assert load_workbook(BytesIO(resposta.data)).sheetnames[:6] == FIXAS

    from flask import g

    g.pop("_login_user", None)  # o contexto do teste fica aberto entre as chamadas e guardaria o administrador
    quem["matricula"] = ANA
    assert cliente.get("/ferramentas/custodia.xlsx").status_code == 302


def test_botoes_do_excel_nas_telas():
    from pathlib import Path

    raiz = Path(__file__).parents[1] / "galint_flask" / "templates"
    for arquivo in ("ferramentas/index.html", "ferramentas/_colaborador_resumo.html", "tool_custody/detail.html"):
        assert "custodia_xlsx" in (raiz / arquivo).read_text(encoding="utf-8"), arquivo
