"""Cartão em imagem da RETIRADA e da DEVOLUÇÃO num padrão só (22/12/2026), desenhado por cartao_movimento.desenhar.

Pedido do usuário, com o print do cartão antigo, do cartão da retirada assistida e de uma devolução: "preciso que as
imagens geradas pelo retirada assistida sejam iguais á todas. o que quero que coloque em todas as imagem de retiradas e
devoluções são os valores ... vamos ter um padrão de imagem unica. e todas as devoluções coloca o calculo da quantidade
retirada e devolvida. tipo: foi retirado 16 arruelas, usada 10 e devolvido 6 ao estoque.. pode usar o mesmo visual da
imagem de retirada assistida mais a formatação e organização das informações como as outras imagens de retirada, só que
com os valores"; e "os avatares tem que aparecerem nas imagens, não esqueça".

O desenho:
- cabeçalho branco: o título na cor do movimento (SAÍDA DE MATERIAIS verde-azulado, RETIRADA DE FERRAMENTA âmbar,
  DEVOLUÇÃO verde), a data e "POR <quem registrou>";
- um quadro por local, com a faixa "NO LOCAL <local>" e "R$ <valor> EM MATERIAIS HOJE" (services/valor_local.py). Na
  devolução, o local é o da retirada de onde o material veio;
- em cada quadro, cada colaborador como nas imagens antigas: o avatar grande (foto ou o avatar do setor), o setor em cima
  e o nome; ao lado, o valor dele;
- os itens em linhas, como nas imagens antigas: a foto à esquerda; o nome, a quantidade (com o equivalente "2 PACOTES =
  200 UNIDADES"), código e marca, custódia, NFs e chave de acesso; o valor numa etiqueta amarela com a conta
  "2 × R$ 29,00" ("os valores coloca em uma cor que fique bem visivel");
- na devolução ("em devolução, não tem que aparecer o valor total em estoque e sim o valor retirado. e abaixo colocar
  a quantidade devolvida e que sobrará a que foi usada", 22/12/2026): a etiqueta é o valor RETIRADO, a quantidade é
  "RETIRADO 16 UNIDADES" e embaixo vêm DEVOLVIDO e USADO, cada um com o valor (material:
  InventoryService.conta_da_devolucao); ferramenta: RETIRADA, com DEVOLVIDA e EM USO (custodia_ferramentas.carregar);
- rodapé: colaboradores e itens, e o total (saída: TOTAL EM MATERIAIS, com as ferramentas à parte porque voltam;
  devolução: RETIRADO, com DEVOLVIDO e USADO ao lado).

Mantido das ordens anteriores: NFs e chave de acesso em todo item ("não remova as nf e chave de acessos das imagens,
ok?"). Saldo do estoque em nenhum cartão: saiu da saída em 15/12/2026 ("nas imagens de saída de material não coloca o
saldo") e da devolução em 22/12/2026 (pedido acima).

A quantidade da conta da saída é a da unidade base (a do preço): `quantidade_base` quando o site/app manda; senão, pelo
texto ("1 ROLO = 40 METROS" → 40; "2 ROLOS" → 2 × 40; "50 CM" → 0,5; "3 UNIDADES" → 3).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..utils.time_service import TimeService
from . import cartao_movimento as base

logger = logging.getLogger(__name__)

LARGURA = 1080
MARGEM = 32
GAP_COLUNAS = 28
COLUNA = LARGURA - 2 * MARGEM  # largura de cada quadro de local
PAD = 26  # margem dentro do quadro
AVATAR = 132
FOTO = 168  # até MAX_FOTOS itens no cartão
FOTO_LISTA = 124  # acima disso a foto encolhe, para a imagem não ficar comprida demais
MAX_FOTOS = 4
LIMITE_2_COLUNAS = 2600  # altura estimada acima da qual os quadros vão para 2 colunas (o WhatsApp encolhe menos)

TEAL = (15, 118, 110)
AMBAR = (180, 83, 9)
VERDE = (21, 128, 61)
TINTA = (15, 23, 42)
CINZA = (100, 116, 139)
FUNDO = (241, 245, 249)
BRANCO = (255, 255, 255)
LINHA = (226, 232, 240)
AMARELO = (250, 204, 21)  # etiqueta dos valores
AMARELO_VIVO = (253, 224, 71)  # valor na faixa colorida do local
LARANJA = (251, 146, 60)  # etiqueta do valor da ferramenta (volta ao almoxarifado)
CHIP = (241, 245, 249)
CHIP_DEVOLVIDO = ((220, 252, 231), (134, 239, 172))  # fundo e borda do "DEVOLVIDO"
CHIP_USADO = ((254, 243, 199), (252, 211, 77))  # fundo e borda do "USADO" e do "EM USO"


@lru_cache(maxsize=96)
def _fonte(tamanho: int, peso: str = "regular") -> ImageFont.FreeTypeFont:
    nomes = {
        "black": ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "bold": ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "regular": ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"),
    }[peso]
    pasta = Path(os.environ.get("WINDIR") or "C:/Windows") / "Fonts"
    for nome in nomes:
        for caminho in (pasta / nome, Path(nome)):
            try:
                return ImageFont.truetype(str(caminho), int(tamanho))
            except OSError:
                continue
    return ImageFont.load_default(size=int(tamanho))


def _alt(fonte: ImageFont.FreeTypeFont, fator: float = 1.22) -> int:
    return int(round(fonte.size * fator))


def _reais(valor: float) -> str:
    texto = f"{float(valor or 0.0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _reais_unitario(valor: float) -> str:
    """Preço de uma unidade na conta "24 × R$ 0,0339" (23/12/2026).

    Com duas casas, a BUCHA 6 (pacote de 1.000 a R$ 33,90) saía "24 × R$ 0,03" ao lado de R$ 0,81, uma conta que não
    fecha. Abaixo de R$ 1,00 o preço vai com até quatro casas, sem zeros sobrando (R$ 0,061; R$ 0,0638; R$ 0,10).
    """
    valor = float(valor or 0.0)
    if not 0 < valor < 1:
        return _reais(valor)
    texto = f"{valor:.4f}".rstrip("0")
    if len(texto.split(".")[1]) < 2:
        texto = f"{valor:.2f}"
    return f"R$ {texto.replace('.', ',')}"


def _numero(valor: float) -> str:
    valor = float(valor or 0.0)
    if abs(valor - round(valor)) < 1e-9:
        return f"{int(round(valor)):,}".replace(",", ".")
    return f"{valor:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _plural(quantidade: int, singular: str, plural: str) -> str:
    return f"{quantidade} {singular if quantidade == 1 else plural}"


_UNIDADES = {
    "unidade": ("UNIDADE", "UNIDADES"),
    "metro": ("METRO", "METROS"),
    "litro": ("LITRO", "LITROS"),
    "quilo": ("QUILO", "QUILOS"),
    "kg": ("KG", "KG"),
    "par": ("PAR", "PARES"),
}


def _com_unidade(quantidade: float, unidade: str) -> str:
    singular, plural = _UNIDADES.get(str(unidade or "unidade").strip().lower(), (str(unidade or "").upper(),) * 2)
    return f"{_numero(quantidade)} {singular if abs(float(quantidade) - 1) < 1e-9 else plural}".strip()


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


def _momento(quando: str) -> datetime:
    """"22/12/2026 ÀS 13:29" → 22/12/2026 13:29. Sem hora, o fim do dia; sem data, agora."""
    achado = re.search(r"(\d{2})/(\d{2})/(\d{4})", quando or "")
    if not achado:
        return TimeService.now_db()
    try:
        dia = date(int(achado.group(3)), int(achado.group(2)), int(achado.group(1)))
    except ValueError:
        return TimeService.now_db()
    hora = re.search(r"(\d{1,2}):(\d{2})", (quando or "")[achado.end():])
    if not hora:
        return datetime.combine(dia, time.max)
    try:
        return datetime.combine(dia, time(int(hora.group(1)), int(hora.group(2))))
    except ValueError:
        return datetime.combine(dia, time.max)


# ---------------------------------------------------------------- conta da devolução


def _conta_material(codigo: str, matricula: str, ate: datetime) -> dict[str, Any] | None:
    """A devolução deste item (a última até `ate`, no mesmo dia, de preferência da pessoa do cartão) e a conta dela."""
    from ..models import InventarioEvento
    from .inventory import inventory_service

    inicio = datetime.combine(ate.date(), time.min)
    eventos = (
        InventarioEvento.query
        .filter(InventarioEvento.codigo_item == codigo, InventarioEvento.tipo == "devolucao_material",
                InventarioEvento.data_evento >= inicio, InventarioEvento.data_evento <= ate)
        .order_by(InventarioEvento.data_evento.desc(), InventarioEvento.id_evento.desc())
        .limit(30)
        .all()
    )
    if not eventos:
        return None
    if matricula:
        # A pessoa do cartão pode ser quem retirou (a matrícula do evento) ou quem devolveu (na descrição).
        dela = [e for e in eventos if str(e.matricula or "").strip() == matricula or matricula in str(e.descricao or "")]
        eventos = dela or eventos
    return inventory_service.conta_da_devolucao(evento=eventos[0])


def _conta_ferramenta(codigo: str, matricula: str, ate: datetime) -> dict[str, Any] | None:
    """Ferramenta: as retiradas dela que fecharam (devolvida ou reparo) até `ate`, no mesmo dia, e as que seguem em uso."""
    if not matricula:
        return None
    from . import custodia_ferramentas

    inicio = datetime.combine(ate.date(), time.min)
    dela = [c for c in custodia_ferramentas.carregar(matricula=matricula) if c.codigo == codigo]
    fechadas = [c for c in dela if c.situacao in ("devolvida", "reparo") and c.desfecho_em and inicio <= c.desfecho_em <= ate]
    if not fechadas:
        return None
    ultima = max(c.desfecho_em for c in fechadas)
    agora = [c for c in fechadas if ultima - c.desfecho_em <= timedelta(minutes=2)]
    devolvida = sum(float(c.quantidade or 0) for c in agora)
    return {
        "unidade": "unidade",
        "retirado": devolvida,
        "devolvido": devolvida,
        "em_uso": sum(float(c.quantidade or 0) for c in dela if c.em_posse),
        "local": next((c.local for c in agora if c.local), ""),
    }


# ---------------------------------------------------------------- dados


def _preparar_item(item: dict[str, Any], tipo: str, matricula: str, ate: datetime) -> dict[str, Any]:
    ferramenta = bool(item.get("ferramenta")) or "ferrament" in str(item.get("categoria") or "").lower()
    preco = float(item.get("preco") or 0.0)
    qtd_base = quantidade_base(item)
    nfs = ", ".join(str(numero).strip() for numero in (item.get("nfs") or []) if str(numero).strip())
    meta = " · ".join(p for p in (base._maiusculo(item.get("codigo")), base._maiusculo(item.get("marca"))) if p)
    preparado = {
        "nome": base._maiusculo(item.get("descricao") or item.get("codigo") or "ITEM"),
        "qtd": base._com_equivalente(base._maiusculo(item.get("quantidade")), item),
        "base": qtd_base,
        "preco": preco,
        "ferramenta": ferramenta,
        "custodia": base._maiusculo(item.get("custodia")),
        "detalhe": base._maiusculo(item.get("detalhe")),
        "meta": meta,
        "nfs": nfs,
        "chave": base._chave_legivel(item.get("chave_acesso")),
        "foto": item.get("foto") if isinstance(item.get("foto"), Path) else None,
        "partes": [],
        "local": "",
        "usado": 0.0,  # valor do que foi usado (devolução)
        "devolvido": 0.0,  # valor do que voltou (devolução)
    }
    if tipo == "devolucao":
        codigo = str(item.get("codigo") or "").strip()
        conta = None
        if codigo:
            try:
                conta = (_conta_ferramenta if ferramenta else _conta_material)(codigo, matricula, ate)
            except Exception:  # noqa: BLE001 - o cartão sai mesmo sem a conta
                logger.exception("Cartão da devolução: conta de %s", codigo)
        def valor(quantidade: float) -> float:
            return round(float(quantidade) * preco, 2) if preco > 0 else 0.0

        if conta:
            unidade = conta.get("unidade") or "unidade"
            preparado["local"] = conta.get("local") or ""

            def parte(rotulo: str, quantidade: float, estilo: str) -> dict[str, Any]:
                return {"rotulo": rotulo, "qtd": _com_unidade(quantidade, unidade),
                        "valor": valor(quantidade) if preco > 0 else None, "estilo": estilo}

            # O valor do cartão é o do que foi RETIRADO; embaixo, o que voltou e o que ficou (usado ou em uso).
            if ferramenta:
                preparado["qtd"] = f"RETIRADA {_com_unidade(conta['retirado'], unidade)}"
                partes = [parte("DEVOLVIDA", conta["devolvido"], "devolvido")]
                if conta.get("em_uso"):
                    partes.append(parte("EM USO", conta["em_uso"], "usado"))
            else:
                preparado["qtd"] = f"RETIRADO {_com_unidade(conta['retirado'], unidade)}"
                partes = [parte("DEVOLVIDO", conta["devolvido"], "devolvido"), parte("USADO", conta["usado"], "usado")]
                preparado["usado"] = valor(conta["usado"])
            preparado["partes"] = partes
            preparado["devolvido"] = valor(conta["devolvido"])
            qtd_base = float(conta["retirado"])
            preparado["base"] = qtd_base
        else:
            # Devolução sem a retirada de origem (anterior à regra de 08/12, ou custódia sem o fechamento): só o que
            # voltou, dito como devolvido.
            preparado["qtd"] = f"DEVOLVIDO {preparado['qtd']}".strip()
            preparado["devolvido"] = valor(qtd_base)
    preparado["total"] = round(qtd_base * preco, 2) if preco > 0 and qtd_base > 0 else None
    return preparado


def _secoes(grupos: list[dict[str, Any]], tipo: str, ate: datetime) -> list[dict[str, Any]]:
    """Um quadro por local (na ordem em que aparecem), com as pessoas daquele local dentro. Na devolução, o local de
    cada item é o da retirada de onde ele veio."""
    from .valor_local import chave_local

    secoes: dict[str, dict[str, Any]] = {}
    for grupo in grupos:
        for item in grupo["itens"]:
            preparado = _preparar_item(item, tipo, str(grupo.get("matricula") or ""), ate)
            local = preparado["local"] or grupo.get("local") or ""
            chave = chave_local(local)
            secao = secoes.setdefault(chave, {"chave": chave, "local": base._maiusculo(local), "pessoas": []})
            pessoa = next((p for p in secao["pessoas"] if p["grupo"] is grupo), None)
            if pessoa is None:
                pessoa = {"grupo": grupo, "nome": grupo.get("pessoa") or "", "rosto": grupo.get("rosto"),
                          "setor": grupo.get("setor") or "", "itens": []}
                secao["pessoas"].append(pessoa)
            pessoa["itens"].append(preparado)
    for secao in secoes.values():
        for pessoa in secao["pessoas"]:
            materiais = sum(i["total"] or 0.0 for i in pessoa["itens"] if not i["ferramenta"])
            ferramentas = sum(i["total"] or 0.0 for i in pessoa["itens"] if i["ferramenta"])
            if tipo == "devolucao":
                pessoa["valor"], pessoa["cor_valor"] = materiais + ferramentas, AMARELO
            elif materiais > 0 or not ferramentas:
                pessoa["valor"], pessoa["cor_valor"] = materiais, AMARELO
            else:
                pessoa["valor"], pessoa["cor_valor"] = ferramentas, LARANJA
        secao["itens"] = [item for pessoa in secao["pessoas"] for item in pessoa["itens"]]
        secao["materiais"] = sum(i["total"] or 0.0 for i in secao["itens"] if not i["ferramenta"])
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
        logger.exception("Cartão: valor do dia")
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


def _medidas_etiqueta(texto: str, fonte, folga: tuple[int, int] = (12, 6)) -> tuple[int, int]:
    rascunho = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    caixa = rascunho.textbbox((0, 0), texto, font=fonte, anchor="ls")
    return int(caixa[2] - caixa[0]) + 2 * folga[0], int(fonte.size * 0.9) + 2 * folga[1]


def _etiqueta(draw: ImageDraw.ImageDraw, x: int, y: int, texto: str, fonte, *, cor=AMARELO, tinta=TINTA,
              ancora_direita: bool = False, folga: tuple[int, int] = (12, 6)) -> tuple[int, int]:
    """Etiqueta de preço: fundo amarelo e número escuro. Devolve (largura, altura)."""
    largura, altura = _medidas_etiqueta(texto, fonte, folga)
    if ancora_direita:
        x -= largura
    draw.rounded_rectangle((x, y, x + largura, y + altura), radius=10, fill=cor)
    draw.text((x + folga[0], y + folga[1] + int(fonte.size * 0.78)), texto, font=fonte, fill=tinta, anchor="ls")
    return largura, altura


def _colar_foto(tela: Image.Image, caminho: Path | None, x: int, y: int, lado: int) -> None:
    caixa = Image.new("RGB", (lado, lado), (248, 250, 252))
    if caminho is not None:
        try:
            with Image.open(caminho) as original:
                foto = ImageOps.exif_transpose(original).convert("RGBA")
                foto.thumbnail((lado - 10, lado - 10), Image.LANCZOS)
                fundo = Image.new("RGBA", (lado, lado), (255, 255, 255, 255))
                fundo.alpha_composite(foto, ((lado - foto.width) // 2, (lado - foto.height) // 2))
                caixa = fundo.convert("RGB")
        except Exception:  # noqa: BLE001 - foto ilegível: fica a caixa vazia
            logger.exception("Cartão: foto %s", caminho)
    tela.paste(caixa, (x, y), _mascara(lado, lado, 16))
    ImageDraw.Draw(tela).rounded_rectangle((x, y, x + lado, y + lado), radius=16, outline=LINHA, width=3)


def _colar_rosto(tela: Image.Image, caminho: Path | None, nome: str, x: int, y: int, lado: int, cor) -> None:
    """O avatar grande do colaborador, como nas imagens antigas: foto ou avatar do setor; sem cadastro, a inicial."""
    if caminho is not None and base._colar_rosto(tela, caminho, x, y, cor, lado):
        return
    fundo = Image.new("RGB", (lado, lado), tuple(int(c * 0.14 + 255 * 0.86) for c in cor))
    ImageDraw.Draw(fundo).text((lado // 2, lado // 2), (nome or "?")[:1], font=_fonte(int(lado * 0.42), "black"), fill=cor, anchor="mm")
    tela.paste(fundo, (x, y), _mascara(lado, lado, 0, oval=True))
    ImageDraw.Draw(tela).ellipse((x - 2, y - 2, x + lado + 1, y + lado + 1), outline=cor, width=4)


def _linhas(draw, texto: str, fonte, largura: int, maximo: int) -> list[str]:
    return [linha for linha in base._quebrar(draw, texto, fonte, largura, maximo) if linha] if texto else []


def _cabe(draw, texto: str, peso: str, tamanho: int, largura: int, minimo: int = 14) -> ImageFont.FreeTypeFont:
    """A maior fonte (até `tamanho`) em que o texto cabe na largura."""
    fonte = _fonte(tamanho, peso)
    while tamanho > minimo and draw.textlength(texto, font=fonte) > largura:
        tamanho -= 1
        fonte = _fonte(tamanho, peso)
    return fonte


# ---------------------------------------------------------------- uma linha de item


def _fontes_item(grande: bool) -> dict[str, ImageFont.FreeTypeFont]:
    return {
        "nome": _fonte(31 if grande else 27, "bold"),
        "qtd": _fonte(30 if grande else 26, "black"),
        "meta": _fonte(22 if grande else 20),
        "extra": _fonte(22 if grande else 20, "bold"),
        "valor": _fonte(36 if grande else 31, "black"),
        "conta": _fonte(21 if grande else 19, "bold"),
        "tag": _fonte(17, "black"),
        "chip_rotulo": _fonte(17, "bold"),
        "chip_valor": _fonte(19, "black"),
    }


def _desenhar_chips(tela: Image.Image, partes: list[dict[str, Any]], x: int, y: int, largura: int, f) -> int:
    """DEVOLVIDO · USADO (ou DEVOLVIDA · EM USO): um quadradinho por parte, com a quantidade e o valor. Devolve o y
    de baixo."""
    draw = ImageDraw.Draw(tela)
    gap = 10
    n = len(partes)
    w = (largura - gap * (n - 1)) // n
    f_qtd = min((_cabe(draw, p["qtd"], "black", 25, w - 20) for p in partes), key=lambda fonte: fonte.size)
    tem_valor = any(p["valor"] is not None for p in partes)
    alt_valor = _medidas_etiqueta("R$ 0", f["chip_valor"], (8, 3))[1] if tem_valor else 0
    altura = 10 + _alt(f["chip_rotulo"]) + _alt(f_qtd, 1.15) + (alt_valor + 6 if tem_valor else 0) + 10
    for indice, p in enumerate(partes):
        cx = x + indice * (w + gap)
        fundo, borda = {"devolvido": CHIP_DEVOLVIDO, "usado": CHIP_USADO}.get(p["estilo"], (CHIP, LINHA))
        draw.rounded_rectangle((cx, y, cx + w, y + altura), radius=12, fill=fundo, outline=borda, width=2)
        ty = y + 10
        cor_rotulo = {"devolvido": VERDE, "usado": (146, 64, 14)}.get(p["estilo"], CINZA)
        draw.text((cx + 10, ty), p["rotulo"], font=f["chip_rotulo"], fill=cor_rotulo)
        ty += _alt(f["chip_rotulo"])
        draw.text((cx + 10, ty), p["qtd"], font=f_qtd, fill=TINTA)
        ty += _alt(f_qtd, 1.15)
        if p["valor"] is not None:
            _etiqueta(draw, cx + 10, ty + 2, _reais(p["valor"]), f["chip_valor"], folga=(8, 3))
    return y + altura


def _desenhar_item(tela: Image.Image, item: dict[str, Any], x0: int, y0: int, largura: int, grande: bool,
                   cor_qtd) -> int:
    """Uma linha de item (foto à esquerda, textos e valor à direita). Devolve o y de baixo."""
    draw = ImageDraw.Draw(tela)
    f = _fontes_item(grande)
    lado = FOTO if grande else FOTO_LISTA
    _colar_foto(tela, item["foto"], x0, y0, lado)
    draw = ImageDraw.Draw(tela)
    if item["ferramenta"]:
        largura_tag = int(draw.textlength("FERRAMENTA", font=f["tag"])) + 16
        draw.rounded_rectangle((x0, y0, x0 + largura_tag, y0 + _alt(f["tag"]) + 10), radius=10, fill=AMBAR,
                               corners=(True, False, True, False))
        draw.text((x0 + 8, y0 + 5), "FERRAMENTA", font=f["tag"], fill=BRANCO)

    # Valor à direita: a etiqueta amarela (laranja na ferramenta) e a conta embaixo.
    reserva = 0
    alt_valor = 0
    if item["total"] is not None:
        texto_valor = _reais(item["total"])
        conta = f"{_numero(item['base'])} × {_reais_unitario(item['preco'])}"
        largura_et, altura_et = _medidas_etiqueta(texto_valor, f["valor"])
        largura_conta = int(draw.textlength(conta, font=f["conta"]))
        reserva = max(largura_et, largura_conta) + 18
        direita = x0 + largura
        _etiqueta(draw, direita, y0, texto_valor, f["valor"], cor=LARANJA if item["ferramenta"] else AMARELO,
                  ancora_direita=True)
        draw.text((direita, y0 + altura_et + 6), conta, font=f["conta"], fill=CINZA, anchor="ra")
        alt_valor = altura_et + 6 + _alt(f["conta"])

    tx = x0 + lado + 22
    estreito = largura - (lado + 22) - reserva
    cheio = largura - (lado + 22)
    y = y0

    def util() -> int:
        return cheio if y >= y0 + alt_valor + 4 else estreito

    for linha in _linhas(draw, item["nome"], f["nome"], estreito, 3 if grande else 2):
        draw.text((tx, y), linha, font=f["nome"], fill=TINTA)
        y += _alt(f["nome"], 1.2)
    if item["qtd"]:
        for linha in _linhas(draw, item["qtd"], f["qtd"], util(), 2):
            draw.text((tx, y + 2), linha, font=f["qtd"], fill=cor_qtd)
            y += _alt(f["qtd"], 1.25)
    if item["detalhe"]:
        for linha in _linhas(draw, item["detalhe"], f["extra"], util(), 2):
            draw.text((tx, y + 2), linha, font=f["extra"], fill=CINZA)
            y += _alt(f["extra"], 1.3)
    if item["partes"]:
        y = max(y + 6, y0 + alt_valor + 8)
        y = _desenhar_chips(tela, item["partes"], tx, y, cheio, f) + 4
        draw = ImageDraw.Draw(tela)
    textos = [
        (item["meta"], f["meta"], CINZA),
        (f"CUSTÓDIA {item['custodia']}" if item["ferramenta"] and item["custodia"] else "", f["extra"], AMBAR),
        (f"NFS: {item['nfs']}" if item["nfs"] else "", f["meta"], CINZA),
        (f"CHAVE DE ACESSO: {item['chave']}" if item["chave"] else "", f["meta"], CINZA),
    ]
    for texto, fonte, cor in textos:
        if not texto:
            continue
        for linha in _linhas(draw, texto, fonte, util(), 2):
            draw.text((tx, y + 4), linha, font=fonte, fill=cor)
            y += _alt(fonte, 1.3)
    return max(y, y0 + lado, y0 + alt_valor)


# ---------------------------------------------------------------- quadro do local


def _desenhar_quadro(secao: dict[str, Any], largura: int, grande: bool, cor, cor_qtd, hoje: float | None,
                     rotulo_valor: str = "EM MATERIAIS HOJE", cor_ferramenta=AMBAR) -> Image.Image:
    """Um quadro: a faixa colorida (rótulo pequeno, o título e o valor à direita) e as pessoas com os itens. Na
    retirada e na devolução a faixa é "NO LOCAL <local>" e "R$ X EM MATERIAIS HOJE"; na custódia diária, o título da
    seção ("NÃO DEVOLVIDAS") e "R$ X EM FERRAMENTAS"."""
    lado = FOTO if grande else FOTO_LISTA
    estimativa = 260 + sum(AVATAR + 80 + len(p["itens"]) * (lado + 520) for p in secao["pessoas"])
    tela = Image.new("RGB", (largura, estimativa), BRANCO)
    draw = ImageDraw.Draw(tela)
    util = largura - 2 * PAD

    # Faixa colorida: "NO LOCAL <local>" e o gasto do dia no local.
    y = 0
    if secao["local"]:
        f_no_local = _fonte(19, "bold")
        f_local = _fonte(34, "black")
        f_hoje = _fonte(40, "black")
        f_hoje_rotulo = _fonte(19, "bold")
        tem_hoje = hoje is not None
        rotulo_pequeno = secao.get("rotulo", "NO LOCAL")
        largura_direita = max(int(draw.textlength(_reais(hoje), font=f_hoje)),
                              int(draw.textlength(rotulo_valor, font=f_hoje_rotulo))) if tem_hoje else 0
        linhas_local = _linhas(draw, secao["local"], f_local, util - (largura_direita + 24 if tem_hoje else 0), 2)
        alt_esquerda = (_alt(f_no_local) if rotulo_pequeno else 0) + len(linhas_local) * _alt(f_local, 1.1)
        alt_direita = (_alt(f_hoje) + _alt(f_hoje_rotulo)) if tem_hoje else 0
        alt_faixa = 2 * 20 + max(alt_esquerda, alt_direita)
        draw.rectangle((0, 0, largura, alt_faixa), fill=cor)
        ty = (alt_faixa - alt_esquerda) // 2
        if rotulo_pequeno:
            draw.text((PAD, ty), rotulo_pequeno, font=f_no_local, fill=(226, 240, 238))
            ty += _alt(f_no_local)
        for linha in linhas_local:
            draw.text((PAD, ty), linha, font=f_local, fill=BRANCO)
            ty += _alt(f_local, 1.1)
        if tem_hoje:
            ty = (alt_faixa - alt_direita) // 2
            draw.text((largura - PAD, ty), _reais(hoje), font=f_hoje, fill=AMARELO_VIVO, anchor="ra")
            draw.text((largura - PAD, ty + _alt(f_hoje)), rotulo_valor, font=f_hoje_rotulo, fill=(236, 244, 243), anchor="ra")
        y = alt_faixa
    y += 22

    f_setor = _fonte(25, "black")
    f_nome = _fonte(40, "black")
    f_sub = _fonte(32, "black")
    for indice, pessoa in enumerate(secao["pessoas"]):
        if indice:
            y += 6
            draw.line((PAD, y, largura - PAD, y), fill=LINHA, width=3)
            y += 22
        if pessoa["nome"]:
            # O colaborador como nas imagens antigas: avatar grande, setor colorido em cima, o nome embaixo.
            _colar_rosto(tela, pessoa["rosto"], pessoa["nome"], PAD, y, AVATAR, cor)
            draw = ImageDraw.Draw(tela)
            tx = PAD + AVATAR + 24
            valor = pessoa["valor"] if pessoa["valor"] > 0 else None
            reserva = (_medidas_etiqueta(_reais(valor), f_sub)[0] + 18) if valor else 0
            rotulo = pessoa["setor"] or "COLABORADOR"
            linhas_nome = _linhas(draw, pessoa["nome"], f_nome, largura - PAD - tx - reserva, 2)
            setor = (_linhas(draw, rotulo, f_setor, largura - PAD - tx - reserva, 1) or [""])[0]
            alt_texto = _alt(f_setor) + len(linhas_nome) * _alt(f_nome, 1.1)
            ty = y + max(0, (AVATAR - alt_texto) // 2)
            draw.text((tx, ty), setor, font=f_setor, fill=cor)
            ty += _alt(f_setor)
            for linha in linhas_nome:
                draw.text((tx, ty), linha, font=f_nome, fill=TINTA)
                ty += _alt(f_nome, 1.1)
            if valor:
                _, alt_et = _medidas_etiqueta(_reais(valor), f_sub)
                _etiqueta(draw, largura - PAD, y + (AVATAR - alt_et) // 2, _reais(valor), f_sub,
                          cor=pessoa["cor_valor"], ancora_direita=True)
            y = max(ty, y + AVATAR) + 20
        for indice_item, item in enumerate(pessoa["itens"]):
            if indice_item:
                draw.line((PAD + lado + 22, y - 10, largura - PAD, y - 10), fill=LINHA, width=2)
            y = _desenhar_item(tela, item, PAD, y, util, grande, cor_ferramenta if item["ferramenta"] else cor_qtd) + 22
            draw = ImageDraw.Draw(tela)
    altura = y + 4
    quadro = Image.new("RGB", (largura, altura), FUNDO)
    quadro.paste(tela.crop((0, 0, largura, altura)), (0, 0), _mascara(largura, altura, 22))
    return quadro


# ---------------------------------------------------------------- cartão inteiro


Pilula = tuple[str, tuple[int, int, int], tuple[int, int, int]]  # (texto, fundo, tinta)


def _tom_claro(cor, quanto: float = 0.88) -> tuple[int, int, int]:
    return tuple(int(c * (1 - quanto) + 255 * quanto) for c in cor)  # type: ignore[return-value]


def desenhar(dados: dict[str, Any], grupos: list[dict[str, Any]], tipo: str) -> bytes:
    """`grupos` já vêm de cartao_movimento (pessoa sem matrícula, matrícula, rosto, setor e os itens com foto, NFs,
    chave e preço). `tipo`: "saida" ou "devolucao"."""
    devolucao = tipo == "devolucao"
    quando = base._maiusculo(dados.get("quando")) or TimeService.now_local().strftime("%d/%m/%Y ÀS %H:%M")
    momento = _momento(quando)
    # Até 2 minutos depois do "quando" (ele vem sem segundos): a devolução acabou de ser gravada.
    secoes = _secoes(grupos, tipo, momento + timedelta(minutes=2))
    itens = [item for secao in secoes for item in secao["itens"]]
    hoje = _hoje(secoes, momento.date(), bool(dados.get("pendente")) and not devolucao)
    grande = len(itens) <= MAX_FOTOS

    materiais = [item for item in itens if not item["ferramenta"]]
    ferramentas = [item for item in itens if item["ferramenta"]]
    total_materiais = round(sum(item["total"] or 0.0 for item in materiais), 2)
    total_ferramentas = round(sum(item["total"] or 0.0 for item in ferramentas), 2)
    so_ferramentas = bool(ferramentas) and not materiais
    if devolucao:
        cor = VERDE
        if so_ferramentas:
            titulo = "DEVOLUÇÃO DE FERRAMENTA" if len(ferramentas) == 1 else "DEVOLUÇÃO DE FERRAMENTAS"
        else:
            titulo = "DEVOLUÇÃO DE MATERIAIS"
    elif so_ferramentas:
        titulo, cor = ("RETIRADA DE FERRAMENTA" if len(ferramentas) == 1 else "RETIRADA DE FERRAMENTAS"), AMBAR
    else:
        titulo, cor = "SAÍDA DE MATERIAIS", TEAL

    quadros = [_desenhar_quadro(secao, COLUNA, grande, cor, cor, hoje.get(secao["chave"]) if secao["chave"] else None)
               for secao in secoes]

    pessoas = {id(pessoa["grupo"]) for secao in secoes for pessoa in secao["pessoas"] if pessoa["nome"]}
    partes = [_plural(len(pessoas), "COLABORADOR", "COLABORADORES")] if pessoas else []
    partes.append(_plural(len(ferramentas), "FERRAMENTA", "FERRAMENTAS") if so_ferramentas else _plural(len(itens), "ITEM", "ITENS"))
    pilulas: list[Pilula] = []
    if devolucao:
        # O total é o que foi retirado; ao lado, quanto voltou e quanto foi usado.
        devolvido = round(sum(item["devolvido"] for item in itens), 2)
        usado = round(sum(item["usado"] for item in itens), 2)
        if devolvido > 0:
            pilulas.append((f"DEVOLVIDO {_reais(devolvido)}", CHIP_DEVOLVIDO[0], VERDE))
        if usado > 0:
            pilulas.append((f"USADO {_reais(usado)}", CHIP_USADO[0], (146, 64, 14)))
        rotulo_total, valor_total, cor_total = "RETIRADO", _reais(total_materiais + total_ferramentas), AMARELO
    else:
        if ferramentas and not so_ferramentas:
            texto = _plural(len(ferramentas), "FERRAMENTA", "FERRAMENTAS") + (f" · {_reais(total_ferramentas)}" if total_ferramentas else "")
            pilulas.append((texto, (255, 251, 235), AMBAR))
        rotulo_total = "EM FERRAMENTAS" if so_ferramentas else "TOTAL EM MATERIAIS"
        valor_total = _reais(total_ferramentas if so_ferramentas else total_materiais)
        cor_total = LARANJA if so_ferramentas else AMARELO
    return _montar(dados, quando, titulo, cor, quadros, " · ".join(partes), pilulas, rotulo_total, valor_total, cor_total)


def desenhar_secoes(dados: dict[str, Any], secoes_pedido: list[dict[str, Any]]) -> bytes:
    """Cartão em seções no padrão único: a custódia diária (22/12/2026).

    Pedido do usuário, depois de aprovar o cartão padrão da retirada e da devolução: "quero que aplique a mesma coisa
    na imagem das ferramentas de custódia diária". Cada seção (NÃO DEVOLVIDAS, DEVOLVIDAS HOJE) é um quadro com a faixa
    na cor dela, o título e "R$ X EM FERRAMENTAS"; dentro, cada colaborador com o avatar grande, o setor e o valor
    dele, e cada ferramenta com a foto, há quanto tempo (ou a hora em que voltou), a retirada e o local, código e
    marca, NFs, chave de acesso e o valor em etiqueta laranja com a conta. Rodapé: colaboradores e ferramentas, a
    primeira seção como total e as outras em pílulas.

    `secoes_pedido`: [{"titulo", "cor", "grupos"}] com os grupos já preparados por cartao_movimento.
    """
    quando = base._maiusculo(dados.get("quando")) or TimeService.now_local().strftime("%d/%m/%Y ÀS %H:%M")
    ate = _momento(quando) + timedelta(minutes=2)
    titulo = base._maiusculo(dados.get("titulo")) or "FERRAMENTAS"
    cor = base._cor(dados.get("cor"), AMBAR)
    secoes: list[dict[str, Any]] = []
    for secao in secoes_pedido:
        pessoas = []
        for grupo in secao.get("grupos") or []:
            itens = [_preparar_item(item, "lista", str(grupo.get("matricula") or ""), ate) for item in grupo["itens"]]
            valor = round(sum(item["total"] or 0.0 for item in itens), 2)
            pessoas.append({"grupo": grupo, "nome": grupo.get("pessoa") or "", "rosto": grupo.get("rosto"),
                            "setor": grupo.get("setor") or "", "itens": itens, "valor": valor, "cor_valor": LARANJA})
        if not pessoas:
            continue
        itens = [item for pessoa in pessoas for item in pessoa["itens"]]
        secoes.append({
            "chave": "", "rotulo": "", "local": base._maiusculo(secao.get("titulo")) or titulo,
            "cor": base._cor(secao.get("cor"), cor), "pessoas": pessoas, "itens": itens,
            "valor": round(sum(item["total"] or 0.0 for item in itens), 2),
        })
    if not secoes:
        raise ValueError("Nada para desenhar.")
    itens = [item for secao in secoes for item in secao["itens"]]
    grande = len(itens) <= MAX_FOTOS
    quadros = [_desenhar_quadro(secao, COLUNA, grande, secao["cor"], secao["cor"], secao["valor"] or None,
                                rotulo_valor="EM FERRAMENTAS", cor_ferramenta=secao["cor"]) for secao in secoes]
    pessoas = {str(pessoa["grupo"].get("matricula") or pessoa["nome"]) for secao in secoes for pessoa in secao["pessoas"]}
    contagem = " · ".join((_plural(len(pessoas), "COLABORADOR", "COLABORADORES"),
                           _plural(len(itens), "FERRAMENTA", "FERRAMENTAS")))
    pilulas: list[Pilula] = [(f"{secao['local']} {_reais(secao['valor'])}", _tom_claro(secao["cor"]), secao["cor"])
                             for secao in secoes[1:]]
    return _montar(dados, quando, titulo, cor, quadros, contagem, pilulas, secoes[0]["local"],
                   _reais(secoes[0]["valor"]), LARANJA)


def _montar(dados: dict[str, Any], quando: str, titulo: str, cor, quadros: list[Image.Image], contagem: str,
            pilulas: list[Pilula], rotulo_total: str, valor_total: str, cor_total) -> bytes:
    """O cartão inteiro: cabeçalho branco com o título na `cor`, os quadros (em 2 colunas quando são muitos e altos) e o
    rodapé com a contagem, as pílulas e o total em etiqueta."""
    duas = len(quadros) >= 2 and sum(q.height + 24 for q in quadros) > LIMITE_2_COLUNAS
    largura_canvas = (2 * COLUNA + GAP_COLUNAS + 2 * MARGEM) if duas else LARGURA
    util = largura_canvas - 2 * MARGEM

    rascunho = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    # Cabeçalho: título à esquerda, data e "POR" à direita; sem espaço, a data vai embaixo.
    f_titulo = _fonte(50, "black")
    f_quando = _fonte(24, "bold")
    quem = base._maiusculo(dados.get("registrado_por"))
    linhas_quando = [quando] + ([f"POR {quem}"] if quem else [])
    largura_titulo = int(rascunho.textlength(titulo, font=f_titulo))
    largura_quando = max(int(rascunho.textlength(linha, font=f_quando)) for linha in linhas_quando)
    empilhado = largura_titulo + largura_quando + 30 > util
    if empilhado:
        f_titulo = _cabe(rascunho, titulo, "black", 50, util, 30)
        juntas = " · ".join(linhas_quando)
        linhas_quando = [juntas] if rascunho.textlength(juntas, font=f_quando) <= util else linhas_quando
        alt_cabeca = 2 * 30 + _alt(f_titulo) + 6 + len(linhas_quando) * _alt(f_quando, 1.35)
    else:
        alt_cabeca = 2 * 30 + max(_alt(f_titulo), len(linhas_quando) * _alt(f_quando, 1.35))

    # Rodapé: contagem (e as pílulas) à esquerda; o total à direita.
    f_contagem = _fonte(24, "bold")
    f_pilula = _fonte(21, "bold")
    f_total_rotulo = _fonte(22, "bold")
    f_total = _fonte(54, "black")
    largura_et_total, alt_et_total = _medidas_etiqueta(valor_total, f_total, (16, 8))
    largura_pilulas = sum(int(rascunho.textlength(p[0], font=f_pilula)) + 24 for p in pilulas) + 12 * max(0, len(pilulas) - 1)
    largura_esq = max(int(rascunho.textlength(contagem, font=f_contagem)), largura_pilulas)
    largura_dir = max(largura_et_total, int(rascunho.textlength(rotulo_total, font=f_total_rotulo)))
    pe_empilhado = largura_esq + largura_dir + 24 > util - 2 * PAD
    alt_esq = _alt(f_contagem, 1.5) + ((_alt(f_pilula) + 12 + 6) if pilulas else 0)
    alt_dir = _alt(f_total_rotulo) + 6 + alt_et_total
    alt_pe = 2 * 24 + ((alt_esq + 16 + alt_dir) if pe_empilhado else max(alt_esq, alt_dir))

    # Corpo: os quadros numa coluna; muitos e altos, em duas (vai para a coluna mais curta).
    xs = [MARGEM, MARGEM + COLUNA + GAP_COLUNAS] if duas else [MARGEM]
    alturas = [0] * len(xs)
    posicoes: list[tuple[int, int, Image.Image]] = []
    for quadro in quadros:
        coluna = min(range(len(alturas)), key=lambda i: alturas[i])
        posicoes.append((xs[coluna], alturas[coluna], quadro))
        alturas[coluna] += quadro.height + 24
    corpo = max(alturas)

    altura = alt_cabeca + 24 + corpo + alt_pe + 28
    cartao = Image.new("RGB", (largura_canvas, altura), FUNDO)
    draw = ImageDraw.Draw(cartao)
    draw.rectangle((0, 0, largura_canvas, alt_cabeca), fill=BRANCO)
    draw.rectangle((0, alt_cabeca - 6, largura_canvas, alt_cabeca), fill=cor)
    if empilhado:
        y = 30
        draw.text((MARGEM, y), titulo, font=f_titulo, fill=cor)
        y += _alt(f_titulo) + 6
        for linha in linhas_quando:
            draw.text((MARGEM, y), linha, font=f_quando, fill=CINZA)
            y += _alt(f_quando, 1.35)
    else:
        draw.text((MARGEM, (alt_cabeca - 6) // 2), titulo, font=f_titulo, fill=cor, anchor="lm")
        y = (alt_cabeca - 6 - len(linhas_quando) * _alt(f_quando, 1.35)) // 2
        for linha in linhas_quando:
            draw.text((largura_canvas - MARGEM, y), linha, font=f_quando, fill=CINZA, anchor="ra")
            y += _alt(f_quando, 1.35)

    topo = alt_cabeca + 24
    for x, y_quadro, quadro in posicoes:
        cartao.paste(quadro, (x, topo + y_quadro))

    y = topo + corpo
    draw.rounded_rectangle((MARGEM, y, largura_canvas - MARGEM, y + alt_pe), radius=22, fill=BRANCO)
    esquerda = MARGEM + PAD
    cima = y + 24
    ye = cima if pe_empilhado else cima + (max(alt_esq, alt_dir) - alt_esq) // 2
    draw.text((esquerda, ye), contagem, font=f_contagem, fill=CINZA)
    if pilulas:
        ye += _alt(f_contagem, 1.5) + 6
        xp = esquerda
        for texto, fundo, tinta in pilulas:
            largura_pilula = int(draw.textlength(texto, font=f_pilula)) + 24
            draw.rounded_rectangle((xp, ye, xp + largura_pilula, ye + _alt(f_pilula) + 12), radius=10, fill=fundo)
            draw.text((xp + 12, ye + 6), texto, font=f_pilula, fill=tinta)
            xp += largura_pilula + 12
    if pe_empilhado:
        yd = cima + alt_esq + 16
        draw.text((esquerda, yd), rotulo_total, font=f_total_rotulo, fill=CINZA)
        _etiqueta(draw, esquerda, yd + _alt(f_total_rotulo) + 6, valor_total, f_total, cor=cor_total, folga=(16, 8))
    else:
        direita = largura_canvas - MARGEM - PAD
        yd = cima + (max(alt_esq, alt_dir) - alt_dir) // 2
        draw.text((direita, yd), rotulo_total, font=f_total_rotulo, fill=CINZA, anchor="ra")
        _etiqueta(draw, direita, yd + _alt(f_total_rotulo) + 6, valor_total, f_total, cor=cor_total,
                  ancora_direita=True, folga=(16, 8))

    saida = BytesIO()
    cartao.save(saida, "PNG", optimize=True)
    return saida.getvalue()
