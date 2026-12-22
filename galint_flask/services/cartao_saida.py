"""Cartão da SAÍDA com os valores em reais (22/12/2026), desenhado por services/cartao_movimento.desenhar.

Pedido do usuário, depois de ver o painel da retirada assistida: "ela poderia se tornar a imagem de retirada? Tipo: No
local: Piscina está sendo usado 300 reais em materiais hoje! ... mesmo com multiplus usuários na saida e na imagem?".
Ele aprovou a imagem de teste com este desenho:
- cabeçalho branco com "SAÍDA DE MATERIAIS", a data e "POR <quem registrou>";
- um quadro por local, com a faixa "NO LOCAL <local>" e "R$ <valor> EM MATERIAIS HOJE" (services/valor_local.py: o
  material que saiu no dia, menos o devolvido, mais as ferramentas quebradas/perdidas; a ferramenta que sai não conta);
- dentro do local, cada colaborador com o avatar, o setor e o subtotal, e os itens em grade (4 colunas), cada um com a
  foto e o valor escrito em cima ("R$ 16,12" e a conta "2 × R$ 8,06");
- locais com até 2 itens vão lado a lado, dois por linha;
- rodapé com colaboradores, itens, ferramentas (à parte, porque voltam) e o TOTAL EM MATERIAIS.

Mantido do cartão antigo, por ordem do usuário: "não remova as nf e chave de acessos das imagens, ok?" (15/12/2026: as
NFs de entrada e a chave de acesso em todo item) e, de 15/12/2026, nada de saldo do estoque na saída.

"os valores coloca em uma cor que fique bem visivel" (22/12/2026): todo valor em reais vai numa etiqueta amarela com o
número escuro (na foto, no subtotal e no total); na faixa verde do local, o número em amarelo vivo.

A quantidade que entra na conta é a da unidade base (a do preço): `quantidade_base` quando o site/app manda; senão,
pelo texto ("1 ROLO = 40 METROS" → 40; "2 ROLOS" → 2 × 40; "50 CM" → 0,5; "3 UNIDADES" → 3).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..utils.time_service import TimeService
from . import cartao_movimento as base

logger = logging.getLogger(__name__)

ESCALA = 1.5  # a imagem de teste aprovada tinha 1080 px; 1,5× para o texto miúdo sair nítido no celular


def px(valor: float) -> int:
    return int(round(valor * ESCALA))


LARGURA = px(1080)
MARGEM = px(36)
GAP_DUPLA = px(18)
LARGURA_MEIA = (LARGURA - 2 * MARGEM - GAP_DUPLA) // 2
FOTO_ALTURA = px(190)

TEAL = (15, 118, 110)
AMBAR = (180, 83, 9)
TINTA = (15, 23, 42)
CINZA = (100, 116, 139)
FUNDO = (241, 245, 249)
BRANCO = (255, 255, 255)
LINHA = (226, 232, 240)
AMARELO = (250, 204, 21)  # etiqueta dos valores
AMARELO_VIVO = (253, 224, 71)  # valor na faixa verde do local
LARANJA = (251, 146, 60)  # etiqueta do valor da ferramenta (volta ao almoxarifado, fica fora do total)
PILULA = ((236, 254, 255), (21, 94, 117))
PILULA_FERRAMENTA = ((255, 251, 235), AMBAR)


@lru_cache(maxsize=64)
def _fonte(tamanho: float, peso: str = "regular") -> ImageFont.FreeTypeFont:
    nomes = {
        "black": ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "bold": ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "regular": ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"),
    }[peso]
    pasta = Path(os.environ.get("WINDIR") or "C:/Windows") / "Fonts"
    for nome in nomes:
        for caminho in (pasta / nome, Path(nome)):
            try:
                return ImageFont.truetype(str(caminho), px(tamanho))
            except OSError:
                continue
    return ImageFont.load_default(size=px(tamanho))


def _alt(fonte: ImageFont.FreeTypeFont, fator: float = 1.2) -> int:
    return int(round(fonte.size * fator))


def _reais(valor: float) -> str:
    texto = f"{float(valor or 0.0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _numero(valor: float) -> str:
    valor = float(valor or 0.0)
    if abs(valor - round(valor)) < 1e-9:
        return f"{int(round(valor)):,}".replace(",", ".")
    return f"{valor:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _plural(quantidade: int, singular: str, plural: str) -> str:
    return f"{quantidade} {singular if quantidade == 1 else plural}"


_NUMERO = re.compile(r"(\d+(?:[.,]\d+)?)")
_INICIO = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([^\s=]*)")


def _float(texto: str) -> float:
    return float(texto.replace(",", "."))


def quantidade_base(item: dict[str, Any]) -> float:
    """Quantidade na unidade do preço (a base do estoque)."""
    bruto = item.get("quantidade_base")
    if bruto not in (None, "") and not isinstance(bruto, bool):
        try:
            return max(0.0, float(bruto))
        except (TypeError, ValueError):
            pass
    texto = base._maiusculo(item.get("quantidade"))
    if "=" in texto:
        achado = _NUMERO.search(texto.split("=", 1)[1])
        if achado:
            return _float(achado.group(1))
    achado = _INICIO.match(texto)
    if not achado:
        return 0.0
    numero, palavra = _float(achado.group(1)), achado.group(2).lower()
    embalagem = str(item.get("embalagem") or "").lower()
    fator = float(item.get("fator") or 0.0)
    if palavra and embalagem and fator > 1 and (palavra.startswith(embalagem[:4]) or embalagem.startswith(palavra[:4])):
        return numero * fator
    if palavra in ("cm", "centímetro", "centímetros", "centimetro", "centimetros"):
        return numero / 100
    return numero


def _dia(quando: str) -> date:
    achado = re.search(r"(\d{2})/(\d{2})/(\d{4})", quando or "")
    if achado:
        try:
            return date(int(achado.group(3)), int(achado.group(2)), int(achado.group(1)))
        except ValueError:
            pass
    return TimeService.now_db().date()


# ---------------------------------------------------------------- dados


def _preparar_item(item: dict[str, Any]) -> dict[str, Any]:
    ferramenta = bool(item.get("ferramenta")) or "ferrament" in str(item.get("categoria") or "").lower()
    qtd_base = quantidade_base(item)
    preco = float(item.get("preco") or 0.0)
    nfs = ", ".join(str(numero).strip() for numero in (item.get("nfs") or []) if str(numero).strip())
    return {
        "nome": base._maiusculo(item.get("descricao") or item.get("codigo") or "ITEM"),
        "qtd": base._com_equivalente(base._maiusculo(item.get("quantidade")), item),
        "base": qtd_base,
        "preco": preco,
        "total": round(qtd_base * preco, 2) if preco > 0 and qtd_base > 0 else None,
        "ferramenta": ferramenta,
        "custodia": base._maiusculo(item.get("custodia")),
        "nfs": nfs,
        "chave": base._chave_legivel(item.get("chave_acesso")),
        "foto": item.get("foto") if isinstance(item.get("foto"), Path) else None,
    }


def _secoes(grupos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Um quadro por local (na ordem em que aparecem), com as pessoas daquele local dentro."""
    from .valor_local import chave_local

    secoes: dict[str, dict[str, Any]] = {}
    for grupo in grupos:
        chave = chave_local(grupo.get("local"))
        secao = secoes.setdefault(chave, {"chave": chave, "local": base._maiusculo(grupo.get("local")), "pessoas": []})
        itens = [_preparar_item(item) for item in grupo["itens"]]
        secao["pessoas"].append({"nome": grupo.get("pessoa") or "", "rosto": grupo.get("rosto"),
                                 "setor": grupo.get("setor") or "", "itens": itens,
                                 "materiais": sum(i["total"] or 0.0 for i in itens if not i["ferramenta"]),
                                 "ferramentas": sum(i["total"] or 0.0 for i in itens if i["ferramenta"])})
    for secao in secoes.values():
        secao["itens"] = [item for pessoa in secao["pessoas"] for item in pessoa["itens"]]
        secao["materiais"] = sum(pessoa["materiais"] for pessoa in secao["pessoas"])
    return list(secoes.values())


def _hoje(secoes: list[dict[str, Any]], dia: date, pendente: bool) -> dict[str, float]:
    """Gasto do dia em cada local. `pendente`: a lista ainda não foi registrada (o site compartilha antes de dar saída),
    então os materiais deste cartão entram na conta."""
    from .valor_local import valores_do_dia

    locais = [secao["chave"] for secao in secoes if secao["chave"]]
    if not locais:
        return {}
    try:
        valores = valores_do_dia(dia, locais=locais)
    except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o valor do dia
        logger.exception("Cartão da saída: valor do dia")
        return {}
    return {secao["chave"]: round(float(valores.get(secao["chave"], 0.0)) + (secao["materiais"] if pendente else 0.0), 2)
            for secao in secoes if secao["chave"]}


# ---------------------------------------------------------------- peças do desenho


@lru_cache(maxsize=32)
def _mascara(largura: int, altura: int, raio: int, oval: bool = False) -> Image.Image:
    grande = Image.new("L", (largura * 3, altura * 3), 0)
    desenho = ImageDraw.Draw(grande)
    if oval:
        desenho.ellipse((0, 0, largura * 3 - 1, altura * 3 - 1), fill=255)
    else:
        desenho.rounded_rectangle((0, 0, largura * 3 - 1, altura * 3 - 1), radius=raio * 3, fill=255)
    return grande.resize((largura, altura), Image.LANCZOS)


@lru_cache(maxsize=8)
def _degrade(largura: int, altura: int) -> Image.Image:
    """Sombra de baixo da foto (transparente → escuro), para a conta em branco ser lida em qualquer foto."""
    coluna = Image.new("L", (1, altura))
    for linha in range(altura):
        coluna.putpixel((0, linha), int(255 * 0.82 * min(1.0, linha / max(1, altura * 0.6))))
    camada = Image.new("RGBA", (largura, altura), TINTA + (0,))
    camada.putalpha(coluna.resize((largura, altura)))
    return camada


def _etiqueta(draw: ImageDraw.ImageDraw, x: int, y: int, texto: str, fonte, *, cor=AMARELO, tinta=TINTA,
              ancora_direita: bool = False, folga: tuple[float, float] = (10, 4)) -> tuple[int, int]:
    """Etiqueta de preço: fundo amarelo e número escuro. Devolve (largura, altura)."""
    fx, fy = px(folga[0]), px(folga[1])
    caixa = draw.textbbox((0, 0), texto, font=fonte, anchor="ls")
    largura = int(caixa[2] - caixa[0]) + 2 * fx
    subida = int(fonte.size * 0.78)
    descida = int(fonte.size * 0.12)
    altura = subida + descida + 2 * fy
    if ancora_direita:
        x -= largura
    draw.rounded_rectangle((x, y, x + largura, y + altura), radius=px(8), fill=cor)
    draw.text((x + fx, y + fy + subida), texto, font=fonte, fill=tinta, anchor="ls")
    return largura, altura


def _medidas_etiqueta(texto: str, fonte, folga: tuple[float, float] = (10, 4)) -> tuple[int, int]:
    rascunho = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    caixa = rascunho.textbbox((0, 0), texto, font=fonte, anchor="ls")
    return int(caixa[2] - caixa[0]) + 2 * px(folga[0]), int(fonte.size * 0.9) + 2 * px(folga[1])


def _colar_foto(cartao: Image.Image, caminho: Path | None, x: int, y: int, largura: int, altura: int) -> Image.Image:
    caixa = Image.new("RGBA", (largura, altura), BRANCO + (255,))
    if caminho is not None:
        try:
            with Image.open(caminho) as original:
                foto = ImageOps.exif_transpose(original).convert("RGBA")
                foto.thumbnail((largura, altura), Image.LANCZOS)
                caixa.alpha_composite(foto, ((largura - foto.width) // 2, (altura - foto.height) // 2))
        except Exception:  # noqa: BLE001 - foto ilegível: fica o quadro branco
            logger.exception("Cartão da saída: foto %s", caminho)
    return caixa


def _colar_rosto(cartao: Image.Image, caminho: Path | None, nome: str, x: int, y: int, lado: int) -> None:
    fundo = Image.new("RGBA", (lado, lado), (224, 242, 241, 255))
    colado = False
    if caminho is not None:
        try:
            with Image.open(caminho) as original:
                rosto = ImageOps.fit(ImageOps.exif_transpose(original).convert("RGBA"), (lado, lado), method=Image.LANCZOS)
            fundo.alpha_composite(rosto)
            colado = True
        except Exception:  # noqa: BLE001 - sem rosto: a inicial do nome
            logger.exception("Cartão da saída: rosto %s", caminho)
    if not colado:
        ImageDraw.Draw(fundo).text((lado // 2, lado // 2), (nome or "?")[:1], font=_fonte(26, "black"), fill=TEAL, anchor="mm")
    anel = px(3)
    ImageDraw.Draw(cartao).ellipse((x - anel, y - anel, x + lado + anel, y + lado + anel), fill=(204, 251, 241))
    cartao.paste(fundo.convert("RGB"), (x, y), _mascara(lado, lado, 0, oval=True))


def _linhas(draw, texto: str, fonte, largura: int, maximo: int) -> list[str]:
    return [linha for linha in base._quebrar(draw, texto, fonte, largura, maximo) if linha] if texto else []


# ---------------------------------------------------------------- card do item

FONTES_CARD = {
    "total": (24, "black"),
    "conta": (13, "bold"),
    "tag": (12, "bold"),
    "desc": (13.5, "bold"),
    "pilula": (13.5, "bold"),
    "extra": (11.5, "bold"),
    "rotulo_chave": (10.5, "bold"),
    "chave": (11.5, "regular"),
}


def _f(nome: str) -> ImageFont.FreeTypeFont:
    return _fonte(*FONTES_CARD[nome])


def _blocos_do_card(draw, item: dict[str, Any], largura: int) -> list[tuple[str, Any, tuple, int]]:
    """Linhas de texto embaixo da foto: (texto, fonte, cor, recuo antes). A pílula da quantidade é tratada à parte."""
    util = largura - 2 * px(10)
    blocos: list[tuple[str, Any, tuple, int]] = []
    if item["ferramenta"] and item["custodia"]:
        blocos.append((f"CUSTÓDIA {item['custodia']}", _f("extra"), AMBAR, px(6)))
    if item["nfs"]:
        for indice, linha in enumerate(_linhas(draw, f"NF {item['nfs']}", _f("extra"), util, 2)):
            blocos.append((linha, _f("extra"), CINZA, px(6) if indice == 0 else 0))
    if item["chave"]:
        blocos.append(("CHAVE DE ACESSO", _f("rotulo_chave"), CINZA, px(6)))
        for linha in _linhas(draw, item["chave"], _f("chave"), util, 3):
            blocos.append((linha, _f("chave"), TINTA, 0))
    return blocos


def _altura_card(draw, item: dict[str, Any], largura: int) -> int:
    util = largura - 2 * px(10)
    altura = px(8) + FOTO_ALTURA + px(8)
    altura += 2 * _alt(_f("desc"))
    linhas_pilula = _linhas(draw, item["qtd"], _f("pilula"), util - 2 * px(10), 2) or [""]
    altura += px(6) + len(linhas_pilula) * _alt(_f("pilula")) + 2 * px(4)
    for _texto, fonte, _cor, recuo in _blocos_do_card(draw, item, largura):
        altura += recuo + _alt(fonte, 1.25)
    return altura + px(10)


def _desenhar_card(cartao: Image.Image, item: dict[str, Any], x: int, y: int, largura: int, altura: int) -> None:
    draw = ImageDraw.Draw(cartao)
    draw.rounded_rectangle((x, y, x + largura, y + altura), radius=px(14), fill=BRANCO, outline=LINHA, width=max(1, px(1)))
    fx, fy = x + px(8), y + px(8)
    fl = largura - 2 * px(8)
    caixa = _colar_foto(cartao, item["foto"], fx, fy, fl, FOTO_ALTURA)
    if item["total"] is not None:
        sombra = px(84)
        caixa.alpha_composite(_degrade(fl, sombra), (0, FOTO_ALTURA - sombra))
    cartao.paste(caixa.convert("RGB"), (fx, fy), _mascara(fl, FOTO_ALTURA, px(10)))
    draw = ImageDraw.Draw(cartao)
    if item["total"] is not None:
        # "os valores coloca em uma cor que fique bem visivel": a etiqueta amarela com o número escuro.
        conta = f"{_numero(item['base'])} × {_reais(item['preco'])}"
        y_conta = fy + FOTO_ALTURA - px(8)
        draw.text((fx + px(10), y_conta), conta, font=_f("conta"), fill=BRANCO, anchor="ls")
        _, alt_et = _medidas_etiqueta(_reais(item["total"]), _f("total"), (9, 4))
        _etiqueta(draw, fx + px(8), y_conta - _alt(_f("conta"), 1.05) - alt_et, _reais(item["total"]), _f("total"),
                  cor=LARANJA if item["ferramenta"] else AMARELO, folga=(9, 4))
    if item["ferramenta"]:
        texto = "FERRAMENTA"
        largura_tag = int(draw.textlength(texto, font=_f("tag"))) + 2 * px(10)
        altura_tag = _alt(_f("tag")) + 2 * px(5)
        draw.rounded_rectangle((fx, fy, fx + largura_tag, fy + altura_tag), radius=px(10), fill=AMBAR,
                               corners=(True, False, True, False))
        draw.text((fx + px(10), fy + altura_tag // 2), texto, font=_f("tag"), fill=BRANCO, anchor="lm")

    util = largura - 2 * px(10)
    tx = x + px(10)
    ty = fy + FOTO_ALTURA + px(8)
    for linha in _linhas(draw, item["nome"], _f("desc"), util, 2):
        draw.text((tx, ty), linha, font=_f("desc"), fill=TINTA)
        ty += _alt(_f("desc"))
    ty = fy + FOTO_ALTURA + px(8) + 2 * _alt(_f("desc"))  # o nome reserva 2 linhas: as pílulas ficam alinhadas
    fundo, tinta = PILULA_FERRAMENTA if item["ferramenta"] else PILULA
    linhas_pilula = _linhas(draw, item["qtd"], _f("pilula"), util - 2 * px(10), 2) or [""]
    ty += px(6)
    largura_pilula = max(int(draw.textlength(linha, font=_f("pilula"))) for linha in linhas_pilula) + 2 * px(10)
    altura_pilula = len(linhas_pilula) * _alt(_f("pilula")) + 2 * px(4)
    if any(linhas_pilula):
        draw.rounded_rectangle((tx, ty, tx + largura_pilula, ty + altura_pilula), radius=px(8), fill=fundo)
        for indice, linha in enumerate(linhas_pilula):
            draw.text((tx + px(10), ty + px(4) + indice * _alt(_f("pilula"))), linha, font=_f("pilula"), fill=tinta)
    ty += altura_pilula
    for texto, fonte, cor, recuo in _blocos_do_card(draw, item, largura):
        ty += recuo
        draw.text((tx, ty), texto, font=fonte, fill=cor)
        ty += _alt(fonte, 1.25)


# ---------------------------------------------------------------- quadro do local


def _desenhar_secao(secao: dict[str, Any], largura: int, meia: bool, hoje: float | None) -> Image.Image:
    colunas = 2 if meia else 4
    pad = px(22)
    gap = px(12)
    largura_card = (largura - 2 * pad - gap * (colunas - 1)) // colunas
    rascunho = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    f_no_local = _fonte(12.5 if meia else 15, "bold")
    f_local = _fonte(20 if meia else 25, "black")
    f_hoje = _fonte(24 if meia else 28, "black")
    f_hoje_rotulo = _fonte(12.5 if meia else 15, "bold")
    tem_hoje = hoje is not None and bool(secao["chave"])
    largura_direita = 0
    if tem_hoje:
        largura_direita = max(int(rascunho.textlength(_reais(hoje), font=f_hoje)),
                              int(rascunho.textlength("EM MATERIAIS HOJE", font=f_hoje_rotulo)))
    linhas_local = _linhas(rascunho, secao["local"] or "SEM LOCAL", f_local,
                           largura - 2 * pad - (largura_direita + px(18) if tem_hoje else 0), 2)
    alt_esquerda = _alt(f_no_local) + len(linhas_local) * _alt(f_local, 1.1)
    alt_direita = (_alt(f_hoje) + _alt(f_hoje_rotulo)) if tem_hoje else 0
    alt_faixa = px(14) * 2 + max(alt_esquerda, alt_direita)

    f_nome = _fonte(22, "black")
    f_setor = _fonte(14, "bold")
    f_sub = _fonte(20, "black")
    avatar = px(58)
    blocos = []  # (pessoa, linhas de cards [(itens, altura)])
    altura = alt_faixa
    for pessoa in secao["pessoas"]:
        linhas_cards = []
        for inicio in range(0, len(pessoa["itens"]), colunas):
            fileira = pessoa["itens"][inicio:inicio + colunas]
            linhas_cards.append((fileira, max(_altura_card(rascunho, item, largura_card) for item in fileira)))
        alt_pessoa = (px(14) + avatar + px(4)) if pessoa["nome"] else 0
        altura += alt_pessoa + px(12) + sum(a for _, a in linhas_cards) + gap * (len(linhas_cards) - 1) + px(20)
        blocos.append((pessoa, linhas_cards, alt_pessoa))

    quadro = Image.new("RGB", (largura, altura), FUNDO)
    draw = ImageDraw.Draw(quadro)
    draw.rounded_rectangle((0, 0, largura - 1, altura - 1), radius=px(18), fill=BRANCO)
    draw.rounded_rectangle((0, 0, largura - 1, alt_faixa), radius=px(18), fill=TEAL, corners=(True, True, False, False))
    y = (alt_faixa - alt_esquerda) // 2
    draw.text((pad, y), "NO LOCAL", font=f_no_local, fill=(219, 234, 233))
    y += _alt(f_no_local)
    for linha in linhas_local:
        draw.text((pad, y), linha, font=f_local, fill=BRANCO)
        y += _alt(f_local, 1.1)
    if tem_hoje:
        y = (alt_faixa - alt_direita) // 2
        draw.text((largura - pad, y), _reais(hoje), font=f_hoje, fill=AMARELO_VIVO, anchor="ra")
        draw.text((largura - pad, y + _alt(f_hoje)), "EM MATERIAIS HOJE", font=f_hoje_rotulo, fill=(231, 243, 242), anchor="ra")

    y = alt_faixa
    for indice, (pessoa, linhas_cards, alt_pessoa) in enumerate(blocos):
        if indice:
            draw.line((pad, y, largura - pad, y), fill=LINHA, width=max(1, px(1.5)))
        if pessoa["nome"]:
            ay = y + px(14)
            _colar_rosto(quadro, pessoa["rosto"], pessoa["nome"], pad, ay, avatar)
            draw = ImageDraw.Draw(quadro)
            tx = pad + avatar + px(14)
            valor = pessoa["materiais"] if pessoa["materiais"] > 0 else None
            reserva = (_medidas_etiqueta(_reais(valor), f_sub, (9, 3))[0] + px(14)) if valor else 0
            nome = (_linhas(draw, pessoa["nome"], f_nome, largura - pad - tx - reserva, 1) or [""])[0]
            setor = (_linhas(draw, pessoa["setor"], f_setor, largura - pad - tx - reserva, 1) or [""])[0] if pessoa["setor"] else ""
            alt_texto = _alt(f_nome) + (px(2) + _alt(f_setor) if setor else 0)
            ty = ay + (avatar - alt_texto) // 2
            draw.text((tx, ty), nome, font=f_nome, fill=TINTA)
            if setor:
                draw.text((tx, ty + _alt(f_nome) + px(2)), setor, font=f_setor, fill=CINZA)
            if valor:
                _, alt_et = _medidas_etiqueta(_reais(valor), f_sub, (9, 3))
                _etiqueta(draw, largura - pad, ay + (avatar - alt_et) // 2, _reais(valor), f_sub, ancora_direita=True, folga=(9, 3))
        y += alt_pessoa + px(12)
        for fileira, alt_fileira in linhas_cards:
            for coluna, item in enumerate(fileira):
                _desenhar_card(quadro, item, pad + coluna * (largura_card + gap), y, largura_card, alt_fileira)
            y += alt_fileira + gap
        y += px(20) - gap
    return quadro


# ---------------------------------------------------------------- cartão inteiro


def desenhar(dados: dict[str, Any], grupos: list[dict[str, Any]]) -> bytes:
    """`grupos` já vêm de cartao_movimento (pessoa sem matrícula, rosto, setor e os itens com foto, NFs, chave, preço)."""
    secoes = _secoes(grupos)
    itens = [item for secao in secoes for item in secao["itens"]]
    quando = base._maiusculo(dados.get("quando")) or TimeService.now_local().strftime("%d/%m/%Y ÀS %H:%M")
    hoje = _hoje(secoes, _dia(quando), bool(dados.get("pendente")))

    pequena = [len(secao["itens"]) <= 2 for secao in secoes]
    fileiras: list[list[dict[str, Any]]] = []
    indice = 0
    while indice < len(secoes):
        if pequena[indice] and indice + 1 < len(secoes) and pequena[indice + 1]:
            fileiras.append([secoes[indice], secoes[indice + 1]])
            indice += 2
        else:
            fileiras.append([secoes[indice]])
            indice += 1
    estreito = len(secoes) == 1 and pequena[0]  # uma retirada rápida (1 ou 2 itens) não precisa da largura toda
    largura_canvas = (LARGURA_MEIA + 2 * MARGEM) if estreito else LARGURA
    util = largura_canvas - 2 * MARGEM

    quadros: list[list[Image.Image]] = []
    for fileira in fileiras:
        meia = len(fileira) == 2 or estreito
        largura_quadro = LARGURA_MEIA if meia else util
        quadros.append([_desenhar_secao(secao, largura_quadro, meia, hoje.get(secao["chave"]) if secao["chave"] else None)
                        for secao in fileira])

    materiais = [item for item in itens if not item["ferramenta"]]
    ferramentas = [item for item in itens if item["ferramenta"]]
    total_materiais = round(sum(item["total"] or 0.0 for item in materiais), 2)
    total_ferramentas = round(sum(item["total"] or 0.0 for item in ferramentas), 2)
    so_ferramentas = bool(ferramentas) and not materiais
    if so_ferramentas:
        titulo, cor_titulo = ("RETIRADA DE FERRAMENTA" if len(ferramentas) == 1 else "RETIRADA DE FERRAMENTAS"), AMBAR
    else:
        titulo, cor_titulo = "SAÍDA DE MATERIAIS", TEAL

    rascunho = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    # Cabeçalho: título à esquerda, data e "POR" à direita; sem espaço (cartão estreito), a data vai embaixo.
    f_titulo = _fonte(34, "black")
    f_quando = _fonte(17, "bold")
    quem = base._maiusculo(dados.get("registrado_por"))
    linhas_quando = [quando] + ([f"POR {quem}"] if quem else [])
    largura_titulo = int(rascunho.textlength(titulo, font=f_titulo))
    largura_quando = max(int(rascunho.textlength(linha, font=f_quando)) for linha in linhas_quando)
    empilhado = largura_titulo + largura_quando + px(24) > util
    if empilhado:
        tamanho = 34
        while largura_titulo > util and tamanho > 20:
            tamanho -= 1
            f_titulo = _fonte(tamanho, "black")
            largura_titulo = int(rascunho.textlength(titulo, font=f_titulo))
        linhas_quando = [" · ".join(linhas_quando)] if rascunho.textlength(" · ".join(linhas_quando), font=f_quando) <= util else linhas_quando
        alt_cabeca = px(26) * 2 + _alt(f_titulo) + px(4) + len(linhas_quando) * _alt(f_quando, 1.4)
    else:
        alt_cabeca = px(26) * 2 + max(_alt(f_titulo), len(linhas_quando) * _alt(f_quando, 1.4))

    # Rodapé: contagem e ferramentas à esquerda, o total à direita (embaixo, se não couber ao lado).
    f_contagem = _fonte(17, "bold")
    f_ferr = _fonte(15, "bold")
    f_total_rotulo = _fonte(16, "bold")
    f_total = _fonte(40, "black")
    pessoas = {pessoa["nome"] for secao in secoes for pessoa in secao["pessoas"] if pessoa["nome"]}
    partes = ([_plural(len(pessoas), "COLABORADOR", "COLABORADORES")] if pessoas else [])
    partes.append(_plural(len(itens), "ITEM", "ITENS") if not so_ferramentas else _plural(len(ferramentas), "FERRAMENTA", "FERRAMENTAS"))
    contagem = " · ".join(partes)
    texto_ferr = "" if so_ferramentas or not ferramentas else (
        _plural(len(ferramentas), "FERRAMENTA", "FERRAMENTAS") + (f" · {_reais(total_ferramentas)}" if total_ferramentas else ""))
    rotulo_total = "EM FERRAMENTAS" if so_ferramentas else "TOTAL EM MATERIAIS"
    valor_total = _reais(total_ferramentas if so_ferramentas else total_materiais)
    largura_et_total, alt_et_total = _medidas_etiqueta(valor_total, f_total, (14, 6))
    largura_esq = max(int(rascunho.textlength(contagem, font=f_contagem)),
                      (int(rascunho.textlength(texto_ferr, font=f_ferr)) + 2 * px(10)) if texto_ferr else 0)
    largura_dir = max(largura_et_total, int(rascunho.textlength(rotulo_total, font=f_total_rotulo)))
    pe_empilhado = largura_esq + largura_dir + px(18) > util - 2 * px(24)
    alt_esq = _alt(f_contagem, 1.5) + ((_alt(f_ferr) + 2 * px(4) + px(4)) if texto_ferr else 0)
    alt_dir = _alt(f_total_rotulo) + px(4) + alt_et_total
    alt_pe = px(20) * 2 + ((alt_esq + px(14) + alt_dir) if pe_empilhado else max(alt_esq, alt_dir))

    corpo = sum(max(q.height for q in fileira) + px(22) for fileira in quadros)
    altura = alt_cabeca + corpo + px(22) + alt_pe + px(26)
    cartao = Image.new("RGB", (largura_canvas, altura), FUNDO)
    draw = ImageDraw.Draw(cartao)

    draw.rectangle((0, 0, largura_canvas, alt_cabeca), fill=BRANCO)
    draw.line((0, alt_cabeca, largura_canvas, alt_cabeca), fill=LINHA, width=max(1, px(1)))
    if empilhado:
        y = px(26)
        draw.text((MARGEM, y), titulo, font=f_titulo, fill=cor_titulo)
        y += _alt(f_titulo) + px(4)
        for linha in linhas_quando:
            draw.text((MARGEM, y), linha, font=f_quando, fill=CINZA)
            y += _alt(f_quando, 1.4)
    else:
        draw.text((MARGEM, alt_cabeca // 2), titulo, font=f_titulo, fill=cor_titulo, anchor="lm")
        y = (alt_cabeca - len(linhas_quando) * _alt(f_quando, 1.4)) // 2
        for linha in linhas_quando:
            draw.text((largura_canvas - MARGEM, y), linha, font=f_quando, fill=CINZA, anchor="ra")
            y += _alt(f_quando, 1.4)

    y = alt_cabeca + px(22)
    for fileira in quadros:
        x = MARGEM
        for quadro in fileira:
            cartao.paste(quadro, (x, y))
            x += quadro.width + GAP_DUPLA
        y += max(q.height for q in fileira) + px(22)

    draw.rounded_rectangle((MARGEM, y, largura_canvas - MARGEM, y + alt_pe), radius=px(18), fill=BRANCO)
    px_esq = MARGEM + px(24)
    topo = y + px(20)
    ye = topo if pe_empilhado else topo + (max(alt_esq, alt_dir) - alt_esq) // 2
    draw.text((px_esq, ye), contagem, font=f_contagem, fill=CINZA)
    if texto_ferr:
        ye += _alt(f_contagem, 1.5) + px(4)
        largura_pill = int(draw.textlength(texto_ferr, font=f_ferr)) + 2 * px(10)
        draw.rounded_rectangle((px_esq, ye, px_esq + largura_pill, ye + _alt(f_ferr) + 2 * px(4)), radius=px(8), fill=PILULA_FERRAMENTA[0])
        draw.text((px_esq + px(10), ye + px(4)), texto_ferr, font=f_ferr, fill=AMBAR)
    if pe_empilhado:
        yd = topo + alt_esq + px(14)
        draw.text((px_esq, yd), rotulo_total, font=f_total_rotulo, fill=CINZA)
        _etiqueta(draw, px_esq, yd + _alt(f_total_rotulo) + px(4), valor_total, f_total,
                  cor=LARANJA if so_ferramentas else AMARELO, folga=(14, 6))
    else:
        direita = largura_canvas - MARGEM - px(24)
        yd = topo + (max(alt_esq, alt_dir) - alt_dir) // 2
        draw.text((direita, yd), rotulo_total, font=f_total_rotulo, fill=CINZA, anchor="ra")
        _etiqueta(draw, direita, yd + _alt(f_total_rotulo) + px(4), valor_total, f_total, ancora_direita=True,
                  cor=LARANJA if so_ferramentas else AMARELO, folga=(14, 6))

    saida = BytesIO()
    cartao.save(saida, "PNG", optimize=True)
    return saida.getvalue()
