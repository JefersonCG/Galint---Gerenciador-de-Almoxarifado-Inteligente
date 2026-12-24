"""Painel Visual do Relatório de Escopo (24/12/2026): a primeira aba do XLSX, para bater o olho e entender.

Pedidos do usuário: "quero que meu relatório de ESCOPO GERAL seja assim!!" (modelo montado no Gemini em cima do XLSX:
faixa com a empresa, cartões de indicadores, navegação com link para cada aba, gráficos de valor por categoria
(documentado x estimado), de saídas por categoria e de entradas x saídas por mês, e um "Voltar ao Painel" em cada aba)
e "tem que ter fotos dos itens" (vitrine com foto dos destaques no painel e coluna Foto nas abas que listam itens).

Os gráficos são desenhados com o Pillow (o matplotlib não faz parte do GALINT) no dobro do tamanho mostrado, para
ficarem nítidos com zoom. As fotos vão em miniatura JPEG, lidas uma vez por item e tamanho. Os números saem das
mesmas contas das outras abas (nada fixo no código).
"""
from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Iterable

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage, ImageDraw, ImageOps

from .cartao_padrao import _fonte
from .custodia_ferramentas import _caminho_da_foto

NOME_PAINEL = "Painel Visual"
TEXTO_VOLTAR = "◄ Voltar ao Painel Visual"  # "⬅" do modelo vira "?" no Excel 2010 (a fonte não tem o desenho)

# Paleta do modelo
NAVY = "1B365D"
NAVY_ESCURO = "0F2442"
TEAL = "0F766E"
OURO = "D97706"
CORAL = "DC2626"
ARDOSIA = "475569"
CINZA = "64748B"
CINZA_CLARO = "94A3B8"
GRADE = "E2E8F0"
BORDA = "CBD5E1"
FUNDO_CLARO = "F1F5F9"
FUNDO_CARTAO = "F8FAFC"
FUNDO_NAVY = "E0E7F1"
FUNDO_TEAL = "CCFBF1"
FUNDO_OURO = "FEF3C7"
FUNDO_CORAL = "FEE2E2"
BRANCO = "FFFFFF"
TEXTO = "0F172A"
TEXTO_GRAFICO = "1E293B"
ROTULO_GRAFICO = "334155"

MOEDA = '"R$" #,##0.00'
INTEIRO = "#,##0"

ESCALA = 2  # gráficos e fotos gravados no dobro do tamanho mostrado

LARGURA_COLUNA_FOTO = 8.5  # caracteres (~64 px)
ALTURA_LINHA_FOTO = 33  # pt (~44 px)
LADO_FOTO_TABELA = 40  # px
LADO_FOTO_VITRINE = 116  # px
ALTURA_FOTO_VITRINE = 96  # pt (~128 px)
MAX_CATEGORIAS_GRAFICO = 14  # acima disso, o resto vira "Outras categorias"

# Aba: (nome no link, o que tem nela)
ABAS = {  # curtas: cabem em duas colunas do painel
    "Fotografia Contabil": ("Fotografia Contábil", "retrato contábil"),
    "Resumo Executivo": ("Resumo Executivo", "por categoria"),
    "Timeline": ("Timeline", "mês a mês"),
    "Reposicao e Mercado": ("Reposição e Mercado", "com foto"),
    "Uso Operacional": ("Uso Operacional", "onde se usa"),
    "Rankings": ("Rankings", "top 10 com foto"),
    "Inconsistencias": ("Inconsistências", "com foto"),
    "Detalhamento": ("Detalhamento", "todos, com foto"),
    "Analise P Venda": ("Análise p/ Venda", "excessos"),
}


def _hex(cor: str) -> str:
    return f"#{cor}"


def _preenchimento(cor: str) -> PatternFill:
    return PatternFill(start_color=cor, end_color=cor, fill_type="solid")


def _milhar(valor: float) -> str:
    return f"{valor:,.0f}".replace(",", ".")


def _reais_inteiro(valor: float) -> str:
    return f"R$ {_milhar(valor)}"


def _percentual(parte: float, total: float) -> str:
    if total <= 0:
        return "0%"
    return f"{parte / total * 100:.1f}%".replace(".", ",")


# ---------------------------------------------------------------- posição em pixels


def largura_px(ws, coluna: int) -> int:
    dimensao = ws.column_dimensions.get(get_column_letter(coluna))
    largura = dimensao.width if dimensao is not None and dimensao.width else 8.43
    return int(largura * 7 + 5)


def altura_px(ws, linha: int) -> float:
    dimensao = ws.row_dimensions.get(linha)
    altura = dimensao.height if dimensao is not None and dimensao.height else 15
    return altura * 4 / 3


def linha_depois_de(ws, linha_inicial: int, altura: float) -> int:
    """Primeira linha abaixo de algo com `altura` px que começa no topo de `linha_inicial`."""
    linha, total = linha_inicial, 0.0
    while total < altura:
        total += altura_px(ws, linha)
        linha += 1
    return linha


def _ancorar(ws, imagem, *, coluna: int, linha: int, dx: float, dy: float, largura: int, altura: int) -> None:
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU

    dx = max(0, int(dx))
    while dx >= largura_px(ws, coluna):  # o deslocamento passa da coluna: ancora na seguinte
        dx -= largura_px(ws, coluna)
        coluna += 1
    marcador = AnchorMarker(col=coluna - 1, colOff=pixels_to_EMU(dx), row=linha - 1, rowOff=pixels_to_EMU(max(0, int(dy))))
    imagem.width, imagem.height = largura, altura
    imagem.anchor = OneCellAnchor(_from=marcador, ext=XDRPositiveSize2D(pixels_to_EMU(largura), pixels_to_EMU(altura)))
    ws.add_image(imagem)


def colocar_png(ws, png: bytes, *, coluna: int, linha: int, largura: int, altura: int) -> None:
    from openpyxl.drawing.image import Image as XLImage

    _ancorar(ws, XLImage(BytesIO(png)), coluna=coluna, linha=linha, dx=0, dy=0, largura=largura, altura=altura)


# ---------------------------------------------------------------- fotos dos itens


def _sobre_branco(imagem: PILImage.Image) -> PILImage.Image:
    if imagem.mode in ("RGBA", "LA", "P"):
        imagem = imagem.convert("RGBA")
        fundo = PILImage.new("RGB", imagem.size, "white")
        fundo.paste(imagem, mask=imagem.getchannel("A"))
        return fundo
    return imagem.convert("RGB")


class FotosDosItens:
    """Miniaturas das fotos dos itens (foto_path relativo à pasta static), uma leitura por item e tamanho."""

    def __init__(self, raiz_static: Path | None, itens: Iterable[dict[str, Any]]) -> None:
        self.raiz = raiz_static
        self.caminhos = {
            str(item.get("codigo") or "").strip(): str(item.get("foto_path") or "").strip()
            for item in itens
            if str(item.get("codigo") or "").strip()
        }
        self._cache: dict[tuple[str, int], tuple[bytes, int, int] | None] = {}
        self.codigos_com_foto: set[str] = set()

    def _miniatura(self, codigo: str, lado: int) -> tuple[bytes, int, int] | None:
        chave = (codigo, lado)
        if chave not in self._cache:
            self._cache[chave] = None
            foto_path = self.caminhos.get(codigo)
            caminho = _caminho_da_foto(foto_path, self.raiz) if self.raiz is not None and foto_path else None
            if caminho is not None:
                try:
                    with PILImage.open(caminho) as original:
                        original.draft("RGB", (lado * ESCALA, lado * ESCALA))  # JPEG grande já sai reduzido
                        imagem = _sobre_branco(ImageOps.exif_transpose(original))
                    imagem.thumbnail((lado * ESCALA, lado * ESCALA))
                    saida = BytesIO()
                    imagem.save(saida, format="JPEG", quality=80)
                    self._cache[chave] = (saida.getvalue(), imagem.width, imagem.height)
                except Exception:  # noqa: BLE001 - foto ilegível: o item fica "sem foto"
                    self._cache[chave] = None
        return self._cache[chave]

    def tem_foto(self, codigo: str) -> bool:
        return self._miniatura(str(codigo or "").strip(), LADO_FOTO_TABELA) is not None

    def colocar(self, ws, *, codigo: str, coluna: int, linha: int, caixa_largura: float, caixa_altura: float, lado: int) -> bool:
        from openpyxl.drawing.image import Image as XLImage

        codigo = str(codigo or "").strip()
        dados = self._miniatura(codigo, lado)
        if dados is None:
            return False
        jpeg, largura, altura = dados
        escala = lado / max(largura, altura)
        largura, altura = max(1, round(largura * escala)), max(1, round(altura * escala))
        _ancorar(
            ws, XLImage(BytesIO(jpeg)),  # um BytesIO por imagem: o openpyxl fecha o arquivo ao salvar
            coluna=coluna, linha=linha, dx=(caixa_largura - largura) / 2, dy=(caixa_altura - altura) / 2,
            largura=largura, altura=altura,
        )
        self.codigos_com_foto.add(codigo)
        return True

    def na_tabela(self, ws, linha: int, codigo: str, coluna: int = 1) -> None:
        """Foto na coluna Foto de uma tabela; a linha ganha a altura da foto. Sem foto: "sem foto" em cinza."""
        ws.column_dimensions[get_column_letter(coluna)].width = LARGURA_COLUNA_FOTO
        if (ws.row_dimensions[linha].height or 0) < ALTURA_LINHA_FOTO:
            ws.row_dimensions[linha].height = ALTURA_LINHA_FOTO
        celula = ws.cell(row=linha, column=coluna)
        colocou = self.colocar(
            ws, codigo=codigo, coluna=coluna, linha=linha, caixa_largura=largura_px(ws, coluna),
            caixa_altura=ALTURA_LINHA_FOTO * 4 / 3, lado=LADO_FOTO_TABELA,
        )
        if not colocou:
            celula.value = "sem foto"
            celula.font = Font(size=7, italic=True, color=CINZA_CLARO)
        celula.alignment = Alignment(horizontal="center", vertical="center")


# ---------------------------------------------------------------- gráficos (Pillow)


class _Tela:
    """Desenho em coordenadas do tamanho mostrado; grava no dobro (ESCALA)."""

    def __init__(self, largura: int, altura: int) -> None:
        self.largura, self.altura = largura, altura
        self.img = PILImage.new("RGB", (largura * ESCALA, altura * ESCALA), "white")
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def fonte(tamanho: float, peso: str = "regular"):
        return _fonte(max(1, round(tamanho * ESCALA)), peso)

    @staticmethod
    def p(valor: float) -> int:
        return round(valor * ESCALA)

    def medir(self, texto: str, tamanho: float, peso: str = "regular") -> float:
        return self.d.textlength(texto, font=self.fonte(tamanho, peso)) / ESCALA

    def texto(self, x: float, y: float, texto: str, tamanho: float, cor: str, peso: str = "regular", ancora: str = "la") -> None:
        self.d.text((self.p(x), self.p(y)), texto, font=self.fonte(tamanho, peso), fill=_hex(cor), anchor=ancora)

    def retangulo(self, x0: float, y0: float, x1: float, y1: float, cor: str, contorno: str | None = None) -> None:
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            return
        a0, b0 = self.p(x0), self.p(y0)
        a1, b1 = max(a0, self.p(x1) - 1), max(b0, self.p(y1) - 1)
        self.d.rectangle((a0, b0, a1, b1), fill=_hex(cor), outline=_hex(contorno) if contorno else None)

    def linha(self, x0: float, y0: float, x1: float, y1: float, cor: str, largura: float = 1) -> None:
        self.d.line((self.p(x0), self.p(y0), self.p(x1), self.p(y1)), fill=_hex(cor), width=max(1, self.p(largura)))

    def tracejado(self, x0: float, y0: float, x1: float, y1: float, cor: str, traco: float = 4, espaco: float = 3) -> None:
        """Linha tracejada horizontal ou vertical."""
        comprimento = math.hypot(x1 - x0, y1 - y0)
        if comprimento <= 0:
            return
        ux, uy = (x1 - x0) / comprimento, (y1 - y0) / comprimento
        andado = 0.0
        while andado < comprimento:
            fim = min(comprimento, andado + traco)
            self.linha(x0 + ux * andado, y0 + uy * andado, x0 + ux * fim, y0 + uy * fim, cor)
            andado = fim + espaco

    def cortar(self, texto: str, tamanho: float, largura_max: float, peso: str = "regular") -> str:
        if self.medir(texto, tamanho, peso) <= largura_max:
            return texto
        while texto and self.medir(texto + "…", tamanho, peso) > largura_max:
            texto = texto[:-1]
        return texto.rstrip() + "…"

    def texto_girado(self, x_direita: float, y_topo: float, texto: str, tamanho: float, cor: str, angulo: float = 30) -> None:
        """Texto girado (sentido anti-horário) com a ponta direita em (x_direita, y_topo), como rótulo de eixo."""
        fonte = self.fonte(tamanho)
        x0, y0, x1, y1 = fonte.getbbox(texto)
        rotulo = PILImage.new("RGBA", (x1 - x0 + 4, y1 - y0 + 4), (0, 0, 0, 0))
        ImageDraw.Draw(rotulo).text((2 - x0, 2 - y0), texto, font=fonte, fill=_hex(cor))
        girado = rotulo.rotate(angulo, resample=PILImage.BICUBIC, expand=True)
        self.img.paste(girado, (self.p(x_direita) - girado.width, self.p(y_topo)), girado)

    def titulo(self, texto: str) -> None:
        self.texto(14, 12, self.cortar(texto, 13, self.largura - 28, "bold"), 13, TEXTO_GRAFICO, "bold")

    def vazio(self, mensagem: str) -> None:
        self.texto(self.largura / 2, self.altura / 2, mensagem, 11, CINZA, ancora="mm")

    def legenda(self, x: float, y: float, series: list[tuple[str, str]], caixa: bool = False) -> float:
        """Legenda numa linha a partir de (x, y); devolve a largura usada."""
        tamanho = 9.5
        largura = sum(12 + 5 + self.medir(nome, tamanho) + 14 for nome, _ in series) - 14
        if caixa:
            self.retangulo(x - 8, y - 6, x + largura + 8, y + 18, "FFFFFF", contorno=GRADE)
        cursor = x
        for nome, cor in series:
            self.retangulo(cursor, y + 1, cursor + 12, y + 12, cor)
            self.texto(cursor + 17, y + 6.5, nome, tamanho, ROTULO_GRAFICO, ancora="lm")
            cursor += 12 + 5 + self.medir(nome, tamanho) + 14
        return largura

    def png(self) -> bytes:
        saida = BytesIO()
        self.img.save(saida, format="PNG", optimize=True)
        return saida.getvalue()


def _passo(maximo: float, alvo: int = 5, *, inteiro: bool = False) -> float:
    """Passo "redondo" do eixo (1, 2, 2,5 ou 5 vezes uma potência de 10); contagem não tem passo quebrado."""
    if maximo <= 0:
        return 1.0
    bruto = maximo / alvo
    potencia = 10 ** math.floor(math.log10(bruto))
    for multiplo in ((1, 2, 5, 10) if inteiro else (1, 2, 2.5, 5, 10)):
        if bruto <= multiplo * potencia:
            return max(1.0, multiplo * potencia) if inteiro else multiplo * potencia
    return 10 * potencia


def _eixo_reais(valor: float) -> str:
    if valor >= 1000:
        mil = valor / 1000
        texto = _milhar(mil) if abs(mil - round(mil)) < 1e-9 else f"{mil:.1f}".replace(".", ",")
        return f"R$ {texto}k"
    return f"R$ {valor:.0f}"


def grafico_barras_horizontais(
    titulo: str,
    linhas: list[tuple[str, list[float]]],
    series: list[tuple[str, str]],
    *,
    largura: int,
    altura: int,
    rotulo_valor: Callable[[float], str],
    eixo_moeda: bool = False,
    vazio: str = "Sem dados no escopo.",
) -> bytes:
    """Barras deitadas (empilhadas quando há mais de uma série), da maior para a menor, com o total na ponta."""
    tela = _Tela(largura, altura)
    tela.titulo(titulo)
    totais = [sum(valores) for _, valores in linhas]
    if not linhas or max(totais, default=0) <= 0:
        tela.vazio(vazio)
        return tela.png()

    topo, base = 44, altura - 28
    largura_rotulos = min(max(tela.medir(nome, 9.5) for nome, _ in linhas), largura * 0.36)
    esquerda, direita = 14 + largura_rotulos + 10, largura - 16
    maximo = max(totais) * 1.18
    passo = _passo(maximo, inteiro=not eixo_moeda)
    formato_eixo = _eixo_reais if eixo_moeda else _milhar
    escala = (direita - esquerda) / maximo

    marca = 0.0
    while marca <= maximo + 1e-9:
        x = esquerda + marca * escala
        if marca > 0:
            tela.tracejado(x, topo, x, base, GRADE)
        tela.texto(x, base + 6, formato_eixo(marca), 8.5, ARDOSIA, ancora="ma")
        marca += passo
    tela.linha(esquerda, topo, esquerda, base, BORDA)
    tela.linha(esquerda, base, direita, base, BORDA)

    faixa = (base - topo) / len(linhas)
    espessura = faixa * 0.62
    for indice, ((nome, valores), total) in enumerate(zip(linhas, totais)):
        centro = topo + faixa * (indice + 0.5)
        tela.texto(esquerda - 8, centro, tela.cortar(nome, 9.5, largura_rotulos), 9.5, ROTULO_GRAFICO, ancora="rm")
        x = esquerda
        for valor, (_, cor) in zip(valores, series):
            comprimento = max(0.0, valor) * escala
            tela.retangulo(x, centro - espessura / 2, x + comprimento, centro + espessura / 2, cor)
            x += comprimento
        tela.texto(x + 6, centro, rotulo_valor(total), 9, TEXTO_GRAFICO, "bold", ancora="lm")

    if len(series) > 1:  # embaixo à direita: as barras menores ficam por último
        largura_legenda = sum(12 + 5 + tela.medir(nome, 9.5) + 14 for nome, _ in series) - 14
        tela.legenda(direita - largura_legenda - 12, base - 30, series, caixa=True)
    return tela.png()


def grafico_colunas_agrupadas(
    titulo: str,
    periodos: list[str],
    series: list[tuple[str, str, list[float]]],
    *,
    largura: int,
    altura: int,
    vazio: str = "Sem movimentações no período.",
) -> bytes:
    """Colunas lado a lado por período (entradas x saídas), com o valor em cima de cada coluna."""
    tela = _Tela(largura, altura)
    tela.titulo(titulo)
    maior = max((max(valores, default=0) for _, _, valores in series), default=0)
    if not periodos or maior <= 0:
        tela.vazio(vazio)
        return tela.png()

    legenda = [(nome, cor) for nome, cor, _ in series]
    largura_legenda = sum(12 + 5 + tela.medir(nome, 9.5) + 14 for nome, _ in legenda) - 14
    tela.legenda(largura - 16 - largura_legenda, 15, legenda)

    maximo = maior * 1.15
    passo = _passo(maximo, inteiro=True)
    rotulos_y = []
    marca = 0.0
    while marca <= maximo + 1e-9:
        rotulos_y.append(marca)
        marca += passo
    largura_eixo = max(tela.medir(_milhar(v), 8.5) for v in rotulos_y)
    topo, base = 48, altura - 46
    esquerda, direita = 14 + largura_eixo + 8, largura - 16
    escala = (base - topo) / maximo

    for marca in rotulos_y:
        y = base - marca * escala
        if marca > 0:
            tela.tracejado(esquerda, y, direita, y, GRADE)
        tela.texto(esquerda - 6, y, _milhar(marca), 8.5, ARDOSIA, ancora="rm")
    tela.linha(esquerda, topo, esquerda, base, BORDA)
    tela.linha(esquerda, base, direita, base, BORDA)

    faixa = (direita - esquerda) / len(periodos)
    coluna = faixa * 0.38
    com_rotulo = len(periodos) <= 14
    deslocamentos = [(-coluna / 2) - (coluna * (len(series) - 1) / 2) + coluna * (i + 0.5) for i in range(len(series))]
    for indice, periodo in enumerate(periodos):
        centro = esquerda + faixa * (indice + 0.5)
        for (_, cor, valores), deslocamento in zip(series, deslocamentos):
            valor = valores[indice] if indice < len(valores) else 0
            x = centro + deslocamento
            y = base - max(0.0, valor) * escala
            tela.retangulo(x - coluna / 2 + 0.5, y, x + coluna / 2 - 0.5, base, cor)
            if com_rotulo and valor > 0:
                tela.texto(x, y - 2, _milhar(valor), 7.5, cor, "bold", ancora="mb")
        tela.texto_girado(centro + 4, base + 5, periodo, 8.5, ARDOSIA)
    return tela.png()


# ---------------------------------------------------------------- painel


def _mesclar(ws, linha: int, col_ini: int, col_fim: int, valor: Any = None, *, fonte: Font | None = None,
             fundo: str | None = None, alinhar: str = "left", quebra: bool = False, formato: str | None = None,
             linha_fim: int | None = None):
    linha_fim = linha_fim or linha
    if col_fim > col_ini or linha_fim > linha:
        ws.merge_cells(start_row=linha, start_column=col_ini, end_row=linha_fim, end_column=col_fim)
    celula = ws.cell(row=linha, column=col_ini)
    if valor is not None:
        celula.value = valor
    if fonte is not None:
        celula.font = fonte
    if fundo:
        for r in range(linha, linha_fim + 1):
            for c in range(col_ini, col_fim + 1):
                ws.cell(row=r, column=c).fill = _preenchimento(fundo)
    if formato:
        celula.number_format = formato
    celula.alignment = Alignment(horizontal=alinhar, vertical="center", wrap_text=quebra, indent=1 if alinhar == "left" else 0)
    return celula


def _caixa(ws, linha_ini: int, linha_fim: int, col_ini: int, col_fim: int, *, cor_topo: str | None = None,
           cor_esquerda: str | None = None) -> None:
    """Borda fina em volta de um bloco; faixa grossa colorida no topo ou à esquerda (como os cartões do PDF)."""
    fina = Side(style="thin", color=GRADE)
    for r in range(linha_ini, linha_fim + 1):
        for c in range(col_ini, col_fim + 1):
            topo = fina if r == linha_ini else None
            if r == linha_ini and cor_topo:
                topo = Side(style="thick", color=cor_topo)
            esquerda = fina if c == col_ini else None
            if c == col_ini and cor_esquerda:
                esquerda = Side(style="thick", color=cor_esquerda)
            ws.cell(row=r, column=c).border = Border(
                left=esquerda, right=fina if c == col_fim else None,
                top=topo, bottom=fina if r == linha_fim else None,
            )


def _titulo_secao(ws, linha: int, texto: str) -> None:
    _mesclar(ws, linha, 2, 12, texto, fonte=Font(size=11, bold=True, color=NAVY))
    ws.cell(row=linha, column=2).alignment = Alignment(horizontal="left", vertical="bottom")
    baixo = Side(style="medium", color=NAVY)
    for c in range(2, 13):
        ws.cell(row=linha, column=c).border = Border(bottom=baixo)
    ws.row_dimensions[linha].height = 22


def _cartao(ws, coluna: int, linha: int, rotulo: str, valor: Any, formato: str, detalhe: str, cor: str, fundo: str) -> None:
    _mesclar(ws, linha, coluna, coluna + 1, rotulo, fonte=Font(size=8, bold=True, color=ARDOSIA), fundo=fundo)
    _mesclar(ws, linha + 1, coluna, coluna + 1, valor, fonte=Font(size=15, bold=True, color=cor), fundo=fundo, formato=formato)
    _mesclar(ws, linha + 2, coluna, coluna + 1, detalhe, fonte=Font(size=7.5, italic=True, color=CINZA), fundo=fundo)
    _caixa(ws, linha, linha + 2, coluna, coluna + 1, cor_esquerda=cor)


def _link_para_aba(celula, aba: str) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    celula.hyperlink = Hyperlink(ref=celula.coordinate, location=f"'{aba}'!A1", display=str(celula.value or ""))


def link_voltar(ws, linha: int, coluna_fim: int) -> None:
    """Botão "Voltar ao Painel Visual" (linha livre logo abaixo do cabeçalho de cada aba)."""
    celula = _mesclar(
        ws, linha, 1, max(1, coluna_fim), TEXTO_VOLTAR,
        fonte=Font(size=10, bold=True, underline="single", color=BRANCO), fundo=TEAL, alinhar="center",
    )
    _link_para_aba(celula, NOME_PAINEL)
    ws.row_dimensions[linha].height = 20


def _quebrar_pagina_antes(ws, linha: int) -> None:
    """Na impressão, `linha` começa uma página nova (gráfico ou foto não sai cortado ao meio)."""
    from openpyxl.worksheet.pagebreak import Break

    if linha > 1:
        ws.row_breaks.append(Break(id=linha - 1))


def preparar_impressao(ws) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _categorias_para_grafico(categorias: dict[str, dict[str, Any]]) -> list[tuple[str, list[float]]]:
    linhas = sorted(
        ((nome, [float(d.get("valor_real") or 0), float(d.get("valor_estimado") or 0)]) for nome, d in categorias.items()),
        key=lambda atual: (-sum(atual[1]), atual[0]),
    )
    linhas = [linha for linha in linhas if sum(linha[1]) > 0]
    if len(linhas) > MAX_CATEGORIAS_GRAFICO + 1:
        resto = linhas[MAX_CATEGORIAS_GRAFICO:]
        linhas = linhas[:MAX_CATEGORIAS_GRAFICO] + [(
            f"Outras ({len(resto)} categorias)",
            [sum(v[0] for _, v in resto), sum(v[1] for _, v in resto)],
        )]
    return linhas


def _saidas_para_grafico(categorias: dict[str, dict[str, Any]]) -> list[tuple[str, list[float]]]:
    linhas = sorted(
        ((nome, [float(d.get("saida_eventos") or 0)]) for nome, d in categorias.items()),
        key=lambda atual: (-atual[1][0], atual[0]),
    )
    linhas = [linha for linha in linhas if linha[1][0] > 0]
    if len(linhas) > MAX_CATEGORIAS_GRAFICO + 1:
        resto = linhas[MAX_CATEGORIAS_GRAFICO:]
        linhas = linhas[:MAX_CATEGORIAS_GRAFICO] + [(f"Outras ({len(resto)} categorias)", [sum(v[0] for _, v in resto)])]
    return linhas


def _vitrine(ws, linha: int, titulo: str, cor: str, destaques: list[dict[str, Any]], valor_de: Callable[[dict[str, Any]], Any],
             formato: str, fotos: FotosDosItens, *, nova_pagina: bool = True) -> int:
    """Cartões com foto, 4 por linha (B:C, E:F, H:I, K:L), cada bloco numa página. Devolve a próxima linha livre."""
    if nova_pagina:
        _quebrar_pagina_antes(ws, linha)
    _mesclar(ws, linha, 2, 12, titulo, fonte=Font(size=10.5, bold=True, color=BRANCO), fundo=cor)
    ws.row_dimensions[linha].height = 22
    linha += 2
    colunas = (2, 5, 8, 11)
    for inicio in range(0, len(destaques), len(colunas)):
        foto, nome, info, valor = linha, linha + 1, linha + 2, linha + 3
        ws.row_dimensions[foto].height = ALTURA_FOTO_VITRINE
        ws.row_dimensions[nome].height = 30
        ws.row_dimensions[info].height = 15
        ws.row_dimensions[valor].height = 21
        ws.row_dimensions[linha + 4].height = 10
        for posicao, item in enumerate(destaques[inicio:inicio + len(colunas)]):
            coluna = colunas[posicao]
            rank = inicio + posicao + 1
            codigo = str(item.get("codigo") or "")
            celula_foto = _mesclar(ws, foto, coluna, coluna + 1, fundo=BRANCO, alinhar="center")
            colocou = fotos.colocar(
                ws, codigo=codigo, coluna=coluna, linha=foto,
                caixa_largura=largura_px(ws, coluna) + largura_px(ws, coluna + 1),
                caixa_altura=ALTURA_FOTO_VITRINE * 4 / 3, lado=LADO_FOTO_VITRINE,
            )
            if not colocou:
                celula_foto.value = "SEM FOTO"
                celula_foto.font = Font(size=8, italic=True, color=CINZA_CLARO)
            _mesclar(ws, nome, coluna, coluna + 1, str(item.get("descricao") or codigo),
                     fonte=Font(size=9, bold=True, color=TEXTO), fundo=FUNDO_CARTAO, alinhar="center", quebra=True)
            detalhe = " · ".join(parte for parte in (f"#{rank}", codigo, str(item.get("categoria") or "")) if parte)
            _mesclar(ws, info, coluna, coluna + 1, detalhe, fonte=Font(size=7.5, color=CINZA), fundo=FUNDO_CARTAO, alinhar="center")
            _mesclar(ws, valor, coluna, coluna + 1, valor_de(item), fonte=Font(size=11, bold=True, color=cor),
                     fundo=FUNDO_CARTAO, alinhar="center", formato=formato)
            _caixa(ws, foto, valor, coluna, coluna + 1, cor_topo=cor)
        linha += 5
    return linha + 1


def criar_painel_visual(
    wb,
    *,
    itens: list[dict[str, Any]],
    categorias: dict[str, dict[str, Any]],
    timeline: list[dict[str, Any]],
    rankings: dict[str, list[dict[str, Any]]],
    scope_label: str,
    cabecalho: list[str],
    gerado_em: str,
    gerado_por: str | None,
    ultima_movimentacao: str,
    fotos: FotosDosItens,
) -> None:
    """Cria a aba Painel Visual na frente das outras e liga cada aba de volta a ela."""
    ws = wb.create_sheet(NOME_PAINEL, 0)
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = NAVY
    for letra, largura in {"A": 3, "B": 18, "C": 18, "D": 3, "E": 18, "F": 18, "G": 3, "H": 18, "I": 18, "J": 3,
                           "K": 18, "L": 18, "M": 3}.items():
        ws.column_dimensions[letra].width = largura

    def soma(chave: str) -> float:
        return round(sum(float(item.get(chave) or 0) for item in itens), 2)

    valor_doc, valor_est = soma("valor_total_real"), soma("valor_total_estimado")
    com_saldo = sum(1 for item in itens if float(item.get("saldo_base") or 0) > 0)
    entradas = int(sum(int(item.get("entrada_eventos") or 0) for item in itens))
    saidas = int(sum(int(item.get("saida_eventos") or 0) for item in itens))
    alertas = sum(1 for item in itens if item.get("has_price_alert"))
    bloqueados = sum(1 for item in itens if item.get("price_blocked") or item.get("preco_reposicao_bloqueado"))

    # Cabeçalho
    ws.row_dimensions[1].height = 8
    titulo = (
        "RELATÓRIO EXECUTIVO DE ESCOPO GERAL — ALMOXARIFADO" if scope_label == "Geral"
        else f"RELATÓRIO EXECUTIVO DE ESCOPO — {scope_label.upper()}"
    )
    _mesclar(ws, 2, 2, 12, titulo, fonte=Font(size=16, bold=True, color=BRANCO), fundo=NAVY, alinhar="center")
    ws.row_dimensions[2].height = 34
    gerado = f"Gerado em {gerado_em}" + (f" por {gerado_por}" if gerado_por else "")
    linha_1 = " · ".join([*cabecalho[:2], gerado])
    linha_2 = " · ".join([*cabecalho[2:], f"Escopo: {scope_label}", f"Última movimentação: {ultima_movimentacao}"])
    _mesclar(ws, 3, 2, 12, linha_1, fonte=Font(size=9.5, italic=True, color=GRADE), fundo=NAVY_ESCURO, alinhar="center")
    _mesclar(ws, 4, 2, 12, linha_2, fonte=Font(size=9, color=ARDOSIA), fundo=FUNDO_CLARO, alinhar="center")
    ws.row_dimensions[3].height = 18
    ws.row_dimensions[4].height = 18
    ws.row_dimensions[5].height = 10

    # Indicadores
    _titulo_secao(ws, 6, "INDICADORES PRINCIPAIS (BATEU O OLHO, ENTENDEU!)")
    total_estoque = valor_doc + valor_est
    cartoes = [
        [
            ("ITENS NO ESCOPO", len(itens), INTEIRO, f"{_milhar(com_saldo)} com saldo · {len(categorias)} categorias", NAVY, FUNDO_CLARO),
            ("VALOR DOCUMENTADO", valor_doc, MOEDA, f"{_percentual(valor_doc, total_estoque)} do valor em estoque", NAVY, FUNDO_CLARO),
            ("VALOR ESTIMADO", valor_est, MOEDA, f"{_percentual(valor_est, total_estoque)} · sem preço documentado", OURO, FUNDO_CLARO),
            ("REPOSIÇÃO DO SALDO", soma("valor_reposicao_total"), MOEDA, "custo para repor o saldo atual", TEAL, FUNDO_CLARO),
        ],
        [
            ("SAÍDAS REGISTRADAS", saidas, INTEIRO, f"{_milhar(entradas)} entradas no histórico", NAVY, FUNDO_NAVY),
            ("ECONOMIA POTENCIAL", soma("economia_potencial"), MOEDA, "cotações externas mais baratas", TEAL, FUNDO_TEAL),
            ("ALERTAS DE PREÇO", alertas, INTEIRO, "itens para revisar o preço", OURO, FUNDO_OURO),
            ("PREÇOS BLOQUEADOS", bloqueados, INTEIRO, "lote/pacote sem fator de conversão", CORAL, FUNDO_CORAL),
        ],
    ]
    for linha, fileira in ((7, cartoes[0]), (11, cartoes[1])):
        ws.row_dimensions[linha].height = 16
        ws.row_dimensions[linha + 1].height = 26
        ws.row_dimensions[linha + 2].height = 15
        for coluna, cartao in zip((2, 5, 8, 11), fileira):
            _cartao(ws, coluna, linha, *cartao)
    ws.row_dimensions[10].height = 8
    ws.row_dimensions[14].height = 12

    # Navegação
    _mesclar(ws, 15, 2, 12, "NAVEGAÇÃO RÁPIDA — CLIQUE PARA ABRIR QUALQUER ABA DO RELATÓRIO",
             fonte=Font(size=10.5, bold=True, color=BRANCO), fundo=TEAL)
    ws.row_dimensions[15].height = 22
    abas = [nome for nome in wb.sheetnames if nome != NOME_PAINEL]
    por_coluna = max(3, math.ceil(len(abas) / 3))
    for indice, aba in enumerate(abas):
        nome, descricao = ABAS.get(aba, (aba, ""))
        linha = 16 + indice % por_coluna
        coluna = (2, 5, 8)[min(2, indice // por_coluna)]
        celula = _mesclar(ws, linha, coluna, coluna + 1, f"▸ {nome}" + (f" — {descricao}" if descricao else ""),
                          fonte=Font(size=9.5, underline="single", color=NAVY), fundo=FUNDO_CLARO)
        _link_para_aba(celula, aba)
        _caixa(ws, linha, linha, coluna, coluna + 1)
    ultima_nav = 16 + por_coluna - 1
    for linha in range(16, ultima_nav + 1):
        ws.row_dimensions[linha].height = 22
    _mesclar(
        ws, 16, 11, 12,
        "DICA DE USO: clique num link para abrir a aba. Em cada aba, o botão verde "
        f"\"{TEXTO_VOLTAR}\" traz você de volta para cá.",
        fonte=Font(size=8.5, italic=True, color="78350F"), fundo=FUNDO_OURO, quebra=True, linha_fim=ultima_nav,
    )
    _caixa(ws, 16, ultima_nav, 11, 12, cor_esquerda=OURO)

    # Gráficos (página 2 na impressão)
    linha = ultima_nav + 2
    _quebrar_pagina_antes(ws, linha)
    _titulo_secao(ws, linha, "ANÁLISE VISUAL (GRÁFICOS EXECUTIVOS)")
    linha += 1
    ws.row_dimensions[linha].height = 8
    linha += 1
    valor_categorias = _categorias_para_grafico(categorias)
    saidas_categorias = _saidas_para_grafico(categorias)
    altura_cat = max(230, 78 + 21 * max(len(valor_categorias), len(saidas_categorias)))
    largura_meia = largura_px(ws, 2) * 4 + largura_px(ws, 4) - 4
    colocar_png(ws, grafico_barras_horizontais(
        "Valor em Estoque por Categoria (Documentado vs Estimado)", valor_categorias,
        [("Documentado", NAVY), ("Estimado", OURO)], largura=largura_meia, altura=altura_cat,
        rotulo_valor=_reais_inteiro, eixo_moeda=True, vazio="Nenhum item com valor em estoque.",
    ), coluna=2, linha=linha, largura=largura_meia, altura=altura_cat)
    colocar_png(ws, grafico_barras_horizontais(
        "Volume de Saídas por Categoria (Uso Operacional)", saidas_categorias, [("Saídas", TEAL)],
        largura=largura_meia, altura=altura_cat, rotulo_valor=_milhar, vazio="Nenhuma saída registrada.",
    ), coluna=8, linha=linha, largura=largura_meia, altura=altura_cat)
    linha = linha_depois_de(ws, linha, altura_cat) + 1

    largura_inteira = sum(largura_px(ws, c) for c in range(2, 13)) - 4
    altura_timeline = 300
    colocar_png(ws, grafico_colunas_agrupadas(
        "Evolução Mensal de Movimentações (Entradas vs Saídas)",
        [str(p.get("period_label") or "") for p in timeline],
        [
            ("Entradas", TEAL, [float(p.get("entradas") or 0) for p in timeline]),
            ("Saídas", NAVY, [float(p.get("saidas") or 0) for p in timeline]),
        ],
        largura=largura_inteira, altura=altura_timeline,
    ), coluna=2, linha=linha, largura=largura_inteira, altura=altura_timeline)
    linha = linha_depois_de(ws, linha, altura_timeline) + 1

    # Vitrine com fotos (o título vai junto do primeiro bloco)
    _quebrar_pagina_antes(ws, linha)
    _titulo_secao(ws, linha, "ITENS EM DESTAQUE (COM FOTO)")
    linha += 2
    linha = _vitrine(ws, linha, "MAIOR VALOR EM ESTOQUE", NAVY, (rankings.get("mais_caros") or [])[:8],
                     lambda item: round(float(item.get("valor_total") or 0), 2), MOEDA, fotos, nova_pagina=False)
    linha = _vitrine(ws, linha, "MAIS RETIRADOS (SAÍDAS REGISTRADAS)", TEAL, (rankings.get("mais_usados") or [])[:8],
                     lambda item: int(item.get("saida_eventos") or 0), '#,##0 "saídas"', fotos)
    alertas_destaque = (rankings.get("com_alerta") or [])[:4]
    if alertas_destaque:
        linha = _vitrine(ws, linha, "ALERTAS DE PREÇO PARA REVISAR", OURO, alertas_destaque,
                         lambda item: round(float(item.get("valor_total") or 0), 2), MOEDA, fotos)
    com_foto = sum(1 for item in itens if fotos.tem_foto(item.get("codigo")))
    _mesclar(
        ws, linha, 2, 12,
        f"Fotos: {_milhar(com_foto)} de {_milhar(len(itens))} itens do escopo têm foto cadastrada. As fotos também "
        "aparecem nas abas Detalhamento, Rankings, Reposição e Mercado e Inconsistências.",
        fonte=Font(size=8.5, italic=True, color=CINZA),
    )

    preparar_impressao(ws)
    for aba in wb.worksheets:
        aba.sheet_view.tabSelected = aba is ws
    wb.active = 0
