"""Relatório Excel da custódia de ferramentas (07/12/2026), irmão do PDF completo.

Pedido do usuário: "cria um relatório em xls com abas tanto de cada colaborador, e com o coletivo, com estimativas e
porcetagem de alto uso. de ferramentas que mais saem. com as fotos em miniatura para melhor entendimento. Igual ao pdf,
sendo que com as abas para o melhor entendimento."

Abas do coletivo: Coletivo (cartões, premissas, estimativas, roscas, uso por ferramenta com a curva ABC, mais perdidas,
mais atrasadas e quem mais perde), Colaboradores (uma linha por pessoa, com link para a aba dela), uma aba por
colaborador (o mesmo painel, mais o que está em posse e as perdas, com foto), Em posse, Perdas e quebras, Meses e
Histórico (todas as retiradas, com filtro). Individual: a aba da pessoa, Meses e Histórico.

Percentuais, acumulado, classe de uso, totais e estimativas são fórmulas: mudar um número ou uma premissa (limites da
curva ABC, dias do mês) recalcula a planilha. Os números de entrada (contagens e valores) vêm das mesmas contas do PDF
(`custodia_ferramentas.estatisticas` e `totais`).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from .custodia_ferramentas import (
    ATRASO_DIAS,
    COR_OUTRAS,
    CORES_PIZZA,
    Colaborador,
    Custodia,
    UsoFerramenta,
    _caminho_da_foto,
    _norm,
    _quando_fechou,
    estatisticas,
    totais,
)

FONTE = "Arial"
LIMITE_ALTO_USO = 0.80  # classe A: as ferramentas que fazem os primeiros 80% das retiradas
LIMITE_USO_MEDIO = 0.95  # classe B: até 95%; o resto é C
DIAS_POR_MES = 30.4375  # 365,25 / 12
FATIAS = 5  # as 5 maiores com cor própria na rosca; o resto vira "Outras"

MOEDA = '"R$" #,##0.00;-"R$" #,##0.00;"-"'
PCT = '0.0%;-0.0%;"-"'
INTEIRO = '#,##0;-#,##0;"-"'
DECIMAL = '#,##0.0;-#,##0.0;"-"'
DATA = "dd/mm/yyyy"
DATA_HORA = "dd/mm/yyyy hh:mm"

TEXTO = "1F2937"
CINZA = "6B7280"
TITULO = "111827"
CAB_USO = "1F2937"
CAB_PERDAS = "9A3412"
CAB_ATRASO = "7F1D1D"
CAB_POSSE = "1E3A8A"
CAB_MESES = "374151"
ENTRADA_COR = "0000FF"  # premissa que pode ser mudada: azul sobre amarelo
ENTRADA_FUNDO = "FFF9C4"
ZEBRA = "F5F6F8"
TOTAL_FUNDO = "E5E7EB"
LINHA = "D1D5DB"

LARGURA_FOTO_COL = 8.5  # caracteres (~64 px)
LADO_FOTO = 40  # px
ALTURA_FOTO = 33  # pt (~44 px)

# Cartões: rótulo, chave em totais, cor da faixa, se tem valor em R$.
CARTOES = (
    ("Retiradas no período", "retiradas", "374151"),
    ("Custódia diária", "diarias", "D97706"),
    (f"Atrasadas (+{ATRASO_DIAS} dias)", "atrasadas", "DC2626"),
    ("Permanentes", "permanentes", "1E3A8A"),
    ("Devoluções", "devolvidas", "059669"),
    ("Perdidas", "perdidas", "DC2626"),
    ("Quebradas", "quebradas", "EA580C"),
)


def _estilos():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    return Alignment, Border, Font, PatternFill, Side


class _Livro:
    """A pasta de trabalho, com nomes de aba únicos e as miniaturas (uma leitura de arquivo por ferramenta)."""

    def __init__(self, raiz_static: Path) -> None:
        from openpyxl import Workbook

        self.wb = Workbook()
        self.raiz = raiz_static
        self._vazia = True
        self._nomes: set[str] = set()
        self._fotos: dict[str, tuple[bytes, int, int] | None] = {}

    def reservar(self, nome: str) -> str:
        """Nome válido de aba (até 31 letras, sem []:*?/\\) e único."""
        limpo = re.sub(r"[\[\]:*?/\\]", " ", str(nome or "")).strip().strip("'") or "Aba"
        limpo = re.sub(r"\s+", " ", limpo)[:31].strip()
        candidato, n = limpo, 2
        while candidato.lower() in self._nomes:
            sufixo = f" ({n})"
            candidato = limpo[: 31 - len(sufixo)].rstrip() + sufixo
            n += 1
        self._nomes.add(candidato.lower())
        return candidato

    def aba(self, nome_reservado: str):
        if self._vazia:
            ws = self.wb.active
            ws.title = nome_reservado
            self._vazia = False
        else:
            ws = self.wb.create_sheet(nome_reservado)
        ws.sheet_view.showGridLines = False
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        return ws

    def _miniatura(self, codigo: str, foto_path: str | None) -> tuple[bytes, int, int] | None:
        if codigo not in self._fotos:
            self._fotos[codigo] = None
            caminho = _caminho_da_foto(foto_path, self.raiz)
            if caminho is not None:
                try:
                    from PIL import Image as PILImage, ImageOps

                    with PILImage.open(caminho) as original:
                        imagem = ImageOps.exif_transpose(original).convert("RGB")
                    imagem.thumbnail((88, 88))
                    saida = BytesIO()
                    imagem.save(saida, format="JPEG", quality=78)
                    self._fotos[codigo] = (saida.getvalue(), imagem.width, imagem.height)
                except Exception:  # noqa: BLE001 - foto ilegível: a célula fica sem foto
                    self._fotos[codigo] = None
        return self._fotos[codigo]

    def foto(self, ws, linha: int, codigo: str, foto_path: str | None, coluna: int = 1) -> bool:
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU

        dados = self._miniatura(codigo, foto_path)
        if dados is None:
            return False
        jpeg, largura, altura = dados
        escala = LADO_FOTO / max(largura, altura)
        largura, altura = max(1, round(largura * escala)), max(1, round(altura * escala))
        imagem = XLImage(BytesIO(jpeg))  # um BytesIO por imagem: o openpyxl fecha o arquivo ao salvar
        imagem.width, imagem.height = largura, altura
        inicio = AnchorMarker(
            col=coluna - 1, colOff=pixels_to_EMU(max(2, (64 - largura) // 2)),
            row=linha - 1, rowOff=pixels_to_EMU(max(2, (44 - altura) // 2)),
        )
        imagem.anchor = OneCellAnchor(_from=inicio, ext=XDRPositiveSize2D(pixels_to_EMU(largura), pixels_to_EMU(altura)))
        ws.add_image(imagem)
        return True

    def salvar(self) -> bytes:
        saida = BytesIO()
        self.wb.save(saida)
        return saida.getvalue()


# ---------------------------------------------------------------- células


def _c(ws, linha: int, coluna: int, valor: Any = None, *, negrito: bool = False, tamanho: float = 10, cor: str = TEXTO,
       fundo: str | None = None, formato: str | None = None, alinhar: str | None = None, quebra: bool = False,
       borda: bool = False, italico: bool = False, sublinhado: bool = False):
    Alignment, Border, Font, PatternFill, Side = _estilos()
    celula = ws.cell(row=linha, column=coluna)
    if valor is not None:
        celula.value = valor
    celula.font = Font(name=FONTE, size=tamanho, bold=negrito, italic=italico, color=cor,
                       underline="single" if sublinhado else None)
    if fundo:
        celula.fill = PatternFill("solid", fgColor=fundo)
    if formato:
        celula.number_format = formato
    celula.alignment = Alignment(horizontal=alinhar, vertical="center", wrap_text=quebra)
    if borda:
        fino = Side(style="thin", color=LINHA)
        celula.border = Border(left=fino, right=fino, top=fino, bottom=fino)
    return celula


def _nota(celula, texto: str) -> None:
    from openpyxl.comments import Comment

    comentario = Comment(texto, "GALINT")
    comentario.width, comentario.height = 320, 110
    celula.comment = comentario


def _link_para_aba(celula, aba: str) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    celula.hyperlink = Hyperlink(ref=celula.coordinate, location=f"'{aba}'!A1", display=str(celula.value or ""))


def _larguras(ws, larguras: dict[str, float]) -> None:
    for letra, largura in larguras.items():
        ws.column_dimensions[letra].width = largura


def _titulo(ws, titulo: str, subtitulo: str, ultima_coluna: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ultima_coluna)
    _c(ws, 1, 1, titulo, negrito=True, tamanho=14, cor="FFFFFF", fundo=TITULO)
    ws.row_dimensions[1].height = 26
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ultima_coluna)
    _c(ws, 2, 1, subtitulo, tamanho=9, cor=CINZA)


def _secao(ws, linha: int, texto: str, coluna: int = 2) -> None:
    _c(ws, linha, coluna, texto, negrito=True, tamanho=12)
    ws.row_dimensions[linha].height = 20


def _tabela(
    livro: _Livro, ws, linha: int, titulo: str | None, colunas: list[tuple[str, str | None, str | None]],
    linhas: list[list[Any]], cor: str, *, fotos: list[tuple[str, str | None]] | None = None,
    total: dict[int, str] | None = None, vazio: str = "Nenhuma no período.", primeira_coluna: int = 1,
    notas: dict[int, str] | None = None, filtro: bool = False,
) -> dict[str, int]:
    """Tabela com cabeçalho colorido, zebra e linha de total. `colunas` = (rótulo, formato, alinhamento).
    Valores que começam com "=" são fórmulas: {r} vira a linha, {a}/{b} (no total) a primeira e a última linha."""
    if titulo:
        _secao(ws, linha, titulo)
        linha += 1
    cabecalho = linha
    for i, (rotulo, _formato, _alinhar) in enumerate(colunas):
        celula = _c(ws, linha, primeira_coluna + i, rotulo, negrito=True, cor="FFFFFF", fundo=cor, alinhar="center",
                    quebra=True, borda=True, tamanho=9)
        if notas and i in notas:
            _nota(celula, notas[i])
    ws.row_dimensions[linha].height = 40  # até 3 linhas ("Perdas previstas 12 meses")
    linha += 1
    primeira = linha
    if not linhas:
        _c(ws, linha, primeira_coluna + min(1, len(colunas) - 1), vazio, italico=True, cor=CINZA)
        return {"cabecalho": cabecalho, "primeira": primeira, "ultima": primeira - 1, "total": 0, "proxima": linha + 2}
    for n, valores in enumerate(linhas):
        fundo = ZEBRA if n % 2 else None
        for i, valor in enumerate(valores):
            formato, alinhar = colunas[i][1], colunas[i][2]
            if isinstance(valor, str) and valor.startswith("="):
                valor = valor.replace("{r}", str(linha))
            _c(ws, linha, primeira_coluna + i, valor, formato=formato, alinhar=alinhar, fundo=fundo, borda=True,
               quebra=isinstance(valor, str) and not valor.startswith("="))
        if fotos is not None:
            codigo, foto_path = fotos[n]
            livro.foto(ws, linha, codigo, foto_path, coluna=primeira_coluna)
            ws.row_dimensions[linha].height = ALTURA_FOTO
        linha += 1
    ultima = linha - 1
    linha_total = 0
    if total:
        linha_total = linha
        for i in range(len(colunas)):
            _c(ws, linha, primeira_coluna + i, fundo=TOTAL_FUNDO, borda=True, negrito=True)
        rotulo = next((i for i in range(len(colunas)) if i not in total and not (fotos is not None and i == 0)), None)
        if rotulo is not None:
            _c(ws, linha, primeira_coluna + rotulo, "Total", negrito=True, fundo=TOTAL_FUNDO, borda=True)
        for i, formula in total.items():
            texto = formula.replace("{a}", str(primeira)).replace("{b}", str(ultima)).replace("{r}", str(linha))
            _c(ws, linha, primeira_coluna + i, texto, negrito=True, fundo=TOTAL_FUNDO, borda=True,
               formato=colunas[i][1], alinhar=colunas[i][2])
        linha += 1
    if filtro:
        from openpyxl.utils import get_column_letter

        ws.auto_filter.ref = (
            f"{get_column_letter(primeira_coluna)}{cabecalho}:"
            f"{get_column_letter(primeira_coluna + len(colunas) - 1)}{ultima}"
        )
    return {"cabecalho": cabecalho, "primeira": primeira, "ultima": ultima, "total": linha_total, "proxima": linha + 1}


def _rosca(ws, ancora: str, titulo: str, rotulos: str, valores: str, cores: list[str]) -> None:
    """Rosca do Excel com as cores fixas das fatias e o percentual em cada uma."""
    from openpyxl.chart import DoughnutChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.chart.series import DataPoint
    from openpyxl.utils.cell import range_boundaries

    col_r, lin_r1, _, lin_r2 = range_boundaries(rotulos)
    col_v, lin_v1, _, lin_v2 = range_boundaries(valores)
    grafico = DoughnutChart(holeSize=52)
    grafico.title = titulo
    grafico.title.overlay = False
    grafico.add_data(Reference(ws, min_col=col_v, min_row=lin_v1, max_row=lin_v2), titles_from_data=False)
    grafico.set_categories(Reference(ws, min_col=col_r, min_row=lin_r1, max_row=lin_r2))
    serie = grafico.series[0]
    for i, cor in enumerate(cores):
        ponto = DataPoint(idx=i)
        ponto.graphicalProperties.solidFill = cor.lstrip("#")
        ponto.graphicalProperties.line.solidFill = "FFFFFF"
        serie.dPt.append(ponto)
    grafico.dataLabels = DataLabelList()
    grafico.dataLabels.showPercent = True
    for campo in ("showVal", "showCatName", "showSerName", "showLegendKey", "showLeaderLines"):
        setattr(grafico.dataLabels, campo, False)
    grafico.legend.position = "r"
    grafico.legend.overlay = False
    grafico.roundedCorners = False
    grafico.visible_cells_only = False  # os dados ficam nas colunas ocultas X:Y
    grafico.width, grafico.height = 13.0, 7.2
    ws.add_chart(grafico, ancora)


def _dados_da_rosca(ws, linha: int, titulo: str, pares: list[tuple[str, str]], total: str | None) -> tuple[str, str, list[str]] | None:
    """Bloco de apoio da rosca (colunas X:Y): as 5 maiores puxadas da tabela por fórmula e "Outras" = total − elas."""
    if not pares:
        return None
    _c(ws, linha, 24, titulo, negrito=True, tamanho=8, cor=CINZA)
    usados = pares if len(pares) <= FATIAS + 1 else pares[:FATIAS]
    inicio = linha + 1
    for i, (rotulo, valor) in enumerate(usados):
        _c(ws, inicio + i, 24, rotulo, tamanho=8, cor=CINZA)
        _c(ws, inicio + i, 25, valor, tamanho=8, cor=CINZA, formato=INTEIRO)
    fim = inicio + len(usados) - 1
    cores = [CORES_PIZZA[i] if i < len(CORES_PIZZA) else COR_OUTRAS for i in range(len(usados))]
    if len(pares) > len(usados) and total:
        fim += 1
        _c(ws, fim, 24, f"Outras ({len(pares) - len(usados)})", tamanho=8, cor=CINZA)
        _c(ws, fim, 25, f"={total}-SUM(Y{inicio}:Y{fim - 1})", tamanho=8, cor=CINZA, formato=INTEIRO)
        cores.append(COR_OUTRAS)
    return f"X{inicio}:X{fim}", f"Y{inicio}:Y{fim}", cores


# ---------------------------------------------------------------- painel (Coletivo e cada colaborador)

LINHA_PERIODO = 5
LINHA_CARTOES = 10
LINHA_ESTIMATIVAS = 14
LINHA_GRAFICOS = 25
LINHA_USO = 41

COLUNAS_USO = [
    ("Foto", None, "center"),
    ("Ferramenta", None, None),
    ("Código", None, "center"),
    ("Retiradas", INTEIRO, "right"),
    ("% do uso", PCT, "right"),
    ("% acumulado", PCT, "right"),
    ("Classe de uso", None, "center"),
    ("Retiradas por mês", DECIMAL, "right"),
    ("Previsão 12 meses", DECIMAL, "right"),
    ("Devolvidas", INTEIRO, "right"),
    ("Em posse", INTEIRO, "right"),
    ("Perdidas", INTEIRO, "right"),
    ("Quebradas", INTEIRO, "right"),
    ("% perda", PCT, "right"),
    ("Atrasos na diária", INTEIRO, "right"),
    ("Maior prazo (dias)", INTEIRO, "right"),
    ("Preço unitário", MOEDA, "right"),
    ("Fonte do preço", None, "center"),
    ("Valor perdido", MOEDA, "right"),
    ("Perdas previstas 12 meses", MOEDA, "right"),
]
NOTAS_USO = {
    4: "Parte das retiradas do período que foi desta ferramenta.",
    5: "Soma dos % do uso desta linha para cima (a lista vem da que mais sai para a que menos sai).",
    6: "Curva ABC: A = alto uso (as que somam os primeiros 80% das retiradas); B = uso médio (até 95%); C = baixo uso. "
       "Os limites estão nas premissas, no topo da aba.",
    7: "Retiradas ÷ meses do período.",
    8: "Estimativa: retiradas por mês × 12.",
    13: "Perdidas e quebradas ÷ retiradas da ferramenta.",
    14: f"Vezes que ficou mais de {ATRASO_DIAS} dias na custódia diária (aberta ou já devolvida).",
    16: "NF/compra: preço da nota. Reposição: preço de mercado (estimado), sem NF de compra.",
    19: "Estimativa: valor perdido ÷ meses do período × 12.",
}


def _fonte(u: UsoFerramenta | Custodia) -> str:
    if u.valor_unitario is None:
        return "Sem preço"
    return "Reposição*" if u.estimado else "NF/compra"


def _ferramenta(descricao: str, marca: str) -> str:
    return descricao + (f" · {marca}" if marca and marca != "N/D" else "")


def _painel(
    livro: _Livro, ws, *, titulo: str, subtitulo: str, inicio, fim, t: dict[str, Any], uso: dict[str, Any],
    quem_mais_perde: list[tuple[str, str, int, int, float, str | None]] | None = None,
    extra: Callable[[int], int] | None = None, voltar: str | None = None, linha_pessoa: str | None = None,
) -> None:
    """Uma aba de painel: título, período e premissas, cartões, estimativas, roscas e as tabelas de uso, perdas e
    atrasos (e "quem mais perde" no coletivo). `extra` escreve mais seções depois (em posse e perdas da pessoa)."""
    _titulo(ws, titulo, subtitulo, 20)
    if linha_pessoa:
        ws.merge_cells("A3:P3")
        _c(ws, 3, 1, linha_pessoa, tamanho=10, cor=TEXTO)
    if voltar:
        celula = _c(ws, 3, 17, "← Colaboradores", cor="2563EB", sublinhado=True)
        _link_para_aba(celula, voltar)

    # Período e premissas (as premissas são as únicas células para mudar à mão).
    p = LINHA_PERIODO
    _c(ws, p, 2, "Período", negrito=True)
    _c(ws, p, 3, datetime.combine(inicio, datetime.min.time()), formato=DATA, alinhar="center", borda=True)
    _c(ws, p, 4, datetime.combine(fim, datetime.min.time()), formato=DATA, alinhar="center", borda=True)
    _c(ws, p, 5, "Nº de meses", cor=CINZA, alinhar="right")  # "Meses no período" não cabia em E
    meses = _c(ws, p, 6, f"=MAX(1,(D{p}-C{p}+1)/$C${p + 3})", formato="0.00", negrito=True, alinhar="center", borda=True)
    _nota(meses, "(Fim − início + 1 dia) ÷ dias de um mês. Período menor que 1 mês conta como 1, para a estimativa "
                 "não multiplicar poucos dias.")
    for deslocamento, (rotulo, valor, formato, nota) in enumerate((
        ("Alto uso (classe A) até", LIMITE_ALTO_USO, PCT, "Premissa: a ferramenta é de alto uso enquanto as que vêm antes dela "
         "somam menos que este % das retiradas. Pode mudar."),
        ("Uso médio (classe B) até", LIMITE_USO_MEDIO, PCT, "Premissa: até este % acumulado é uso médio; o resto é baixo uso. Pode mudar."),
        ("Dias em um mês", DIAS_POR_MES, "0.0000", "Premissa: 365,25 dias ÷ 12 meses. Usada para as médias e estimativas."),
    ), start=1):
        _c(ws, p + deslocamento, 2, rotulo, cor=CINZA)
        celula = _c(ws, p + deslocamento, 3, valor, formato=formato, cor=ENTRADA_COR, fundo=ENTRADA_FUNDO, alinhar="center", borda=True)
        _nota(celula, nota)
    MESES, LIM_A, LIM_B = f"$F${p}", f"$C${p + 1}", f"$C${p + 2}"

    ferramentas: list[UsoFerramenta] = uso["ferramentas"]
    n = len(ferramentas)
    primeira_uso = LINHA_USO + 2
    ultima_uso = primeira_uso + n - 1
    total_uso = ultima_uso + 1 if n else 0

    # Cartões (D:J). O número de retiradas é o total da tabela de uso.
    c = LINHA_CARTOES
    _c(ws, c, 2, "Indicadores do período", negrito=True, tamanho=11)
    Alignment, Border, Font, PatternFill, Side = _estilos()
    for i, (rotulo, chave, cor) in enumerate(CARTOES):
        coluna = 4 + i
        topo = _c(ws, c, coluna, rotulo.upper(), tamanho=7, cor=CINZA, fundo="F9FAFB", quebra=True)
        topo.border = Border(top=Side(style="thick", color=cor), left=Side(style="thin", color=LINHA), right=Side(style="thin", color=LINHA))
        if chave == "retiradas":
            numero = f"=D{total_uso}" if n else 0
        elif chave == "atrasadas":
            numero = t["atrasadas"]
        else:
            numero = t[chave]["qtd"]
        meio = _c(ws, c + 1, coluna, numero, negrito=True, tamanho=16, fundo="F9FAFB", formato="0")
        meio.border = Border(left=Side(style="thin", color=LINHA), right=Side(style="thin", color=LINHA))
        if chave == "atrasadas":
            base = _c(ws, c + 2, coluna, "na diária, em posse", tamanho=8, cor=CINZA, fundo="F9FAFB")
        else:
            base = _c(ws, c + 2, coluna, t[chave]["valor"], tamanho=9, fundo="F9FAFB", formato=MOEDA)
        base.border = Border(bottom=Side(style="thin", color=LINHA), left=Side(style="thin", color=LINHA), right=Side(style="thin", color=LINHA))
    ws.row_dimensions[c].height = 28
    ws.row_dimensions[c + 1].height = 24
    RET, RET_VALOR = f"D{c + 1}", f"D{c + 2}"
    DIA_VALOR, PERM_VALOR = f"E{c + 2}", f"G{c + 2}"
    PERD, QUEB, PERD_VALOR, QUEB_VALOR = f"I{c + 1}", f"J{c + 1}", f"I{c + 2}", f"J{c + 2}"

    # Estimativas: tudo fórmula, a partir dos cartões, da tabela e das premissas.
    e = LINHA_ESTIMATIVAS
    _secao(ws, e, "Estimativas e alto uso")
    classe = f"G{primeira_uso}:G{max(ultima_uso, primeira_uso)}"
    retiradas_tab = f"D{primeira_uso}:D{max(ultima_uso, primeira_uso)}"
    estimativas = [
        ("Retiradas por mês", f"={RET}/{MESES}", DECIMAL, "Retiradas do período ÷ meses do período."),
        ("Previsão de retiradas em 12 meses", f"=C{e + 1}*12", INTEIRO, "Estimativa: média mensal × 12."),
        ("Perdas e quebras por mês", f"=({PERD}+{QUEB})/{MESES}", DECIMAL, "Perdidas + quebradas ÷ meses do período."),
        ("Custo das perdas por mês", f"=({PERD_VALOR}+{QUEB_VALOR})/{MESES}", MOEDA, "Valor perdido e quebrado ÷ meses do período."),
        ("Custo das perdas previsto em 12 meses", f"=C{e + 4}*12", MOEDA, "Estimativa: custo mensal × 12, se o ritmo continuar."),
        ("Valor em posse agora", f"={DIA_VALOR}+{PERM_VALOR}", MOEDA, "Diária + permanente em posse (preço de reposição* entra como estimativa)."),
        ("Ferramentas de alto uso (classe A)", f'=COUNTIF({classe},"A*")' if n else 0, INTEIRO,
         "Quantas ferramentas fazem os primeiros % das retiradas (limite nas premissas)."),
        ("Parte das retiradas nas de alto uso", f'=IF({RET}=0,0,SUMIF({classe},"A*",{retiradas_tab})/{RET})' if n else 0, PCT,
         "Retiradas das ferramentas de classe A ÷ todas as retiradas."),
        ("Retiradas que viraram perda", f"=IF({RET}=0,0,({PERD}+{QUEB})/{RET})", PCT, "Perdidas + quebradas ÷ retiradas."),
    ]
    for i, (rotulo, formula, formato, explicacao) in enumerate(estimativas, start=1):
        _c(ws, e + i, 2, rotulo, borda=True)
        _c(ws, e + i, 3, formula, formato=formato, negrito=True, alinhar="right", borda=True)
        ws.merge_cells(start_row=e + i, start_column=4, end_row=e + i, end_column=10)
        _c(ws, e + i, 4, explicacao, tamanho=8, cor=CINZA, italico=True)

    # Tabelas (escritas antes das roscas, que puxam os números delas).
    linhas_uso, fotos_uso = [], []
    for u in ferramentas:
        fotos_uso.append((u.codigo, u.foto_path))
        linhas_uso.append([
            None, _ferramenta(u.descricao, u.marca), u.codigo, u.retiradas,
            f"=IF($D${total_uso}=0,0,D{{r}}/$D${total_uso})",
            f"=SUM(E${primeira_uso}:E{{r}})",
            f'=IF(D{{r}}=0,"Sem retirada",IF(F{{r}}-E{{r}}<{LIM_A},"A · Alto uso",IF(F{{r}}-E{{r}}<{LIM_B},"B · Uso médio","C · Baixo uso")))',
            f"=D{{r}}/{MESES}", "=H{r}*12",
            u.devolvidas, u.em_posse, u.perdidas, u.quebradas,
            "=IF(D{r}=0,0,(L{r}+M{r})/D{r})",
            u.atrasos, u.maior_atraso or None,
            u.valor_unitario, _fonte(u), u.valor_perdido or 0,
            f"=S{{r}}/{MESES}*12",
        ])
    tabela_uso = _tabela(
        livro, ws, LINHA_USO, f"Uso por ferramenta · {n} (da que mais sai para a que menos sai)", COLUNAS_USO,
        linhas_uso, CAB_USO, fotos=fotos_uso, notas=NOTAS_USO, vazio="Nenhuma ferramenta no período.",
        total={3: "=SUM(D{a}:D{b})", 4: "=SUM(E{a}:E{b})", 7: "=SUM(H{a}:H{b})", 8: "=SUM(I{a}:I{b})",
               9: "=SUM(J{a}:J{b})", 10: "=SUM(K{a}:K{b})", 11: "=SUM(L{a}:L{b})", 12: "=SUM(M{a}:M{b})",
               13: "=IF(D{r}=0,0,(L{r}+M{r})/D{r})", 14: "=SUM(O{a}:O{b})", 15: "=MAX(P{a}:P{b})",
               18: "=SUM(S{a}:S{b})", 19: "=SUM(T{a}:T{b})"},
    )
    if n:
        # Faixa de cor no % do uso e cor por classe (A verde, B âmbar, C cinza).
        from openpyxl.formatting.rule import DataBarRule, FormulaRule

        ws.conditional_formatting.add(f"E{primeira_uso}:E{ultima_uso}", DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color="257DE0"))
        for letra, fundo, cor in (("A", "DCFCE7", "166534"), ("B", "FEF3C7", "92400E"), ("C", "F3F4F6", "4B5563")):
            ws.conditional_formatting.add(
                f"G{primeira_uso}:G{ultima_uso}",
                FormulaRule(formula=[f'LEFT(G{primeira_uso},1)="{letra}"'], fill=PatternFill("solid", fgColor=fundo, bgColor=fundo),
                            font=Font(name=FONTE, bold=True, color=cor)),
            )
    linha = tabela_uso["proxima"]

    perdidas: list[UsoFerramenta] = uso["perdidas"]
    tabela_perdas = _tabela(
        livro, ws, linha, f"Mais perdidas e quebradas · {sum(u.perdas for u in perdidas)}",
        [("Foto", None, "center"), ("Ferramenta", None, None), ("Código", None, "center"), ("Perdidas", INTEIRO, "right"),
         ("Quebradas", INTEIRO, "right"), ("Total", INTEIRO, "right"), ("% das perdas", PCT, "right"),
         ("Retiradas", INTEIRO, "right"), ("% perda", PCT, "right"), ("Preço unitário", MOEDA, "right"),
         ("Valor perdido", MOEDA, "right"), ("Perdas previstas 12 meses", MOEDA, "right")],
        [[None, _ferramenta(u.descricao, u.marca), u.codigo, u.perdidas, u.quebradas, "=D{r}+E{r}",
          "=IF($F$TOT=0,0,F{r}/$F$TOT)", u.retiradas, "=IF(H{r}=0,0,F{r}/H{r})", u.valor_unitario, u.valor_perdido,
          f"=K{{r}}/{MESES}*12"] for u in perdidas],
        CAB_PERDAS, fotos=[(u.codigo, u.foto_path) for u in perdidas], vazio="Nenhuma perda ou quebra no período.",
        total={3: "=SUM(D{a}:D{b})", 4: "=SUM(E{a}:E{b})", 5: "=SUM(F{a}:F{b})", 6: "=SUM(G{a}:G{b})",
               7: "=SUM(H{a}:H{b})", 8: "=IF(H{r}=0,0,F{r}/H{r})", 10: "=SUM(K{a}:K{b})", 11: "=SUM(L{a}:L{b})"},
    )
    if tabela_perdas["total"]:
        for r in range(tabela_perdas["primeira"], tabela_perdas["ultima"] + 1):
            ws.cell(row=r, column=7).value = ws.cell(row=r, column=7).value.replace("TOT", str(tabela_perdas["total"]))
    linha = tabela_perdas["proxima"]

    atrasadas: list[UsoFerramenta] = uso["atrasadas"]
    tabela_atrasos = _tabela(
        livro, ws, linha, f"Mais atrasadas na custódia diária (mais de {ATRASO_DIAS} dias) · {len(atrasadas)}",
        [("Foto", None, "center"), ("Ferramenta", None, None), ("Código", None, "center"), ("Vezes em atraso", INTEIRO, "right"),
         ("Atrasadas agora", INTEIRO, "right"), ("Maior prazo (dias)", INTEIRO, "right"), ("Média na diária (dias)", DECIMAL, "right"),
         ("Diárias no período", INTEIRO, "right"), ("% das diárias em atraso", PCT, "right")],
        [[None, _ferramenta(u.descricao, u.marca), u.codigo, u.atrasos, u.atrasadas_agora, u.maior_atraso,
          u.media_dias_diaria, u.diarias, "=IF(H{r}=0,0,D{r}/H{r})"] for u in atrasadas],
        CAB_ATRASO, fotos=[(u.codigo, u.foto_path) for u in atrasadas], vazio="Nenhuma diária passou do prazo no período.",
        total={3: "=SUM(D{a}:D{b})", 4: "=SUM(E{a}:E{b})", 5: "=MAX(F{a}:F{b})", 7: "=SUM(H{a}:H{b})",
               8: "=IF(H{r}=0,0,D{r}/H{r})"},
    )
    linha = tabela_atrasos["proxima"]

    tabela_quem = None
    if quem_mais_perde is not None:
        tabela_quem = _tabela(
            livro, ws, linha, "Quem mais perde e quebra",
            [("Colaborador", None, None), ("Matrícula", None, "center"), ("Perdidas", INTEIRO, "right"),
             ("Quebradas", INTEIRO, "right"), ("Total", INTEIRO, "right"), ("% das perdas", PCT, "right"),
             ("Valor perdido", MOEDA, "right")],
            [[nome, matricula, perdidas_, quebradas_, "=D{r}+E{r}", "=IF($F$TOT=0,0,F{r}/$F$TOT)", valor]
             for nome, matricula, perdidas_, quebradas_, valor, _aba in quem_mais_perde],
            CAB_PERDAS, primeira_coluna=2, vazio="Ninguém perdeu ou quebrou no período.",
            total={2: "=SUM(D{a}:D{b})", 3: "=SUM(E{a}:E{b})", 4: "=SUM(F{a}:F{b})", 5: "=SUM(G{a}:G{b})", 6: "=SUM(H{a}:H{b})"},
        )
        if tabela_quem["total"]:
            for i, r in enumerate(range(tabela_quem["primeira"], tabela_quem["ultima"] + 1)):
                celula = ws.cell(row=r, column=7)
                celula.value = celula.value.replace("TOT", str(tabela_quem["total"]))
                aba = quem_mais_perde[i][5]
                if aba:
                    nome = ws.cell(row=r, column=2)
                    nome.font = Font(name=FONTE, size=10, color="2563EB", underline="single")
                    _link_para_aba(nome, aba)
        linha = tabela_quem["proxima"]

    if extra is not None:
        linha = extra(linha)

    # Roscas (com o bloco de apoio em X:Y puxando as tabelas por fórmula).
    g = LINHA_GRAFICOS
    _secao(ws, g, "Gráficos")
    _c(ws, g, 24, "Dados dos gráficos (puxados das tabelas)", negrito=True, tamanho=8, cor=CINZA)
    usadas = [u for u in ferramentas if u.retiradas]
    apoio = g + 1
    roscas = []
    bloco = _dados_da_rosca(
        ws, apoio, "Mais usadas",
        [(f"=B{primeira_uso + i}", f"=D{primeira_uso + i}") for i in range(len(usadas))],
        f"D{total_uso}" if n else None,
    )
    roscas.append(("Ferramentas mais usadas (retiradas)", bloco, "Nenhuma retirada no período."))
    apoio += 9
    bloco = _dados_da_rosca(
        ws, apoio, "Mais perdidas",
        [(f"=B{tabela_perdas['primeira'] + i}", f"=F{tabela_perdas['primeira'] + i}") for i in range(len(perdidas))],
        f"F{tabela_perdas['total']}" if tabela_perdas["total"] else None,
    )
    roscas.append(("Mais perdidas e quebradas", bloco, "Nenhuma perda ou quebra no período."))
    if tabela_quem is not None:
        apoio += 9
        bloco = _dados_da_rosca(
            ws, apoio, "Quem mais perde",
            [(f"=B{tabela_quem['primeira'] + i}", f"=F{tabela_quem['primeira'] + i}") for i in range(len(quem_mais_perde or []))],
            f"F{tabela_quem['total']}" if tabela_quem["total"] else None,
        )
        roscas.append(("Quem mais perde e quebra", bloco, "Ninguém perdeu ou quebrou no período."))
    for (titulo_rosca, bloco, vazio), ancora in zip(roscas, ("B", "F", "M")):
        if bloco is None:
            _c(ws, g + 2, {"B": 2, "F": 6, "M": 13}[ancora], f"{titulo_rosca}: {vazio}", italico=True, cor=CINZA)
            continue
        rotulos, valores, cores = bloco
        _rosca(ws, f"{ancora}{g + 1}", titulo_rosca, rotulos, valores, cores)

    _larguras(ws, {"A": LARGURA_FOTO_COL, "B": 38, "C": 13, **{letra: 12.5 for letra in "DEFGHIJKLMNOPQRST"},
                   "G": 15, "R": 13, "X": 26, "Y": 9})
    ws.freeze_panes = "A4"
    # O bloco de apoio dos gráficos (X:Y) fica oculto: não sai na impressão (a página não encolhe) e as roscas
    # continuam lendo dele (visible_cells_only=False). A área de impressão do openpyxl o Excel 2010 ignora.
    for letra in "XY":
        ws.column_dimensions[letra].hidden = True


# ---------------------------------------------------------------- listas com foto (em posse e perdas)


def _lista_em_posse(livro: _Livro, ws, linha: int, custodias: list[Custodia], *, com_colaborador: bool, titulo: str | None) -> dict[str, int]:
    colunas = [("Foto", None, "center"), ("Ferramenta", None, None), ("Código", None, "center")]
    if com_colaborador:
        colunas.append(("Colaborador", None, None))
    colunas += [("Tipo", None, "center"), ("Local", None, None), ("Retirada", DATA_HORA, "center"), ("Dias", INTEIRO, "right"),
                ("Situação", None, "center"), ("Preço unitário", MOEDA, "right"), ("Fonte do preço", None, "center"),
                ("Qtd", "General", "right"), ("Valor", MOEDA, "right")]
    deslocamento = 1 if com_colaborador else 0
    preco, qtd = "IJ"[deslocamento], "KL"[deslocamento]
    linhas = []
    for c in custodias:
        valores = [None, _ferramenta(c.descricao, c.marca), c.codigo]
        if com_colaborador:
            valores.append(("X " if c.ex_funcionario else "") + c.colaborador)
        valores += [c.tipo_label, c.local or "—", c.retirada_em, c.dias, "ATRASADA" if c.atrasada else "EM POSSE",
                    c.valor_unitario, _fonte(c), abs(float(c.quantidade or 0)), f'=IF({preco}{{r}}="","",{preco}{{r}}*{qtd}{{r}})']
        linhas.append(valores)
    ultima = len(colunas) - 1
    letra_valor = "LM"[deslocamento]
    return _tabela(
        livro, ws, linha, titulo, colunas, linhas, CAB_POSSE, fotos=[(c.codigo, c.foto_path) for c in custodias],
        vazio="Nenhuma ferramenta em posse.", total={ultima: f"=SUM({letra_valor}{{a}}:{letra_valor}{{b}})"},
    )


def _lista_perdas(livro: _Livro, ws, linha: int, custodias: list[Custodia], *, com_colaborador: bool, titulo: str | None) -> dict[str, int]:
    colunas = [("Foto", None, "center"), ("Ferramenta", None, None), ("Código", None, "center")]
    if com_colaborador:
        colunas.append(("Colaborador", None, None))
    colunas += [("Tipo", None, "center"), ("Motivo", None, None), ("Local", None, None), ("Retirada", DATA_HORA, "center"),
                ("Data da perda", DATA_HORA, "center"), ("Dias com ele", INTEIRO, "right"), ("Preço unitário", MOEDA, "right"),
                ("Qtd", "General", "right"), ("Valor", MOEDA, "right")]
    deslocamento = 1 if com_colaborador else 0
    preco, qtd = "JK"[deslocamento], "KL"[deslocamento]
    linhas = []
    for c in custodias:
        valores = [None, _ferramenta(c.descricao, c.marca), c.codigo]
        if com_colaborador:
            valores.append(("X " if c.ex_funcionario else "") + c.colaborador)
        valores += [c.situacao_label, c.motivo or "—", c.local or "—", c.retirada_em, _quando_fechou(c), c.dias,
                    c.valor_unitario, abs(float(c.quantidade or 0)), f'=IF({preco}{{r}}="","",{preco}{{r}}*{qtd}{{r}})']
        linhas.append(valores)
    ultima = len(colunas) - 1
    letra_valor = "LM"[deslocamento]
    return _tabela(
        livro, ws, linha, titulo, colunas, linhas, CAB_PERDAS, fotos=[(c.codigo, c.foto_path) for c in custodias],
        vazio="Nenhuma perda ou quebra no período.", total={ultima: f"=SUM({letra_valor}{{a}}:{letra_valor}{{b}})"},
    )


# ---------------------------------------------------------------- outras abas


def _aba_meses(livro: _Livro, nome: str, meses: list[dict[str, Any]], subtitulo: str) -> None:
    from openpyxl.chart import BarChart, Reference

    ws = livro.aba(nome)
    _titulo(ws, "Valores por mês", subtitulo, 9)
    colunas = [("Mês", None, "center"), ("Retiradas", INTEIRO, "right"), ("Retiradas (R$)", MOEDA, "right"),
               ("Devolvidas", INTEIRO, "right"), ("Devolvidas (R$)", MOEDA, "right"), ("Perdas e quebras", INTEIRO, "right"),
               ("Perdas (R$)", MOEDA, "right"), ("Em posse no fim do mês", INTEIRO, "right"), ("Em posse (R$)", MOEDA, "right")]
    linhas = [[m["rotulo"] + (" (até hoje)" if m["aberto"] else ""), m["retiradas_qtd"], m["retiradas_valor"],
               m["devolvidas_qtd"], m["devolvidas_valor"], m["perdas_qtd"], m["perdas_valor"], m["posse_qtd"], m["posse_valor"]]
              for m in meses]
    tabela = _tabela(livro, ws, 4, None, colunas, linhas, CAB_MESES, vazio="Nenhum mês no período.",
                     total={i: f"=SUM({letra}{{a}}:{letra}{{b}})" for i, letra in enumerate("BCDEFG", start=1)})
    _nota(ws.cell(row=4, column=8), "Soma o que saiu até o último dia do mês e ainda não tinha voltado (o mês corrente vai até hoje). "
                                     "Não tem total: é uma foto de cada fim de mês.")
    _larguras(ws, {"A": 18, **{letra: 15 for letra in "BCDEFGHI"}})
    ws.freeze_panes = "A5"
    if linhas:
        grafico = BarChart()
        grafico.type = "col"
        grafico.title = "Retirado × perdido por mês (R$)"
        grafico.title.overlay = False
        for coluna in (3, 7):
            grafico.add_data(Reference(ws, min_col=coluna, min_row=4, max_row=tabela["ultima"]), titles_from_data=True)
        grafico.set_categories(Reference(ws, min_col=1, min_row=tabela["primeira"], max_row=tabela["ultima"]))
        grafico.series[0].graphicalProperties.solidFill = "257DE0"
        grafico.series[1].graphicalProperties.solidFill = "F47230"
        grafico.legend.position = "b"
        grafico.legend.overlay = False
        grafico.x_axis.delete = False
        grafico.y_axis.delete = False
        grafico.y_axis.numFmt = '"R$" #,##0'
        grafico.roundedCorners = False
        grafico.width, grafico.height = 22, 8
        ws.add_chart(grafico, f"A{tabela['proxima'] + 1}")


def _aba_historico(livro: _Livro, nome: str, custodias: list[Custodia], subtitulo: str) -> None:
    ws = livro.aba(nome)
    _titulo(ws, "Histórico de retiradas de ferramenta", subtitulo, 16)
    colunas = [("Colaborador", None, None), ("Matrícula", None, "center"), ("Código", None, "center"), ("Ferramenta", None, None),
               ("Tipo", None, "center"), ("Local", None, None), ("Retirada", DATA_HORA, "center"), ("Situação", None, "center"),
               ("Desfecho em", DATA_HORA, "center"), ("Dias", INTEIRO, "right"), (f"Passou de {ATRASO_DIAS} dias", None, "center"),
               ("Qtd", "General", "right"), ("Preço unitário", MOEDA, "right"), ("Fonte do preço", None, "center"),
               ("Valor", MOEDA, "right"), ("Motivo / observação", None, None)]
    ordem = sorted(custodias, key=lambda c: c.retirada_em or datetime.min, reverse=True)
    linhas = [[("X " if c.ex_funcionario else "") + c.colaborador, c.matricula, c.codigo, _ferramenta(c.descricao, c.marca),
               c.tipo_label, c.local or "—", c.retirada_em, c.situacao_label, _quando_fechou(c), c.dias,
               "Sim" if c.passou_do_prazo else "Não", abs(float(c.quantidade or 0)), c.valor_unitario, _fonte(c),
               '=IF(M{r}="","",M{r}*L{r})', c.motivo or c.desfecho_obs or ""] for c in ordem]
    _tabela(livro, ws, 4, None, colunas, linhas, CAB_USO, vazio="Nenhuma retirada no período.", filtro=True,
            total={14: "=SUBTOTAL(9,O{a}:O{b})"})
    _larguras(ws, {"A": 28, "B": 16, "C": 12, "D": 36, "E": 15, "F": 24, "G": 16, "H": 13, "I": 16, "J": 7, "K": 12,
                   "L": 6, "M": 13, "N": 13, "O": 13, "P": 40})
    ws.freeze_panes = "B5"


def _aba_colaboradores(livro: _Livro, nome: str, linhas_col: list[dict[str, Any]], subtitulo: str, aba_coletivo: str) -> None:
    from openpyxl.formatting.rule import DataBarRule

    ws = livro.aba(nome)
    _titulo(ws, "Colaboradores · clique no nome para abrir a aba de cada um", subtitulo, 18)
    meses = f"'{aba_coletivo}'!$F${LINHA_PERIODO}"
    colunas = [("Colaborador", None, None), ("Matrícula", None, "center"), ("Situação", None, "center"),
               ("Retiradas", INTEIRO, "right"), ("% das retiradas", PCT, "right"), ("Retiradas por mês", DECIMAL, "right"),
               ("Devolvidas", INTEIRO, "right"), ("Diárias em posse", INTEIRO, "right"), ("Atrasadas", INTEIRO, "right"),
               ("Permanentes", INTEIRO, "right"), ("Perdidas", INTEIRO, "right"), ("Quebradas", INTEIRO, "right"),
               ("% perda", PCT, "right"), ("Valor em posse", MOEDA, "right"), ("Valor perdido", MOEDA, "right"),
               ("Perdas previstas 12 meses", MOEDA, "right"), ("Ferramenta que mais usa", None, None), ("Retiradas dela", INTEIRO, "right")]
    linhas = []
    for l in linhas_col:
        linhas.append([
            l["nome"], l["matricula"], "Ex-funcionário" if l["ex"] else "Ativo", l["retiradas"], "=IF($D$TOT=0,0,D{r}/$D$TOT)",
            f"=D{{r}}/{meses}", l["devolvidas"], l["diarias"], l["atrasadas"], l["permanentes"], l["perdidas"], l["quebradas"],
            "=IF(D{r}=0,0,(K{r}+L{r})/D{r})", l["valor_em_posse"], l["valor_perdido"], f"=O{{r}}/{meses}*12",
            l["mais_usada"] or "—", l["mais_usada_qtd"] or None,
        ])
    tabela = _tabela(
        livro, ws, 4, None, colunas, linhas, CAB_USO, vazio="Nenhum colaborador no período.", filtro=True,
        notas={4: "Retiradas da pessoa ÷ retiradas de todos no período.", 15: "Estimativa: valor perdido ÷ meses do período × 12."},
        total={3: "=SUM(D{a}:D{b})", 4: "=SUM(E{a}:E{b})", 5: "=SUM(F{a}:F{b})", 6: "=SUM(G{a}:G{b})", 7: "=SUM(H{a}:H{b})",
               8: "=SUM(I{a}:I{b})", 9: "=SUM(J{a}:J{b})", 10: "=SUM(K{a}:K{b})", 11: "=SUM(L{a}:L{b})",
               12: "=IF(D{r}=0,0,(K{r}+L{r})/D{r})", 13: "=SUM(N{a}:N{b})", 14: "=SUM(O{a}:O{b})", 15: "=SUM(P{a}:P{b})"},
    )
    Alignment, Border, Font, PatternFill, Side = _estilos()
    for i, r in enumerate(range(tabela["primeira"], tabela["ultima"] + 1)):
        celula = ws.cell(row=r, column=5)
        celula.value = celula.value.replace("TOT", str(tabela["total"]))
        nome_celula = ws.cell(row=r, column=1)
        nome_celula.font = Font(name=FONTE, size=10, color="DC2626" if linhas_col[i]["ex"] else "2563EB", underline="single",
                                bold=bool(linhas_col[i]["ex"]))
        _link_para_aba(nome_celula, linhas_col[i]["aba"])
    if linhas:
        ws.conditional_formatting.add(f"E{tabela['primeira']}:E{tabela['ultima']}",
                                      DataBarRule(start_type="num", start_value=0, end_type="max", color="257DE0"))
    _larguras(ws, {"A": 30, "B": 16, "C": 13, **{letra: 12 for letra in "DEFGHIJKLMNOP"}, "N": 14, "O": 14, "P": 15, "Q": 34, "R": 10})
    ws.freeze_panes = "B5"


# ---------------------------------------------------------------- entrada


def _janela(painel: dict[str, Any]) -> tuple[datetime, datetime]:
    inicio_dt = datetime.combine(painel["inicio"], datetime.min.time())
    fim_dt = datetime.combine(painel["fim"] + timedelta(days=1), datetime.min.time())
    return inicio_dt, fim_dt


def _linha_da_pessoa(pessoa: dict[str, Any]) -> str:
    partes = [f"Matrícula {pessoa.get('matricula')}"]
    partes += [str(v) for v in (pessoa.get("cargo"), pessoa.get("setor")) if v and v != "N/D"]
    if pessoa.get("ex"):
        partes.append("EX-FUNCIONÁRIO")
    return " · ".join(partes)


def gerar_xlsx(
    painel: dict[str, Any], *, raiz_static: Path, gerado_por: str | None = None, filtro: str = "",
    colaborador: dict[str, Any] | None = None,
) -> bytes:
    """Excel com abas: coletivo (painel de todos, colaboradores, uma aba por pessoa, em posse, perdas, meses e
    histórico) ou individual (`colaborador`: a aba da pessoa, meses e histórico)."""
    from ..utils.report_branding import get_company_header_lines
    from ..utils.time_service import TimeService

    livro = _Livro(raiz_static)
    inicio_dt, fim_dt = _janela(painel)
    empresa = " · ".join(get_company_header_lines()[:1])
    periodo = f"{painel['inicio']:%d/%m/%Y} a {painel['fim']:%d/%m/%Y}"
    subtitulo = " · ".join(p for p in (
        empresa, f"Período {periodo}", f"Gerado em {TimeService.now_local():%d/%m/%Y %H:%M}" + (f" por {gerado_por}" if gerado_por else ""),
        "* preço de reposição (estimado), sem NF de compra",
    ) if p)
    colaboradores: list[Colaborador] = painel["colaboradores"]
    todas = [c for col in colaboradores for c in col.custodias]

    def _extras_da_pessoa(col: Colaborador) -> Callable[[int], int]:
        def escrever(linha: int) -> int:
            ws = livro.wb[aba_atual[0]]
            em_posse = sorted(col.em_posse, key=lambda c: (c.tipo != "diaria", -c.dias))
            linha = _lista_em_posse(livro, ws, linha, em_posse, com_colaborador=False,
                                    titulo=f"Em posse agora · {len(em_posse)}")["proxima"]
            perdas = sorted((c for c in col.custodias if c.situacao in ("perdida", "quebrada")
                             and (_quando_fechou(c) and inicio_dt <= _quando_fechou(c) < fim_dt)),
                            key=lambda c: _quando_fechou(c) or datetime.min, reverse=True)
            return _lista_perdas(livro, ws, linha, perdas, com_colaborador=False,
                                 titulo=f"Perdas e quebras no período · {len(perdas)}")["proxima"]
        return escrever

    aba_atual: list[str] = [""]

    if colaborador is not None:
        col = colaboradores[0] if colaboradores else Colaborador(str(colaborador.get("matricula") or ""),
                                                                   str(colaborador.get("nome") or ""), bool(colaborador.get("ex")))
        nome_aba = livro.reservar(("X " if colaborador.get("ex") else "") + str(colaborador.get("nome") or col.nome))
        nome_meses, nome_hist = livro.reservar("Meses"), livro.reservar("Histórico")
        aba_atual[0] = nome_aba
        ws = livro.aba(nome_aba)
        _painel(livro, ws, titulo=f"{colaborador.get('nome') or col.nome} · custódia de ferramentas", subtitulo=subtitulo,
                inicio=painel["inicio"], fim=painel["fim"], t=totais(col.custodias, inicio_dt, fim_dt),
                uso=estatisticas(col.custodias, inicio_dt, fim_dt), extra=_extras_da_pessoa(col),
                linha_pessoa=_linha_da_pessoa(colaborador))
        _aba_meses(livro, nome_meses, painel["meses"], subtitulo)
        _aba_historico(livro, nome_hist, col.custodias, subtitulo)
        return livro.salvar()

    nome_coletivo = livro.reservar("Coletivo")
    nome_colaboradores = livro.reservar("Colaboradores")
    nome_posse, nome_perdas = livro.reservar("Em posse"), livro.reservar("Perdas e quebras")
    nome_meses, nome_hist = livro.reservar("Meses"), livro.reservar("Histórico")

    # Uma linha por pessoa, da que mais retira para a que menos retira (o nome da aba já reservado).
    por_pessoa = []
    for col in colaboradores:
        uso_col = estatisticas(col.custodias, inicio_dt, fim_dt)
        t_col = totais(col.custodias, inicio_dt, fim_dt)
        mais = uso_col["mais_usadas"][0] if uso_col["mais_usadas"] else None
        por_pessoa.append({
            "col": col, "uso": uso_col, "t": t_col, "nome": ("X " if col.ex_funcionario else "") + col.nome,
            "matricula": col.matricula, "ex": col.ex_funcionario, "retiradas": uso_col["total_retiradas"],
            "devolvidas": t_col["devolvidas"]["qtd"], "diarias": t_col["diarias"]["qtd"], "atrasadas": t_col["atrasadas"],
            "permanentes": t_col["permanentes"]["qtd"], "perdidas": t_col["perdidas"]["qtd"], "quebradas": t_col["quebradas"]["qtd"],
            "valor_em_posse": round(t_col["diarias"]["valor"] + t_col["permanentes"]["valor"], 2),
            "valor_perdido": round(t_col["perdidas"]["valor"] + t_col["quebradas"]["valor"], 2),
            "mais_usada": mais.descricao if mais else None, "mais_usada_qtd": mais.retiradas if mais else None,
        })
    por_pessoa.sort(key=lambda l: (l["ex"], -l["retiradas"], _norm(l["nome"])))
    from ..models import Usuario

    matriculas = [l["matricula"] for l in por_pessoa]
    usuarios = {u.matricula: u for u in Usuario.query.filter(Usuario.matricula.in_(matriculas)).all()} if matriculas else {}
    for linha in por_pessoa:
        linha["aba"] = livro.reservar(linha["nome"])
        usuario = usuarios.get(linha["matricula"])
        linha["pessoa"] = {"cargo": usuario.cargo if usuario else "", "setor": usuario.setor if usuario else ""}

    quem = sorted(
        ((l["nome"], l["matricula"], l["perdidas"], l["quebradas"], l["valor_perdido"], l["aba"])
         for l in por_pessoa if l["perdidas"] + l["quebradas"]),
        key=lambda q: (-(q[2] + q[3]), -q[4], _norm(q[0])),
    )
    aba_atual[0] = nome_coletivo
    ws = livro.aba(nome_coletivo)
    _painel(livro, ws, titulo="Custódia de ferramentas · coletivo" + (f" · {filtro}" if filtro else ""), subtitulo=subtitulo,
            inicio=painel["inicio"], fim=painel["fim"], t=painel["totais"], uso=painel["uso"], quem_mais_perde=quem)
    _aba_colaboradores(livro, nome_colaboradores, por_pessoa, subtitulo, nome_coletivo)

    em_posse = sorted((c for c in todas if c.em_posse), key=lambda c: (c.tipo != "diaria", -c.dias, _norm(c.colaborador)))
    ws_posse = livro.aba(nome_posse)
    _titulo(ws_posse, f"Em posse agora · {len(em_posse)} (diárias primeiro, as mais antigas no topo)", subtitulo, 14)
    _lista_em_posse(livro, ws_posse, 4, em_posse, com_colaborador=True, titulo=None)
    _larguras(ws_posse, {"A": LARGURA_FOTO_COL, "B": 36, "C": 12, "D": 28, "E": 15, "F": 26, "G": 16, "H": 7, "I": 12,
                         "J": 13, "K": 13, "L": 7, "M": 13})
    ws_posse.freeze_panes = "A5"

    perdas = sorted(painel["perdas"], key=lambda c: _quando_fechou(c) or datetime.min, reverse=True)
    ws_perdas = livro.aba(nome_perdas)
    _titulo(ws_perdas, f"Perdas e quebras no período · {len(perdas)}", subtitulo, 14)
    _lista_perdas(livro, ws_perdas, 4, perdas, com_colaborador=True, titulo=None)
    _larguras(ws_perdas, {"A": LARGURA_FOTO_COL, "B": 36, "C": 12, "D": 28, "E": 15, "F": 34, "G": 22, "H": 16, "I": 16,
                          "J": 9, "K": 13, "L": 6, "M": 13})
    ws_perdas.freeze_panes = "A5"

    _aba_meses(livro, nome_meses, painel["meses"], subtitulo)
    _aba_historico(livro, nome_hist, todas, subtitulo)

    for linha in por_pessoa:
        col = linha["col"]
        aba_atual[0] = linha["aba"]
        ws_col = livro.aba(linha["aba"])
        ws_col.sheet_properties.tabColor = "DC2626" if col.ex_funcionario else None
        _painel(livro, ws_col, titulo=f"{linha['nome']} · custódia de ferramentas", subtitulo=subtitulo,
                inicio=painel["inicio"], fim=painel["fim"], t=linha["t"], uso=linha["uso"], extra=_extras_da_pessoa(col),
                voltar=nome_colaboradores,
                linha_pessoa=_linha_da_pessoa({"matricula": col.matricula, "ex": col.ex_funcionario,
                                               **(linha.get("pessoa") or {})}))
    return livro.salvar()
