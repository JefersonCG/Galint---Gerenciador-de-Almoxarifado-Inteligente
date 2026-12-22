"""Cartão em imagem da saída/retirada e da devolução, para o WhatsApp (02/12/2026).

Pedido do usuário (print de um cartão de devolução do canal de mensagens antigo): "o sistema geraria uma imagem igual a essa? tanto para
retirada e devolução? tipo gerar uma imagem, tipo png ou jpeg e compartilhar ela para o whatsapp? ... é gerar uma imagem
e não texto como é feito!". E depois: "quando for 4 imagem? 10 imagens? como será? coloca até 4 imagem; acima de 4
imagem deixa só o cartão, fica até mais leve".

Um desenho só, no servidor, para o app (todas as telas que compartilham passam por shareOnWhatsApp), o site (Saída) e o
"compartilhar de novo" dos Avisos. Tudo em MAIÚSCULAS e sem frase explicativa. Sem emoji (rótulos coloridos no lugar),
para sair igual em qualquer fonte.

07/12/2026, pedido do usuário: "as imagens do compartilhamento quando vai mais de 5 itens ela está acrescentando a
matrícula na frente do nome do colaborador. E aproveita e coloca as imagens de todos os itens, nessa imagem de retirada e
devoluções". Desde então todo item vai com a foto (até 4 itens a foto grande; acima, a foto menor, para a imagem não
ficar comprida demais), e o nome do colaborador sai sem a matrícula, venha ela de onde vier ("LORRAN — 8865734284155").

09/12/2026, pedido do usuário: "coloca os avatares juntamente com o nome deles nas imagens das saídas e devoluções de
materiais". Ao lado de COLABORADOR vai o círculo com a foto da pessoa ou, sem foto, o avatar dela (o escolhido ou o do
setor, services/avatares.py). A pessoa é achada pela matrícula (do grupo ou do fim do texto) ou pelo nome exato do
cadastro; sem achar, o cartão sai como antes, sem o círculo.

15/12/2026, ordem do usuário: "nas imagens de saída de material não coloca o saldo do estoque. remove, ninguém precisa
saber". O saldo do estoque só sai no cartão de devolução; na saída e na retirada ele nem é consultado.

Entrada (montar_cartao): {tipo: "saida" | "devolucao", grupos: [{pessoa, local, itens: [{codigo, descricao,
quantidade (texto pronto), ferramenta, custodia}]}], quando ("02/12/2026 às 17:30"), registrado_por}. Pelo código, o
servidor acrescenta foto, marca e categoria do item (e o saldo, só na devolução).
"""
from __future__ import annotations

import logging
import os
import re
import time
import uuid
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from flask import current_app
from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..extensions import db
from ..models import Item, Usuario
from ..utils.time_service import TimeService

logger = logging.getLogger(__name__)

LARGURA = 1000
MARGEM = 44
MAX_FOTOS = 4  # até aqui a foto grande; acima, a foto menor (FOTO_LISTA)
FOTO = 190
FOTO_LISTA = 132
AVATAR = 150  # círculo do colaborador (09/12/2026; 96 → 150 para as ferramentas do avatar aparecerem)
COLUNA = 820  # largura de cada coluna no modo de 2 colunas (14/12/2026)
GAP_COL = 48  # espaço entre as duas colunas
LIMITE_2_COLUNAS = 2000  # acima desta altura estimada (px), muitos colaboradores vão para 2 colunas (mais baixo, nítido)
GUARDAR_POR_SEGUNDOS = 2 * 24 * 3600
_NOME_ARQUIVO = re.compile(r"^[0-9a-f]{32}$")

COR_TEXTO = (17, 24, 39)
COR_SUAVE = (75, 85, 99)
COR_LINHA = (226, 232, 240)
COR_FUNDO = (255, 255, 255)
COR_FUNDO_FOTO = (248, 250, 252)
CORES = {
    "saida": (14, 116, 144),
    "ferramenta": (180, 83, 9),
    "devolucao": (21, 128, 61),
    "atraso": (185, 28, 28),  # seção NÃO DEVOLVIDAS da custódia diária (18/12/2026)
}


def _fonte(tamanho: int, negrito: bool = False) -> ImageFont.FreeTypeFont:
    nomes = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if negrito else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")
    pasta = Path(os.environ.get("WINDIR") or "C:/Windows") / "Fonts"
    for nome in nomes:
        for caminho in (pasta / nome, Path(nome)):
            try:
                return ImageFont.truetype(str(caminho), tamanho)
            except OSError:
                continue
    return ImageFont.load_default(size=tamanho)


def _maiusculo(texto: Any) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip().upper()


_MATRICULA_NO_FIM = re.compile(r"\s*(?:[—–-]\s*\d{7,}|\(\s*\d{7,}\s*\))\s*$")


def _so_o_nome(pessoa: Any) -> str:
    """"LORRAN — 8865734284155" → "LORRAN": o cartão mostra o nome, nunca a matrícula."""
    return _MATRICULA_NO_FIM.sub("", _maiusculo(pessoa)).strip()


_MATRICULA = re.compile(r"(\d{7,})\s*\)?\s*$")


def _usuario_do_grupo(grupo: dict[str, Any], dia: date | None = None) -> Usuario | None:
    """Quem é a pessoa do grupo: matrícula (do grupo ou do fim do texto) ou o nome exato do cadastro (um só ativo).

    22/12/2026 ("os avatares tem que aparecerem nas imagens, não esqueça"): o cartão da saída do JÚLIO CESAR saiu com
    a inicial no lugar do avatar. Há dois JÚLIO CESAR ativos (KLES e LBM) e o app manda só o nome; com dois iguais, a
    pessoa não era achada. Agora, entre os do mesmo nome, vale quem movimentou os itens do cartão (saída ou devolução),
    no dia do cartão de preferência, o movimento mais recente.
    """
    from sqlalchemy import func

    texto = _maiusculo(grupo.get("pessoa"))
    for matricula in (str(grupo.get("matricula") or "").strip(), (_MATRICULA.search(texto) or [None, ""])[1]):
        if matricula:
            usuario = db.session.get(Usuario, matricula)
            if usuario is not None:
                return usuario
    nome = _so_o_nome(texto)
    if not nome:
        return None
    achados = Usuario.query.filter(func.upper(func.trim(Usuario.nome)) == nome).all()
    ativos = [u for u in achados if getattr(u, "excluido_em", None) is None]
    lista = ativos or achados
    if len(lista) == 1:
        return lista[0]
    if len(lista) > 1:
        codigos = {str(item.get("codigo") or "").strip() for item in grupo.get("itens") or [] if isinstance(item, dict)}
        return _quem_movimentou(lista, {codigo for codigo in codigos if codigo}, dia)
    return None


def _quem_movimentou(candidatos: list[Usuario], codigos: set[str], dia: date | None) -> Usuario | None:
    """Entre pessoas de mesmo nome, a que teve o movimento mais recente (saída ou devolução) de algum destes itens."""
    if not codigos:
        return None
    from ..models import InventarioEvento, Saida

    por_matricula = {str(u.matricula): u for u in candidatos}
    fim = datetime.combine(dia, datetime.max.time()) if dia else None
    for inicio in ((datetime.combine(dia, datetime.min.time()) if dia else None), None):
        consulta_saidas = Saida.query.filter(Saida.matricula.in_(list(por_matricula)), Saida.codigo_item.in_(list(codigos)))
        consulta_eventos = InventarioEvento.query.filter(
            InventarioEvento.matricula.in_(list(por_matricula)), InventarioEvento.codigo_item.in_(list(codigos)),
            InventarioEvento.tipo.in_(("devolucao_material", "devolucao_ferramenta")),
        )
        if fim is not None:
            consulta_saidas = consulta_saidas.filter(Saida.data_saida <= fim)
            consulta_eventos = consulta_eventos.filter(InventarioEvento.data_evento <= fim)
        if inicio is not None:
            consulta_saidas = consulta_saidas.filter(Saida.data_saida >= inicio)
            consulta_eventos = consulta_eventos.filter(InventarioEvento.data_evento >= inicio)
        saida = consulta_saidas.order_by(Saida.data_saida.desc(), Saida.id_saida.desc()).first()
        evento = consulta_eventos.order_by(InventarioEvento.data_evento.desc(), InventarioEvento.id_evento.desc()).first()
        movimentos = [(m.data_saida, m.matricula) for m in (saida,) if m is not None and m.data_saida]
        movimentos += [(m.data_evento, m.matricula) for m in (evento,) if m is not None and m.data_evento]
        if movimentos:
            return por_matricula.get(str(max(movimentos)[1]))
        if dia is None:
            break
    return None


def _dados_pessoa(grupo: dict[str, Any], dia: date | None = None) -> tuple[Path | None, str]:
    """Rosto (foto ou avatar, o mesmo círculo do site) e setor da pessoa do grupo, lendo o cadastro uma vez só.

    09/12/2026, pedido do usuário: "nas imagens colocar o setor de atuação do colaborador, em letras bem destacadas e
    negrito ... ELETRICISTA RAIMUNDO". O setor vem do cadastro (Usuario.setor); sem cadastro ou sem setor, fica vazio e
    o cartão mostra o rótulo "COLABORADOR" como antes.
    """
    try:
        usuario = _usuario_do_grupo(grupo, dia)
    except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o cadastro
        logger.exception("Cartão: pessoa de %s", grupo.get("pessoa"))
        return None, ""
    return _rosto_e_setor(usuario, grupo) if usuario is not None else (None, "")


def _rosto_e_setor(usuario: Usuario, grupo: dict[str, Any]) -> tuple[Path | None, str]:
    setor = _maiusculo(getattr(usuario, "setor", "") or "")
    rosto: Path | None = None
    try:
        from .tool_custody_service import ToolCustodyService

        relativo = ToolCustodyService.get_employee_photo_path(usuario.matricula)
        if relativo:
            caminho = Path(current_app.root_path) / "static" / str(relativo).lstrip("/")
            if caminho.is_file():
                rosto = caminho
    except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o rosto
        logger.exception("Cartão: rosto de %s", grupo.get("pessoa"))
    return rosto, setor


def _colar_rosto(cartao: Image.Image, caminho: Path, x: int, y: int, cor: tuple[int, int, int], lado: int = AVATAR) -> bool:
    try:
        with Image.open(caminho) as original:
            rosto = ImageOps.fit(ImageOps.exif_transpose(original).convert("RGBA"), (lado, lado), method=Image.LANCZOS)
    except Exception:  # noqa: BLE001 - imagem ilegível: sem círculo
        logger.exception("Cartão: rosto %s", caminho)
        return False
    fundo = Image.new("RGBA", (lado, lado), tuple(int(c * 0.14 + 255 * 0.86) for c in cor) + (255,))
    fundo.alpha_composite(rosto)
    mascara = Image.new("L", (lado * 4, lado * 4), 0)
    ImageDraw.Draw(mascara).ellipse((0, 0, lado * 4 - 1, lado * 4 - 1), fill=255)
    cartao.paste(fundo.convert("RGB"), (x, y), mascara.resize((lado, lado), Image.LANCZOS))
    ImageDraw.Draw(cartao).ellipse((x - 2, y - 2, x + lado + 1, y + lado + 1), outline=cor, width=4)
    return True


def _quebrar(draw: ImageDraw.ImageDraw, texto: str, fonte, largura: int, max_linhas: int = 3) -> list[str]:
    palavras = texto.split()
    linhas: list[str] = []
    atual = ""
    for palavra in palavras:
        tentativa = f"{atual} {palavra}".strip()
        if draw.textlength(tentativa, font=fonte) <= largura or not atual:
            atual = tentativa
        else:
            linhas.append(atual)
            atual = palavra
    if atual:
        linhas.append(atual)
    if len(linhas) > max_linhas:
        linhas = linhas[:max_linhas]
        ultima = linhas[-1]
        while ultima and draw.textlength(ultima + "…", font=fonte) > largura:
            ultima = ultima[:-1]
        linhas[-1] = ultima.rstrip() + "…"
    return linhas or [""]


def _titulo(tipo: str, itens: list[dict[str, Any]]) -> tuple[str, tuple[int, int, int]]:
    so_ferramentas = bool(itens) and all(item.get("ferramenta") for item in itens)
    if tipo == "devolucao":
        return ("DEVOLUÇÃO DE FERRAMENTA" if so_ferramentas else "DEVOLUÇÃO DE MATERIAL"), CORES["devolucao"]
    if so_ferramentas:
        return ("RETIRADA DE FERRAMENTA" if len(itens) == 1 else "RETIRADA DE FERRAMENTAS"), CORES["ferramenta"]
    return "SAÍDA DE MATERIAL", CORES["saida"]


def _dados_do_item(codigo: str, *, com_saldo: bool = True) -> dict[str, Any]:
    """Foto (arquivo em static), marca, categoria e saldo atual do item, pelo código.

    `com_saldo=False` pula a consulta do saldo (saída, retirada e lista de custódia não mostram saldo, e assim some
    uma consulta por item).
    """
    if not codigo:
        return {}
    item = db.session.get(Item, codigo)
    if item is None:
        return {}
    extra: dict[str, Any] = {"marca": item.marca or "", "categoria": item.categoria or ""}
    try:
        # Preço na unidade base (22/12/2026, cartão com os valores: services/cartao_padrao.py).
        from .valor_local import preco_unitario

        extra["preco"] = preco_unitario(item)
    except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o preço
        logger.exception("Cartão: preço de %s", codigo)
    foto = str(item.foto_path or "").strip().lstrip("/")
    if foto.lower().startswith("static/"):
        foto = foto[len("static/"):]
    if foto:
        caminho = Path(current_app.root_path) / "static" / foto
        if caminho.is_file():
            extra["foto"] = caminho
    if com_saldo:
        try:
            from .balance_provider import BalanceProvider
            from .operation_visual_payload import OperationVisualPayloadService

            saldo = BalanceProvider.get_balances([codigo], items_by_id={codigo: item}).get(codigo)
            valor = float(getattr(saldo, "quantity_base", 0.0) or 0.0)
            extra["saldo"] = OperationVisualPayloadService.format_balance_display(valor, item) or ""
        except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o saldo
            logger.exception("Cartão: saldo de %s", codigo)
    try:
        # NFs de entrada e chave de acesso (15/12/2026, pedido do usuário com o print da imagem marcada:
        # "quero isso em todas as imagens"): de qual nota veio o material que saiu. A lista é a mesma da
        # conferência, para não haver duas contas do mesmo dado.
        from .stock_count_service import ultimas_entradas

        entradas = ultimas_entradas(codigo)
        numeros = [str(nf.get("numero") or "").strip() for nf in entradas]
        extra["nfs"] = [numero for numero in numeros if numero]
        extra["chave_acesso"] = next((nf.get("chave_acesso") for nf in entradas if nf.get("chave_acesso")), None)
    except Exception:  # noqa: BLE001 - o cartão sai mesmo sem as NFs
        logger.exception("Cartão: NFs de %s", codigo)
    try:
        from .legacy_stock_normalizer import ignore_packaging_metadata_for_stock, resolve_packaging_factor
        from .operation_visual_payload import OperationVisualPayloadService

        embalagem = str(item.tipo_embalagem_novo or "").strip().lower()
        fator = float(resolve_packaging_factor(item) or 0.0)
        if embalagem and fator > 1 and not ignore_packaging_metadata_for_stock(item):
            unidade = OperationVisualPayloadService._resolve_withdrawal_balance_unit(item)
            extra["embalagem"] = embalagem
            extra["fator"] = fator
            extra["em_base"] = lambda n: OperationVisualPayloadService._format_value_with_unit(n * fator, unidade, item=item) or ""
    except Exception:  # noqa: BLE001
        logger.exception("Cartão: embalagem de %s", codigo)
    return extra


_QTD_EM_EMBALAGEM = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s+(\S+)\s*$")


def _com_equivalente(qtd: str, item: dict[str, Any]) -> str:
    """"1 ROLO" → "1 ROLO = 40 METROS": a quantidade na embalagem com o que ela vale na unidade do saldo (07/12/2026).

    Erro que originou: o cartão mostrava "1 ROLO" e, na mesma linha, "SALDO 38 METROS", sem dizer quanto é um rolo.
    """
    embalagem, em_base = item.get("embalagem"), item.get("em_base")
    achado = _QTD_EM_EMBALAGEM.match(qtd or "")
    if not achado or not embalagem or not callable(em_base) or "=" in qtd:
        return qtd
    palavra = achado.group(2).lower()
    if not (palavra.startswith(embalagem[:4]) or embalagem.startswith(palavra[:4])):
        return qtd
    try:
        texto = em_base(float(achado.group(1).replace(",", ".")))
    except (TypeError, ValueError):
        return qtd
    return f"{qtd} = {_maiusculo(texto)}" if texto else qtd


def _chave_legivel(chave: Any) -> str:
    """Chave de acesso em grupos de 4, como no DANFE: cabe em duas linhas do cartão e dá para ler no celular.

    Corrida, a chave de 44 dígitos passa da largura da coluna e o texto vazava para fora da área do item.
    """
    digitos = re.sub(r"\D", "", str(chave or ""))
    if not digitos:
        return ""
    return " ".join(digitos[i:i + 4] for i in range(0, len(digitos), 4))


def _colar_foto(cartao: Image.Image, caminho: Path | None, x: int, y: int, lado: int = FOTO) -> None:
    caixa = Image.new("RGB", (lado, lado), COR_FUNDO_FOTO)
    if caminho is not None:
        try:
            with Image.open(caminho) as original:
                foto = ImageOps.exif_transpose(original).convert("RGB")
                foto.thumbnail((lado - 12, lado - 12))
                caixa.paste(foto, ((lado - foto.width) // 2, (lado - foto.height) // 2))
        except Exception:  # noqa: BLE001 - foto ilegível: fica a caixa vazia
            logger.exception("Cartão: foto %s", caminho)
    cartao.paste(caixa, (x, y))
    ImageDraw.Draw(cartao).rounded_rectangle((x, y, x + lado, y + lado), radius=14, outline=COR_LINHA, width=3)


def _desenhar_grupo(grupo: dict[str, Any], largura: int, grande: bool, lado: int, f: dict[str, Any],
                    cor: tuple[int, int, int]) -> Image.Image:
    """Desenha UM colaborador (cabeçalho + local + itens) numa tira de `largura` px e devolve a imagem recortada na
    altura exata. A tira começa em x=0; a margem externa e a coluna são resolvidas por quem a cola (14/12/2026, para o
    cartão poder ir em 2 colunas quando há muitos colaboradores)."""
    # Folga por item (180 → 340 em 15/12/2026): as linhas NFS e CHAVE DE ACESSO podem somar 3 linhas a mais por item,
    # e o que passar da altura da tira é cortado (a imagem não cresce sozinha).
    alt = 560 + (lado + 340) * max(1, len(grupo["itens"]))
    tira = Image.new("RGB", (largura, alt), COR_FUNDO)
    draw = ImageDraw.Draw(tira)
    y = 0
    if grupo["pessoa"]:
        topo = y
        x_pessoa = 0
        if grupo.get("rosto") and _colar_rosto(tira, grupo["rosto"], 2, y + 2, cor):
            x_pessoa = AVATAR + 28
            linhas = _quebrar(draw, grupo["pessoa"], f["pessoa"], largura - x_pessoa, 2)
            y += max(0, (AVATAR + 4 - 30 - 44 * len(linhas)) // 2)  # texto no meio do círculo
        else:
            linhas = _quebrar(draw, grupo["pessoa"], f["pessoa"], largura, 2)
        rotulo_pessoa = grupo.get("setor") or "COLABORADOR"
        draw.text((x_pessoa, y), rotulo_pessoa, font=f["setor"] if grupo.get("setor") else f["rotulo"], fill=cor)
        y += 30
        for linha in linhas:
            draw.text((x_pessoa, y), linha, font=f["pessoa"], fill=COR_TEXTO)
            y += 44
        if x_pessoa:
            y = max(y, topo + AVATAR + 8)
    if grupo["local"]:
        y += 6
        draw.text((0, y), "LOCAL", font=f["rotulo"], fill=cor)
        y += 30
        for linha in _quebrar(draw, grupo["local"], f["local"], largura, 3):
            draw.text((0, y), linha, font=f["local"], fill=COR_TEXTO)
            y += 38
    y += 14
    for item in grupo["itens"]:
        nome = _maiusculo(item.get("descricao") or item.get("codigo") or "ITEM")
        qtd = _com_equivalente(_maiusculo(item.get("quantidade")), item)
        meta = " · ".join(p for p in (_maiusculo(item.get("codigo")), _maiusculo(item.get("marca"))) if p)
        saldo = _maiusculo(item.get("saldo"))
        custodia = _maiusculo(item.get("custodia"))
        detalhe = _maiusculo(item.get("detalhe"))  # linha livre (ex.: "EM POSSE · 5 DIAS"), usada pela lista
        # De qual nota veio o material (15/12/2026): as últimas NFs de entrada do item e a chave de acesso da
        # mais recente que tiver uma.
        nfs = ", ".join(str(numero).strip() for numero in (item.get("nfs") or []) if str(numero).strip())
        chave = _chave_legivel(item.get("chave_acesso"))
        topo = y
        _colar_foto(tira, item.get("foto"), 0, y, lado)
        x = lado + 26
        largura_texto = largura - x
        if grande:
            for linha in _quebrar(draw, nome, f["nome"], largura_texto, 3):
                draw.text((x, y), linha, font=f["nome"], fill=COR_TEXTO)
                y += 41
            if qtd:
                draw.text((x, y + 2), qtd, font=f["qtd"], fill=cor)
                y += 44
            detalhes = (meta, f"SALDO ATUAL: {saldo}" if saldo else "", f"CUSTÓDIA {custodia}" if custodia else "",
                        f"NFS: {nfs}" if nfs else "", f"CHAVE DE ACESSO: {chave}" if chave else "", detalhe)
        else:
            largura_qtd = int(draw.textlength(qtd, font=f["qtd"])) if qtd else 0
            if qtd:
                draw.text((largura, y), qtd, font=f["qtd"], fill=cor, anchor="ra")
            for linha in _quebrar(draw, nome, f["nome"], largura_texto - (largura_qtd + 20 if qtd else 0), 2):
                draw.text((x, y), linha, font=f["nome"], fill=COR_TEXTO)
                y += 36
            detalhes = (meta, f"SALDO {saldo}" if saldo else "", f"CUSTÓDIA {custodia}" if custodia else "",
                        f"NFS: {nfs}" if nfs else "", f"CHAVE DE ACESSO: {chave}" if chave else "", detalhe)
        for texto in detalhes:
            if texto:
                for linha in _quebrar(draw, texto, f["meta"], largura_texto, 2):
                    draw.text((x, y + 4), linha, font=f["meta"], fill=COR_SUAVE)
                    y += 29 if not grande else 31
        y = max(y, topo + lado) + (24 if grande else 18)
    return tira.crop((0, 0, largura, y))


def _cor(valor: Any, padrao: tuple[int, int, int]) -> tuple[int, int, int]:
    """Cor pelo nome (chave de CORES) ou já em RGB; sem cor conhecida, a `padrao`."""
    if isinstance(valor, str) and valor in CORES:
        return CORES[valor]
    if isinstance(valor, (list, tuple)) and len(valor) == 3:
        return tuple(int(c) for c in valor)  # type: ignore[return-value]
    return padrao


def _grupos_do_pedido(grupos_raw: Any, dia: date | None = None) -> list[dict[str, Any]]:
    """Os grupos do pedido com a pessoa achada no cadastro: matrícula, rosto (foto ou avatar) e setor."""
    grupos = []
    for grupo in grupos_raw or []:
        if not isinstance(grupo, dict):
            continue
        itens = [dict(item) for item in (grupo.get("itens") or []) if isinstance(item, dict)]
        if not itens:
            continue
        usuario = None
        if grupo.get("pessoa") or grupo.get("matricula"):
            try:
                usuario = _usuario_do_grupo(grupo, dia)
            except Exception:  # noqa: BLE001 - o cartão sai mesmo sem o cadastro
                logger.exception("Cartão: pessoa de %s", grupo.get("pessoa"))
        rosto, setor = _rosto_e_setor(usuario, grupo) if usuario is not None else (None, "")
        grupos.append({"pessoa": _so_o_nome(grupo.get("pessoa")) or _maiusculo(getattr(usuario, "nome", "")),
                       "matricula": str(getattr(usuario, "matricula", "") or "").strip(),
                       "local": _maiusculo(grupo.get("local")), "itens": itens, "rosto": rosto, "setor": setor})
    return grupos


def _dia_do_pedido(dados: dict[str, Any]) -> date | None:
    achado = re.search(r"(\d{2})/(\d{2})/(\d{4})", str(dados.get("quando") or ""))
    if not achado:
        return None
    try:
        return date(int(achado.group(3)), int(achado.group(2)), int(achado.group(1)))
    except ValueError:
        return None


BANDA = 66  # faixa com o título de cada seção (18/12/2026, custódia diária: NÃO DEVOLVIDAS / DEVOLVIDAS HOJE)


def desenhar(dados: dict[str, Any]) -> bytes:
    tipo_raw = str(dados.get("tipo") or "")
    tipo = tipo_raw if tipo_raw in ("devolucao", "lista") else "saida"
    # Seções (18/12/2026, pedido do usuário: "compartilhamento das ferramentas em custódia diária. tanto as devolvidas
    # como as não devolvidas (em atraso) em uma imagem igual aos de retiradas"): cada seção tem a sua faixa colorida com
    # o título e os seus colaboradores. Sem `secoes`, o cartão é uma seção só, sem faixa, e sai igual a antes.
    secoes: list[dict[str, Any]] = []
    dia = _dia_do_pedido(dados)
    if dados.get("secoes"):
        for secao in dados.get("secoes") or []:
            if isinstance(secao, dict):
                grupos_secao = _grupos_do_pedido(secao.get("grupos"), dia)
                if grupos_secao:
                    secoes.append({"titulo": _maiusculo(secao.get("titulo")), "cor": secao.get("cor"), "grupos": grupos_secao})
    else:
        grupos_unicos = _grupos_do_pedido(dados.get("grupos"), dia)
        if grupos_unicos:
            secoes.append({"titulo": "", "cor": None, "grupos": grupos_unicos})
    grupos = [grupo for secao in secoes for grupo in secao["grupos"]]
    todos = [item for grupo in grupos for item in grupo["itens"]]
    if not todos:
        raise ValueError("Nada para desenhar.")
    grande = len(todos) <= MAX_FOTOS
    lado = FOTO if grande else FOTO_LISTA
    # Saída e retirada não mostram o saldo do estoque (15/12/2026, ordem do usuário: "nas imagens de saída de
    # material não coloca o saldo do estoque, ninguém precisa saber"). O cartão vai para o WhatsApp de quem
    # recebeu o material. O saldo que chegar no pedido também é descartado, venha de onde vier.
    # 22/12/2026, a devolução também não ("em devolução, não tem que aparecer o valor total em estoque e sim o valor
    # retirado"): o padrão único (cartao_padrao) mostra retirado, devolvido e usado. Só o desenho antigo em seções o lê.
    com_saldo = tipo == "devolucao" and bool(dados.get("secoes"))
    for item in todos:
        # Só o servidor diz a foto, o preço e a embalagem (22/12/2026): um "foto" mandado no pedido abria qualquer
        # arquivo do computador dentro do cartão quando o código não existia no cadastro.
        for chave in ("foto", "preco", "fator", "embalagem", "em_base", "nfs", "chave_acesso"):
            item.pop(chave, None)
        item.update({chave: valor for chave, valor in _dados_do_item(str(item.get("codigo") or "").strip(), com_saldo=com_saldo).items()
                     if valor not in (None, "")})
        if not com_saldo:
            item.pop("saldo", None)
    if tipo in ("saida", "devolucao") and not dados.get("secoes"):
        # Retirada e devolução num padrão só, com os valores (22/12/2026): services/cartao_padrao.py.
        from . import cartao_padrao

        return cartao_padrao.desenhar(dados, grupos, tipo)
    if tipo == "lista" and dados.get("padrao") and dados.get("secoes"):
        # Custódia diária no mesmo padrão (22/12/2026, "aplique a mesma coisa na imagem das ferramentas de custódia
        # diária"): um quadro por seção, com os avatares e os valores.
        from . import cartao_padrao

        return cartao_padrao.desenhar_secoes(dados, secoes)
    if tipo == "lista":
        # Lista de custódia em imagem (09/12/2026): título próprio, cor da saída (ou a pedida), e cada item traz o
        # seu "detalhe".
        titulo, cor = _maiusculo(dados.get("titulo")) or "FERRAMENTAS EM POSSE", _cor(dados.get("cor"), CORES["saida"])
    else:
        titulo, cor = _titulo(tipo, todos)

    f = {
        "rotulo": _fonte(22, True),
        "setor": _fonte(27, True),  # o setor fica mais destacado que o rótulo "COLABORADOR" (09/12/2026)
        "pessoa": _fonte(36, True),
        "local": _fonte(30),
        "nome": _fonte(33 if grande else 29, True),
        "qtd": _fonte(33 if grande else 29, True),
        "meta": _fonte(23 if grande else 21),
    }
    f_titulo = _fonte(46, True)
    f_secao = _fonte(32, True)
    f_rodape = _fonte(26)
    f_rodape_b = _fonte(26, True)

    # Muitos colaboradores deixam o cartão alto demais e o WhatsApp encolhe tudo ao reduzir (14/12/2026). Quando a
    # altura estimada passa do limite, os colaboradores vão para 2 colunas: a imagem fica mais larga e mais baixa, o
    # WhatsApp para de espremer e o texto fica legível. Com 1 grupo (ou poucos), segue em 1 coluna igual a antes.
    # 110 → 170 em 15/12/2026: cada item ganhou as linhas das NFs e da chave de acesso, então a estimativa por item
    # subiu junto (senão o cartão alto demais continuaria em 1 coluna).
    estimativa = (118 + 26) + sum(220 + len(grupo["itens"]) * (lado + 170) for grupo in grupos)
    estimativa += sum(BANDA + 52 for secao in secoes if secao["titulo"])
    duas = len(grupos) >= 2 and estimativa > LIMITE_2_COLUNAS
    col_largura = COLUNA if duas else LARGURA - 2 * MARGEM
    canvas_w = (MARGEM + COLUNA + GAP_COL + COLUNA + MARGEM) if duas else LARGURA

    topo_y = 118 + 26
    xs = [MARGEM, MARGEM + col_largura + GAP_COL] if duas else [MARGEM]
    posicoes: list[tuple[int, int, Image.Image, int]] = []  # (x, y, tira, início das colunas da seção)
    faixas: list[tuple[int, str, tuple[int, int, int]]] = []  # (y, título, cor) de cada seção com título
    y_secao = topo_y
    for indice, secao in enumerate(secoes):
        cor_secao = _cor(secao["cor"], cor)
        if secao["titulo"]:
            if indice:
                y_secao += 30  # espaço entre a seção de cima e a faixa desta
            faixas.append((y_secao, secao["titulo"], cor_secao))
            y_secao += BANDA + 22
        tiras = [_desenhar_grupo(grupo, col_largura, grande, lado, f, cor_secao) for grupo in secao["grupos"]]
        alturas = [y_secao] * len(xs)
        for tira in tiras:
            col = min(range(len(alturas)), key=lambda i: alturas[i])  # vai para a coluna mais curta (equilibra)
            if alturas[col] > y_secao:
                alturas[col] += 24  # espaço entre colaboradores da mesma coluna
            posicoes.append((xs[col], alturas[col], tira, y_secao))
            alturas[col] += tira.height
        y_secao = max(alturas)
    corpo_fim = y_secao

    rodape_h = 22 + 36 + (36 if _maiusculo(dados.get("registrado_por")) else 0) + 18 + 10
    cartao = Image.new("RGB", (canvas_w, corpo_fim + rodape_h), COR_FUNDO)
    draw = ImageDraw.Draw(cartao)
    draw.rectangle((0, 0, canvas_w, 118), fill=cor)
    draw.text((MARGEM, 59), titulo, font=f_titulo, fill=(255, 255, 255), anchor="lm")
    for y_faixa, titulo_secao, cor_secao in faixas:
        draw.rounded_rectangle((MARGEM, y_faixa, canvas_w - MARGEM, y_faixa + BANDA), radius=14, fill=cor_secao)
        draw.text((MARGEM + 26, y_faixa + BANDA // 2), titulo_secao, font=f_secao, fill=(255, 255, 255), anchor="lm")
    for x, y_tira, tira, inicio in posicoes:
        if y_tira > inicio:  # separador entre colaboradores empilhados na mesma coluna
            draw.line((x, y_tira - 12, x + col_largura, y_tira - 12), fill=COR_LINHA, width=3)
        cartao.paste(tira, (x, y_tira))

    y = corpo_fim
    draw.line((MARGEM, y, canvas_w - MARGEM, y), fill=COR_LINHA, width=3)
    y += 22
    quando = _maiusculo(dados.get("quando")) or TimeService.now_local().strftime("%d/%m/%Y ÀS %H:%M")
    draw.text((MARGEM, y), quando, font=f_rodape_b, fill=COR_TEXTO)
    draw.text((canvas_w - MARGEM, y), "GALINT", font=f_rodape_b, fill=cor, anchor="ra")
    y += 36
    quem = _maiusculo(dados.get("registrado_por"))
    if quem:
        draw.text((MARGEM, y), f"REGISTRADO POR: {quem}", font=f_rodape, fill=COR_SUAVE)
        y += 36
    y += 18
    draw.rectangle((0, y - 8, canvas_w, y), fill=cor)

    saida = BytesIO()
    cartao.crop((0, 0, canvas_w, y)).save(saida, "PNG", optimize=True)
    return saida.getvalue()


def _pasta() -> Path:
    pasta = Path(current_app.instance_path) / "cartoes"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def guardar(dados: dict[str, Any]) -> str:
    """Desenha, guarda em instance/cartoes e devolve o nome (32 hex). Os de mais de 2 dias são apagados."""
    pasta = _pasta()
    limite = time.time() - GUARDAR_POR_SEGUNDOS
    for antigo in pasta.glob("*.png"):
        try:
            if antigo.stat().st_mtime < limite:
                antigo.unlink()
        except OSError:
            pass
    nome = uuid.uuid4().hex
    (pasta / f"{nome}.png").write_bytes(desenhar(dados))
    return nome


def caminho(nome: str) -> Path | None:
    if not _NOME_ARQUIVO.match(str(nome or "")):
        return None
    arquivo = _pasta() / f"{nome}.png"
    return arquivo if arquivo.is_file() else None
