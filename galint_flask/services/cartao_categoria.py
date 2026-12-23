"""Relatório da categoria em imagem, com a foto de cada item (23/12/2026).

Pedido do usuário, com o print do modal "Equipamentos T.I" e da imagem que o botão "Imagem" gerava (a tabela do PDF
virada em PNG, sem fotos e com a quebra de página no meio): "ao clicar em imagem, quero que esse relatório tenha as
fotos dos itens. Estilo a imagem das de retirada sem muito colorido, algo mais formal e objetivo.. isso para todas as
categorias."

Páginas de celular (1080 px de largura), POR_PAGINA itens em duas colunas: foto, nome, código e marca, saldo e mínimo,
local. Branco, cinza e preto; só o saldo no mínimo ou abaixo dele vai em vermelho-escuro, que é a informação que pede
atenção. Categoria grande vira várias páginas (Material Elétrico, 237 itens = 12): uma imagem só com tudo ficaria tão
comprida que o WhatsApp a encolheria até não dar para ler. A página de visualização (views/inventory.py) mostra as
páginas e manda todas juntas.
"""
from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import cartao_padrao as base

LARGURA = 1080
MARGEM = 40
COLUNAS = 2
GAP = 28
POR_PAGINA = 20
FOTO = 124
ALTURA_ITEM = 162

BRANCO = (255, 255, 255)
TINTA = (17, 24, 39)
CINZA = (75, 85, 99)
CINZA_CLARO = (107, 114, 128)
LINHA = (209, 213, 219)
ALERTA = (153, 27, 27)
# Localização gravada como texto vazio de sentido (o Material Elétrico tem "None" em vários itens).
_SEM_LOCAL = {"NONE", "NULL", "N/D", "ND", "-", "--", "0"}


def paginas(total: int) -> int:
    return max(1, math.ceil(max(0, int(total)) / POR_PAGINA))


def _numero(valor: Any) -> float | None:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _no_minimo(item: dict[str, Any]) -> bool:
    saldo = _numero(item.get("saldo"))
    minimo = _numero(item.get("estoque_minimo"))
    if saldo is None:
        return False
    return saldo < 0 or (minimo is not None and minimo > 0 and saldo <= minimo)


def _texto_minimo(valor: Any) -> str:
    """O mínimo para a linha do saldo; sem mínimo (zero ou vazio), nada: "MÍN 0" só ocupava espaço."""
    numero = _numero(valor)
    if numero is None or numero <= 0:
        return ""
    return base._numero(numero)


def _desenhar_item(tela: Image.Image, item: dict[str, Any], x: int, y: int, largura: int) -> None:
    draw = ImageDraw.Draw(tela)
    base._colar_foto(tela, item.get("foto"), x, y + (ALTURA_ITEM - 20 - FOTO) // 2, FOTO)
    tx = x + FOTO + 18
    util = largura - FOTO - 18
    ty = y + 6
    f_nome = base._fonte(21, "bold")
    for linha in base._linhas(draw, str(item.get("descricao") or "").upper(), f_nome, util, 2):
        draw.text((tx, ty), linha, font=f_nome, fill=TINTA)
        ty += base._alt(f_nome, 1.18)
    ty += 2
    detalhe = " · ".join(parte for parte in (str(item.get("codigo") or ""), str(item.get("marca") or "").upper()) if parte)
    if detalhe:
        f_detalhe = base._cabe(draw, detalhe, "regular", 16, util, 12)
        draw.text((tx, ty), detalhe, font=f_detalhe, fill=CINZA_CLARO)
        ty += base._alt(f_detalhe, 1.3)
    saldo = str(item.get("saldo_display") or item.get("saldo") or "0").upper()
    minimo = _texto_minimo(item.get("estoque_minimo"))
    texto_saldo = f"SALDO {saldo}" + (f" · MÍN {minimo}" if minimo else "")
    f_saldo = base._fonte(18, "bold")
    for linha in base._linhas(draw, texto_saldo, f_saldo, util, 2):
        draw.text((tx, ty), linha, font=f_saldo, fill=ALERTA if _no_minimo(item) else TINTA)
        ty += base._alt(f_saldo, 1.2)
    local = str(item.get("localizacao") or "").strip().upper()
    if local and local not in _SEM_LOCAL:
        f_local = base._cabe(draw, f"LOCAL {local}", "regular", 15, util, 12)
        draw.text((tx, ty + 1), f"LOCAL {local}", font=f_local, fill=CINZA)


def desenhar_pagina(categoria: str, itens: list[dict[str, Any]], *, pagina: int, empresa: list[str], gerado_em: str) -> bytes:
    """A página `pagina` (1 = primeira) do relatório; `itens` é a categoria inteira, já em ordem."""
    total_paginas = paginas(len(itens))
    pagina = min(max(1, int(pagina)), total_paginas)
    desta = itens[(pagina - 1) * POR_PAGINA: pagina * POR_PAGINA]

    rascunho = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    f_titulo = base._fonte(30, "black")
    f_empresa = base._fonte(15, "regular")
    f_categoria = base._cabe(rascunho, str(categoria or "").upper(), "black", 36, LARGURA - 2 * MARGEM, 20)
    f_info = base._fonte(17, "regular")
    f_pagina = base._fonte(17, "bold")
    empresa = [linha.upper() for linha in (empresa or []) if str(linha).strip()][:4]

    cabecalho = MARGEM + base._alt(f_titulo, 1.25) + len(empresa) * base._alt(f_empresa, 1.3) + 14
    cabecalho += base._alt(f_categoria, 1.2) + base._alt(f_info, 1.4) + 18
    linhas_itens = max(1, math.ceil(len(desta) / COLUNAS))
    altura = cabecalho + 2 + 10 + linhas_itens * ALTURA_ITEM + MARGEM
    tela = Image.new("RGB", (LARGURA, altura), BRANCO)
    draw = ImageDraw.Draw(tela)

    y = MARGEM
    draw.text((MARGEM, y), "RELATÓRIO DE ITENS — CATEGORIA", font=f_titulo, fill=TINTA)
    if total_paginas > 1:
        draw.text((LARGURA - MARGEM, y + 8), f"PÁGINA {pagina}/{total_paginas}", font=f_pagina, fill=CINZA, anchor="ra")
    y += base._alt(f_titulo, 1.25)
    for linha in empresa:
        draw.text((MARGEM, y), linha, font=f_empresa, fill=CINZA_CLARO)
        y += base._alt(f_empresa, 1.3)
    y += 14
    draw.text((MARGEM, y), str(categoria or "").upper(), font=f_categoria, fill=TINTA)
    y += base._alt(f_categoria, 1.2)
    quantidade = f"{len(itens)} {'ITEM' if len(itens) == 1 else 'ITENS'}"
    draw.text((MARGEM, y), f"{quantidade} · GERADO EM {gerado_em}", font=f_info, fill=CINZA)
    y += base._alt(f_info, 1.4) + 18
    draw.rectangle((MARGEM, y, LARGURA - MARGEM, y + 2), fill=TINTA)
    y += 2 + 10

    largura_coluna = (LARGURA - 2 * MARGEM - GAP * (COLUNAS - 1)) // COLUNAS
    for indice, item in enumerate(desta):
        linha, coluna = divmod(indice, COLUNAS)
        x = MARGEM + coluna * (largura_coluna + GAP)
        topo = y + linha * ALTURA_ITEM
        _desenhar_item(tela, item, x, topo + 8, largura_coluna)
        if linha < linhas_itens - 1:
            draw.line((x, topo + ALTURA_ITEM - 1, x + largura_coluna, topo + ALTURA_ITEM - 1), fill=LINHA, width=1)

    saida = BytesIO()
    tela.save(saida, format="PNG", optimize=True)
    return saida.getvalue()


def foto_do_item(caminho_static: Path, foto_path: str | None) -> Path | None:
    """O arquivo da foto do item (foto_path guardado como "static/..." ou relativo à pasta static), se existir."""
    foto = str(foto_path or "").strip().lstrip("/")
    if foto.lower().startswith("static/"):
        foto = foto[len("static/"):]
    if not foto:
        return None
    caminho = Path(caminho_static) / foto
    return caminho if caminho.is_file() else None
