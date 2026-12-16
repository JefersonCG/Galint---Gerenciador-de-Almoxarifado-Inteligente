"""Quantidade do relatório em embalagem e na unidade do saldo, e o relatório em imagem (16/12/2026).

Pedido do usuário, com o print do RELATORIO DE RETIRADAS POR ITEM do CLORO GRANULADO 10KG: "preciso que esse
relatório amostre as quantidades em kg e em unidades. supondo: uma coluna; 2 unidades e a outra coluna com a
quilagem ou litragem. isso para esses tipos de materiais... e quero que o sistema gere nesses relatórios o mesmo
esquema das imagens de retiradas. e que o sistema me gere a opção de gerar uma imagem do relatório, para uma melhor
visualização em celulares".

Erro que originou: a coluna "Qtd." trazia o número cru da linha antiga, sem dizer de que unidade era. No cloro
(balde de 10 kg) "10" é 10 kg (1 balde) e "2" é 2 baldes (20 kg) — os dois na mesma coluna, sem como distinguir — e
o rodapé somava tudo junto: "Quantidade total movimentada: 665.6666660000001".

A conta é a mesma das imagens de retirada: vale o que o motor gravou no razão (StockMovement), com a quantidade e a
unidade digitadas do metadata; a linha do ledger_backfill é pulada porque nela o fator nem sempre foi aplicado (a
reconstrução antiga gravou 1 rolo como -1). Sem razão, o número da linha antiga vale como unidade do saldo, que é o
que o relatório já mostrava.

O desenho da imagem é o mesmo das imagens de retirada (services/cartao_movimento.py): faixa colorida com o título,
foto do item, etiquetas, resumo em destaque e o rodapé com a data e GALINT. Tudo em MAIÚSCULAS e sem frase
explicativa. Acima de muitas linhas a lista vai para 2 colunas, para a imagem não ficar comprida demais no celular.
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Sequence

from flask import current_app
from PIL import Image, ImageDraw

from ..models import Item, StockMovement
from .cartao_movimento import (
    COR_FUNDO,
    COR_FUNDO_FOTO,
    COR_LINHA,
    COR_SUAVE,
    COR_TEXTO,
    CORES,
    MARGEM,
    _colar_foto,
    _fonte,
    _maiusculo,
    _quebrar,
)
from .historico_do_item import _nome_da_unidade, _numero
from .legacy_stock_normalizer import (
    ignore_packaging_metadata_for_stock,
    is_packaging_unit_code,
    resolve_canonical_unit,
    resolve_packaging_factor,
)

LARGURA_TABELA = 1240  # largura de uma coluna de lista, em pixels
ALTURA_LINHA = 48
ALTURA_LINHA_FOTO = 84  # linha mais alta quando a lista tem a miniatura do item (16/12/2026, ficha do colaborador)
MINIATURA = 68
LIMITE_2_COLUNAS = 2600  # acima desta altura estimada (px) a lista vai para 2 colunas
COR_ZEBRA = (244, 246, 250)
COR_CABECALHO = (31, 41, 55)
FOTO_ITEM = 190


@dataclass(frozen=True)
class Quantidade:
    """Uma retirada contada das duas formas: em embalagem e na unidade do saldo."""

    unidades: float
    unidades_texto: str
    grandeza: float | None
    grandeza_texto: str


@dataclass(frozen=True)
class Embalagem:
    """Como o item é contado: quanto cabe na embalagem, a unidade do saldo e o nome da embalagem."""

    fator: float
    unidade_base: str
    embalagem: str

    @property
    def tem_embalagem(self) -> bool:
        return bool(self.embalagem) and self.fator > 1

    @property
    def nome_embalagem(self) -> str:
        """"BALDES", "ROLOS": o título da coluna das unidades."""
        return _nome_da_unidade(self.embalagem, 2) if self.tem_embalagem else ""

    @property
    def nome_unidade(self) -> str:
        """"KG", "L", "M": o título da coluna da quilagem/litragem."""
        return _nome_da_unidade(self.unidade_base, 2) if self.tem_embalagem else ""


SEM_EMBALAGEM = Embalagem(0.0, "", "")


def _float(valor: Any) -> float | None:
    try:
        if valor is None:
            return None
        return float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _campo(linha: Any, *nomes: str) -> Any:
    for nome in nomes:
        valor = linha.get(nome) if isinstance(linha, dict) else getattr(linha, nome, None)
        if valor is not None:
            return valor
    return None


def numero(valor: Any) -> str:
    """"66,57": número com vírgula e sem a cauda do ponto flutuante (665.6666660000001)."""
    return _numero(_float(valor) or 0.0)


def embalagem_do_codigo(codigo: Any) -> Embalagem:
    """Embalagem do item pelo código. Chamada depois de `preparar`, o cadastro já está carregado na sessão."""
    chave = str(codigo or "").strip()
    if not chave:
        return SEM_EMBALAGEM
    try:
        from ..extensions import db

        return embalagem_do_item(db.session.get(Item, chave))
    except Exception:  # noqa: BLE001 - o relatório sai mesmo sem o cadastro
        return SEM_EMBALAGEM


def embalagem_do_item(item: Item | None) -> Embalagem:
    """Fator, unidade do saldo e nome da embalagem do item — o mesmo motor das imagens de retirada."""
    if item is None:
        return SEM_EMBALAGEM
    try:
        nome = str(getattr(item, "tipo_embalagem_novo", "") or "").strip().lower()
        if not nome or nome == "nenhum" or ignore_packaging_metadata_for_stock(item):
            return SEM_EMBALAGEM
        fator = float(resolve_packaging_factor(item) or 0.0)
        unidade = str(resolve_canonical_unit(item) or "")
    except Exception:  # noqa: BLE001 - o relatório sai mesmo sem a embalagem
        return SEM_EMBALAGEM
    if fator <= 1 or not unidade:
        return SEM_EMBALAGEM
    return Embalagem(fator, unidade, nome)


def quantidade_da_linha(
    embalagem: Embalagem,
    *,
    quantidade: Any,
    movimento: StockMovement | None = None,
) -> Quantidade:
    """Quantidade de uma retirada nas duas colunas; sem embalagem, só a primeira é preenchida."""
    base = abs(_float(quantidade) or 0.0)
    unidade_base = embalagem.unidade_base
    digitada: float | None = None
    unidade_digitada = ""

    if movimento is not None:
        meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
        do_razao = abs(_float(movimento.quantity_base) or 0.0)
        if do_razao > 0:
            base = do_razao
        unidade_base = str(movimento.unit_base or unidade_base or "")
        digitada = _float(meta.get("input_quantity"))
        unidade_digitada = str(meta.get("input_unit") or "").strip().lower()

    if not embalagem.tem_embalagem:
        return Quantidade(base, f"{_numero(base)} {_nome_da_unidade(unidade_base, base)}".strip(), None, "")

    if digitada is not None and digitada > 0 and is_packaging_unit_code(unidade_digitada):
        unidades = abs(digitada)
    else:
        unidades = base / embalagem.fator
    unidades = round(unidades, 3)
    return Quantidade(
        unidades,
        f"{_numero(unidades)} {_nome_da_unidade(embalagem.embalagem, unidades)}".strip(),
        base,
        f"{_numero(base)} {_nome_da_unidade(unidade_base, base)}".strip(),
    )


def movimentos_do_motor(chaves: Sequence[tuple[str, Any]]) -> dict[tuple[str, str], StockMovement]:
    """{(código, id da saída): movimento do razão} numa consulta só, sem as linhas do ledger_backfill."""
    codigos = sorted({str(codigo) for codigo, referencia in chaves if codigo and referencia is not None})
    referencias = sorted({str(referencia) for codigo, referencia in chaves if codigo and referencia is not None})
    if not codigos or not referencias:
        return {}
    try:
        linhas = (
            StockMovement.query
            .filter(
                StockMovement.product_id.in_(codigos),
                StockMovement.reference_id.in_(referencias),
                StockMovement.movement_type == "saida",
            )
            .order_by(StockMovement.id.asc())
            .all()
        )
    except Exception:  # noqa: BLE001 - sem razão o relatório sai com o número da linha antiga
        return {}
    encontrados: dict[tuple[str, str], StockMovement] = {}
    for movimento in linhas:
        meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
        if meta.get("source") == "ledger_backfill":
            continue
        encontrados.setdefault((str(movimento.product_id), str(movimento.reference_id)), movimento)
    return encontrados


def preparar(linhas: Sequence[Any], *, codigo_padrao: str | None = None) -> list[Quantidade]:
    """Quantidade de cada linha do relatório, na mesma ordem. Duas consultas, não uma por linha.

    Cada linha traz `codigo_item` (ou o `codigo_padrao` do relatório por item), `id_saida` e `quantidade`.
    """
    codigos: list[str] = []
    chaves: list[tuple[str, Any]] = []
    for linha in linhas:
        codigo = str(_campo(linha, "codigo_item", "codigo") or codigo_padrao or "").strip()
        codigos.append(codigo)
        chaves.append((codigo, _campo(linha, "id_saida", "id")))

    itens: dict[str, Item] = {}
    distintos = sorted({codigo for codigo in codigos if codigo})
    if distintos:
        try:
            itens = {item.codigo_item: item for item in Item.query.filter(Item.codigo_item.in_(distintos)).all()}
        except Exception:  # noqa: BLE001 - sem o cadastro o relatório sai sem a coluna da embalagem
            itens = {}

    embalagens: dict[str, Embalagem] = {codigo: embalagem_do_item(item) for codigo, item in itens.items()}
    movimentos = movimentos_do_motor(chaves)

    preparadas: list[Quantidade] = []
    for linha, codigo, (_, referencia) in zip(linhas, codigos, chaves):
        embalagem = embalagens.get(codigo, SEM_EMBALAGEM)
        movimento = movimentos.get((codigo, str(referencia))) if referencia is not None else None
        preparadas.append(
            quantidade_da_linha(embalagem, quantidade=_campo(linha, "quantidade"), movimento=movimento)
        )
    return preparadas


def somar(quantidades: Sequence[Quantidade]) -> tuple[float, float]:
    """(total em embalagens, total na unidade do saldo) — arredondados, sem o 665.6666660000001."""
    unidades = round(sum(float(q.unidades or 0.0) for q in quantidades), 2)
    grandeza = round(sum(float(q.grandeza or 0.0) for q in quantidades), 2)
    return unidades, grandeza


def somar_na_unidade_do_saldo(quantidades: Sequence[Quantidade]) -> float:
    """Total da coluna da quantidade: o item com embalagem entra em kg/L/m, o sem embalagem na unidade dele.

    Relatório por colaborador: as linhas são de itens diferentes, então o total continua sendo a soma dos números
    que estão na tela — só que agora cada um na unidade em que o item é contado.
    """
    return round(sum(float(q.grandeza if q.grandeza is not None else q.unidades or 0.0) for q in quantidades), 2)


# ---------------------------------------------------------------- imagem


def foto_do_item(item: Item | None) -> Path | None:
    caminho_relativo = str(getattr(item, "foto_path", "") or "").strip().lstrip("/")
    if not caminho_relativo:
        return None
    if caminho_relativo.lower().startswith("static/"):
        caminho_relativo = caminho_relativo[len("static/"):]
    try:
        caminho = Path(current_app.root_path) / "static" / caminho_relativo
    except Exception:  # noqa: BLE001 - fora do app a imagem sai sem a foto
        return None
    return caminho if caminho.is_file() else None


def _texto_cortado(draw: ImageDraw.ImageDraw, texto: str, fonte: Any, largura: int) -> str:
    if draw.textlength(texto, font=fonte) <= largura:
        return texto
    while texto and draw.textlength(texto + "…", font=fonte) > largura:
        texto = texto[:-1]
    return texto.rstrip() + "…"


def altura_da_linha(dados: dict[str, Any]) -> int:
    """Lista com miniatura do item precisa de linha mais alta (16/12/2026, ficha do colaborador)."""
    return ALTURA_LINHA_FOTO if any(coluna.get("foto") for coluna in (dados.get("colunas") or [])) else ALTURA_LINHA


def _desenhar_lista(dados: dict[str, Any], largura: int, fontes: dict[str, Any],
                    linhas: list[list[str]]) -> Image.Image:
    """Uma coluna da lista: cabeçalho escuro, linhas zebradas e colunas alinhadas.

    A coluna marcada com `foto` recebe o caminho do arquivo na célula e vira a miniatura do item.
    """
    colunas = dados.get("colunas") or []
    pesos = [max(1, int(coluna.get("peso") or 1)) for coluna in colunas]
    vaos = 16 * (len(colunas) - 1) if colunas else 0
    livre = max(largura - vaos, 1)
    larguras = [int(livre * peso / sum(pesos)) for peso in pesos]
    alt_linha = altura_da_linha(dados)

    altura = alt_linha * (len(linhas) + 1)
    tira = Image.new("RGB", (largura, altura), COR_FUNDO)
    draw = ImageDraw.Draw(tira)

    draw.rectangle((0, 0, largura, alt_linha), fill=COR_CABECALHO)
    x = 0
    for coluna, coluna_largura in zip(colunas, larguras):
        draw.text((x + 10, alt_linha // 2), _maiusculo(coluna.get("titulo")), font=fontes["coluna"],
                  fill=(255, 255, 255), anchor="lm")
        x += coluna_largura + 16

    for indice, linha in enumerate(linhas):
        topo = alt_linha * (indice + 1)
        if indice % 2 == 1:
            draw.rectangle((0, topo, largura, topo + alt_linha), fill=COR_ZEBRA)
        x = 0
        for coluna, coluna_largura, valor in zip(colunas, larguras, linha):
            if coluna.get("foto"):
                caminho = str(valor or "").strip()
                _colar_foto(tira, Path(caminho) if caminho else None, x + 10, topo + (alt_linha - MINIATURA) // 2, MINIATURA)
                x += coluna_largura + 16
                continue
            destaque = bool(coluna.get("destaque"))
            fonte = fontes["destaque"] if destaque else fontes["celula"]
            draw.text(
                (x + 10, topo + alt_linha // 2),
                _texto_cortado(draw, _maiusculo(valor), fonte, coluna_largura - 20),
                font=fonte,
                fill=COR_TEXTO if destaque else COR_SUAVE,
                anchor="lm",
            )
            x += coluna_largura + 16
        draw.line((0, topo + alt_linha, largura, topo + alt_linha), fill=COR_LINHA, width=1)
    draw.rectangle((0, 0, largura - 1, altura - 1), outline=COR_LINHA, width=2)
    return tira


def desenhar(dados: dict[str, Any]) -> bytes:
    """PNG do relatório, no mesmo desenho das imagens de retirada. `dados` vem de views/reports.py."""
    linhas = [[str(celula or "") for celula in linha] for linha in (dados.get("linhas") or [])]
    if not dados.get("colunas"):
        raise ValueError("Relatório sem colunas para desenhar.")

    cor = CORES["saida"]
    fontes = {
        "titulo": _fonte(46, True),
        "empresa": _fonte(24),
        "assunto": _fonte(40, True),
        "etiqueta": _fonte(24),
        "resumo_rotulo": _fonte(22, True),
        "resumo_valor": _fonte(38, True),
        "coluna": _fonte(23, True),
        "celula": _fonte(24),
        "destaque": _fonte(25, True),
        "rodape": _fonte(26),
        "rodape_b": _fonte(26, True),
    }

    duas = altura_da_linha(dados) * (len(linhas) + 1) > LIMITE_2_COLUNAS
    metade = (len(linhas) + 1) // 2 if duas else len(linhas)
    blocos = [linhas[:metade], linhas[metade:]] if duas else [linhas]
    blocos = [bloco for bloco in blocos if bloco]
    # `largura`: relatório com mais colunas pede a tira mais larga (16/12/2026, ficha do colaborador).
    largura_tabela = max(600, int(dados.get("largura") or LARGURA_TABELA))
    tiras = [_desenhar_lista(dados, largura_tabela, fontes, bloco) for bloco in blocos]
    canvas_w = MARGEM * 2 + largura_tabela * len(tiras) + (40 if len(tiras) > 1 else 0)

    cabecalho_h = 118
    foto = dados.get("foto")
    corpo_topo = cabecalho_h + 28
    altura_identidade = max(FOTO_ITEM if foto else 0, 210)
    resumo_h = 110 if dados.get("resumo") else 0
    lista_topo = corpo_topo + altura_identidade + 20 + resumo_h
    rodape_h = 22 + 36 + (36 if dados.get("registrado_por") else 0) + 28
    altura = lista_topo + max(tira.height for tira in tiras) + rodape_h

    imagem = Image.new("RGB", (canvas_w, altura), COR_FUNDO)
    draw = ImageDraw.Draw(imagem)

    draw.rectangle((0, 0, canvas_w, cabecalho_h), fill=cor)
    draw.text((MARGEM, cabecalho_h // 2), _maiusculo(dados.get("titulo")) or "RELATÓRIO", font=fontes["titulo"],
              fill=(255, 255, 255), anchor="lm")

    y = corpo_topo
    texto_x = MARGEM
    if foto:
        _colar_foto(imagem, Path(foto), MARGEM, y, FOTO_ITEM)
        texto_x = MARGEM + FOTO_ITEM + 28
    largura_texto = canvas_w - MARGEM - texto_x

    linha_y = y
    for texto_empresa in (dados.get("empresa") or [])[:3]:
        draw.text((texto_x, linha_y), _maiusculo(texto_empresa), font=fontes["empresa"], fill=COR_SUAVE)
        linha_y += 30
    linha_y += 6
    for pedaco in _quebrar(draw, _maiusculo(dados.get("assunto")), fontes["assunto"], largura_texto, max_linhas=2):
        draw.text((texto_x, linha_y), pedaco, font=fontes["assunto"], fill=COR_TEXTO)
        linha_y += 48
    etiquetas = [_maiusculo(etiqueta) for etiqueta in (dados.get("etiquetas") or []) if str(etiqueta or "").strip()]
    if etiquetas:
        draw.text((texto_x, linha_y + 4), _texto_cortado(draw, "  ·  ".join(etiquetas), fontes["etiqueta"], largura_texto),
                  font=fontes["etiqueta"], fill=COR_SUAVE)

    y = corpo_topo + altura_identidade + 20
    resumo = dados.get("resumo") or []
    if resumo:
        caixa_largura = (canvas_w - MARGEM * 2 - 20 * (len(resumo) - 1)) // len(resumo)
        for indice, (rotulo, valor) in enumerate(resumo):
            x = MARGEM + indice * (caixa_largura + 20)
            draw.rounded_rectangle((x, y, x + caixa_largura, y + 92), radius=14, fill=COR_FUNDO_FOTO, outline=COR_LINHA, width=2)
            draw.text((x + 18, y + 20), _maiusculo(rotulo), font=fontes["resumo_rotulo"], fill=COR_SUAVE)
            draw.text((x + 18, y + 50), _texto_cortado(draw, _maiusculo(valor), fontes["resumo_valor"], caixa_largura - 36),
                      font=fontes["resumo_valor"], fill=cor)

    x = MARGEM
    for tira in tiras:
        imagem.paste(tira, (x, lista_topo))
        x += largura_tabela + 40

    y = lista_topo + max(tira.height for tira in tiras) + 22
    draw.line((MARGEM, y, canvas_w - MARGEM, y), fill=COR_LINHA, width=3)
    y += 22
    draw.text((MARGEM, y), _maiusculo(dados.get("quando")), font=fontes["rodape_b"], fill=COR_TEXTO)
    draw.text((canvas_w - MARGEM, y), "GALINT", font=fontes["rodape_b"], fill=cor, anchor="ra")
    y += 36
    quem = _maiusculo(dados.get("registrado_por"))
    if quem:
        draw.text((MARGEM, y), f"GERADO POR: {quem}", font=fontes["rodape"], fill=COR_SUAVE)
        y += 36
    y += 18
    draw.rectangle((0, y - 8, canvas_w, y), fill=cor)

    saida = BytesIO()
    imagem.crop((0, 0, canvas_w, y)).save(saida, "PNG", optimize=True)
    return saida.getvalue()


__all__ = [
    "Embalagem",
    "Quantidade",
    "SEM_EMBALAGEM",
    "altura_da_linha",
    "desenhar",
    "embalagem_do_codigo",
    "embalagem_do_item",
    "foto_do_item",
    "movimentos_do_motor",
    "numero",
    "preparar",
    "quantidade_da_linha",
    "somar",
    "somar_na_unidade_do_saldo",
]
