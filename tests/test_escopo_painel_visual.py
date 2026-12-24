"""Painel Visual do Relatório de Escopo e fotos dos itens no XLSX (24/12/2026).

Pedidos do usuário: "quero que meu relatório de ESCOPO GERAL seja assim!!" (modelo do Gemini: cartões, navegação com
link para as abas, gráficos de valor e de saídas por categoria e de entradas x saídas por mês, "Voltar ao Painel" em
cada aba) e "tem que ter fotos dos itens".
Erro achado junto: a tabela da Fotografia Contábil lia chaves que a análise por categoria não tem ("itens" e
"valor_total"), e as colunas Itens e Valor total saíam zeradas.
"""
from datetime import datetime
from io import BytesIO

import pytest
from flask import Flask
from openpyxl import load_workbook
from PIL import Image as PILImage
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, Item, Saida, Usuario

PAINEL = "Painel Visual"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="escopo", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


def _raiz_com_fotos(tmp_path):
    raiz = tmp_path / "static"
    (raiz / "uploads" / "itens").mkdir(parents=True)
    PILImage.new("RGB", (600, 400), (200, 30, 30)).save(raiz / "uploads" / "itens" / "fur.jpg")
    PILImage.new("RGBA", (300, 500), (0, 0, 0, 0)).save(raiz / "uploads" / "itens" / "tinta.png")  # fundo transparente
    return raiz


def _cenario():
    db.session.add(Usuario(matricula="1", nome="ANA", setor="ALMOX"))
    db.session.add_all([
        Item(codigo_item="FUR", descricao="FURADEIRA", unidade="Unidade", categoria="Ferramentas", setor="ALMOX",
             preco_compra_unitario=450.0, foto_path="uploads/itens/fur.jpg"),
        Item(codigo_item="TIN", descricao="TINTA ACRILICA", unidade="Unidade", categoria="Pintura", setor="ALMOX",
             preco_reposicao_unitario=200.0, foto_path="uploads/itens/tinta.png"),
        Item(codigo_item="MAR", descricao="MARTELO", unidade="Unidade", categoria="Ferramentas", setor="ALMOX",
             preco_compra_unitario=35.0),
    ])
    db.session.flush()
    for codigo, quantidade, mes in (("FUR", 4, 1), ("TIN", 10, 2), ("MAR", 6, 2)):
        db.session.add(Entrada(codigo_item=codigo, matricula="1", quantidade=quantidade, data_entrada=datetime(2026, mes, 5, 9)))
    for codigo, mes in (("FUR", 3), ("FUR", 4), ("TIN", 4), ("MAR", 5), ("MAR", 5), ("MAR", 6)):
        db.session.add(Saida(codigo_item=codigo, matricula="1", quantidade=1, data_saida=datetime(2026, mes, 10, 10),
                             local_servico="BLOCO 1"))
    db.session.commit()


def _gerar(tmp_path, **extras):
    from galint_flask.services.scope_report_service import ScopeReportService

    buffer = ScopeReportService.generate_executive_scope_report(raiz_static=_raiz_com_fotos(tmp_path), **extras)
    return load_workbook(BytesIO(buffer.getvalue()))


def _celulas(ws, max_row=60):
    return [c for row in ws.iter_rows(max_row=max_row) for c in row if c.value not in (None, "")]


def test_painel_visual_e_a_primeira_aba_com_cartoes_links_graficos_e_fotos(app, tmp_path):
    _cenario()
    wb = _gerar(tmp_path, gerado_por="JEFERSON DOS SANTOS")

    assert wb.sheetnames[0] == PAINEL
    assert wb.active.title == PAINEL
    ws = wb[PAINEL]
    assert ws["B2"].value == "RELATÓRIO EXECUTIVO DE ESCOPO GERAL — ALMOXARIFADO"
    assert "por JEFERSON DOS SANTOS" in ws["B3"].value

    # Cartões: das mesmas contas das outras abas (nada fixo).
    assert ws["B7"].value == "ITENS NO ESCOPO" and ws["B8"].value == 3
    assert ws["B11"].value == "SAÍDAS REGISTRADAS" and ws["B12"].value == 6
    assert ws["B13"].value == "3 entradas no histórico"
    assert "2 categorias" in ws["B9"].value

    # Um link para cada aba do relatório.
    destinos = {c.hyperlink.location for c in _celulas(ws, 25) if c.hyperlink}
    assert destinos == {f"'{nome}'!A1" for nome in wb.sheetnames[1:]}

    # 3 gráficos (PNG) + a vitrine com as fotos dos destaques.
    formatos = [img.format for img in ws._images]
    assert formatos.count("png") == 3
    assert formatos.count("jpeg") >= 2
    assert any(c.value == "SEM FOTO" for c in ws._cells.values())  # o martelo não tem foto
    assert ws.page_setup.orientation == "landscape"


def test_cada_aba_tem_o_voltar_ao_painel_e_sai_em_paisagem(app, tmp_path):
    _cenario()
    wb = _gerar(tmp_path)

    for nome in wb.sheetnames[1:]:
        ws = wb[nome]
        voltar = [c for c in _celulas(ws, 15) if c.hyperlink and "Voltar ao Painel Visual" in str(c.value)]
        assert len(voltar) == 1, nome
        assert voltar[0].hyperlink.location == f"'{PAINEL}'!A1"
        assert ws.page_setup.orientation == "landscape", nome
        assert ws.sheet_properties.pageSetUpPr.fitToPage, nome


def test_abas_de_itens_tem_coluna_foto_e_analise_p_venda_segue_as_colunas_novas(app, tmp_path):
    _cenario()
    wb = _gerar(tmp_path)

    det = wb["Detalhamento"]
    cabecalho = next(r for r in det.iter_rows() if r[1].value == "Codigo")
    assert [c.value for c in cabecalho[:3]] == ["Foto", "Codigo", "Descricao"]
    linhas = {det.cell(row=r, column=2).value: r for r in range(cabecalho[0].row + 1, cabecalho[0].row + 4)}
    assert set(linhas) == {"FUR", "TIN", "MAR"}
    fotos = {img.anchor._from.row + 1 for img in det._images}
    assert {img.anchor._from.col for img in det._images} == {0}
    assert fotos == {linhas["FUR"], linhas["TIN"]}
    assert det.cell(row=linhas["MAR"], column=1).value == "sem foto"
    assert det.cell(row=linhas["FUR"], column=15).value == "Manter"
    assert det.cell(row=linhas["FUR"], column=16).value.startswith('=IF($O')
    assert det.column_dimensions["P"].hidden

    # A Análise P/Venda busca no Detalhamento por letra: código agora em B, contador de "Excesso" em P.
    venda = wb["Analise P Venda"]
    primeira = next(c.value for row in venda.iter_rows() for c in row if str(c.value or "").startswith("=IFERROR(INDEX("))
    assert primeira.startswith("=IFERROR(INDEX(Detalhamento!$B$")
    assert "MATCH(1,Detalhamento!$P$" in primeira

    for nome in ("Rankings", "Reposicao e Mercado"):
        ws = wb[nome]
        assert any(c.value == "Foto" for c in _celulas(ws, 40)), nome
        assert ws._images, nome


def test_fotografia_contabil_mostra_itens_e_valor_total_por_categoria(app, tmp_path):
    _cenario()
    wb = _gerar(tmp_path)

    ws = wb["Fotografia Contabil"]
    linhas = {r[0]: r for r in ws.iter_rows(values_only=True) if r and r[0] in ("Ferramentas", "Pintura")}
    assert linhas["Ferramentas"][1] == 2
    assert linhas["Pintura"][1] == 1
    for linha in linhas.values():
        assert linha[7] == pytest.approx((linha[5] or 0) + (linha[6] or 0))
    assert linhas["Ferramentas"][7] > 0


def test_sem_pasta_de_fotos_o_relatorio_sai_igual_sem_as_miniaturas(app, tmp_path):
    from galint_flask.services.scope_report_service import ScopeReportService

    _cenario()
    buffer = ScopeReportService.generate_executive_scope_report(raiz_static=tmp_path / "nao_existe")
    wb = load_workbook(BytesIO(buffer.getvalue()))
    assert wb.sheetnames[0] == PAINEL
    assert not wb["Detalhamento"]._images
    assert [img.format for img in wb[PAINEL]._images] == ["png", "png", "png"]


def test_graficos_sao_png_no_dobro_do_tamanho_e_aguentam_escopo_vazio():
    from galint_flask.services import escopo_painel_visual as pv

    png = pv.grafico_barras_horizontais(
        "Valor", [("A", [100.0, 50.0]), ("B", [10.0, 0.0])], [("Documentado", pv.NAVY), ("Estimado", pv.OURO)],
        largura=400, altura=200, rotulo_valor=pv._reais_inteiro, eixo_moeda=True,
    )
    assert PILImage.open(BytesIO(png)).size == (800, 400)
    vazio = pv.grafico_colunas_agrupadas("Mês", [], [("Entradas", pv.TEAL, [])], largura=300, altura=150)
    assert PILImage.open(BytesIO(vazio)).size == (600, 300)
    assert pv._eixo_reais(2500) == "R$ 2,5k"
    assert pv._eixo_reais(20000) == "R$ 20k"
    assert pv._passo(11.8, inteiro=True) == 5
