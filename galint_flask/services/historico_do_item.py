"""Movimentações recentes do item com unidade, ajustes e NF (08/12/2026).

Pedido do usuário, com o histórico da FITA ISOLANTE SCOTCH 20M: "o apk diz que temos 31 rolos + 16 metros mais nas nf
diz diferente e as saídas diz outra coisa... verifica detalhadamente". A lista "Movimentações Recentes" mostrava "1"
para 1 rolo (07/12, FABRÍCIO) e para 1 metro (08/12, ISAQUE), e não trazia ajustes, contagens nem a entrada da NF
lançada pelo documento fiscal (o +418 de 19/08 e os 20 rolos da NF 2418474 não apareciam): não dava para conferir o
saldo pela tela. Aqui cada linha ganha o texto da quantidade com a unidade convertida pelo motor ("1 ROLO (20 M)") e
entram os ajustes/devoluções (inventario_eventos), a entrada da NF e a correção de saída em dobro.
"""
from __future__ import annotations

import re
from typing import Any

from ..extensions import db
from ..models import DocumentoEntradaEstoqueItem, InventarioEvento, Item, StockMovement, Usuario
from .legacy_stock_normalizer import resolve_canonical_unit

_NOMES = {
    "rolo": ("ROLO", "ROLOS"), "pacote": ("PACOTE", "PACOTES"), "caixa": ("CAIXA", "CAIXAS"), "lata": ("LATA", "LATAS"),
    "balde": ("BALDE", "BALDES"), "bombona": ("BOMBONA", "BOMBONAS"), "saco": ("SACO", "SACOS"), "fardo": ("FARDO", "FARDOS"),
    "galao": ("GALÃO", "GALÕES"), "par": ("PAR", "PARES"), "pares": ("PAR", "PARES"), "unidade": ("UN", "UN"),
    "unidades": ("UN", "UN"), "un": ("UN", "UN"), "und": ("UN", "UN"), "peca": ("PEÇA", "PEÇAS"), "metro": ("M", "M"),
    "metros": ("M", "M"), "m": ("M", "M"), "cm": ("CM", "CM"), "centimetro": ("CM", "CM"), "litro": ("L", "L"),
    "litros": ("L", "L"), "l": ("L", "L"), "ml": ("ML", "ML"), "kg": ("KG", "KG"), "quilo": ("KG", "KG"),
    "quilos": ("KG", "KG"), "g": ("G", "G"),
}
_TIPOS_DE_EVENTO = {
    "ajuste_admin_saldo": "Ajuste de saldo",
    "ajuste_estoque": "Ajuste",
    "devolucao_material": "Devolução",
    "devolucao_ferramenta": "Devolução",
    "devolucao_ferramenta_cancelada": "Devolução cancelada",
    "quebra_ferramenta": "Perda/quebra",
    "reparo_ferramenta": "Reparo",
    "perda": "Perda",
}
# Eventos gravados já na unidade base (os demais podem ter o número em embalagem, de antes das unidades configuradas).
_EVENTOS_NA_BASE = {"ajuste_admin_saldo", "devolucao_material"}
_EXIBIDO_RE = re.compile(r"exibido\s+(-?[0-9]+(?:\.[0-9]+)?)\s*->\s*(-?[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_DE_PARA_RE = re.compile(r"de\s+(-?[0-9]+(?:\.[0-9]+)?)\s+para\s+(-?[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_MOTIVO_RE = re.compile(r"\[([^\]]{3,80})\]")
_MATRICULA_SISTEMA = "0000000000000"


def _numero(valor: float) -> str:
    texto = f"{float(valor):.3f}".rstrip("0").rstrip(".")
    return (texto or "0").replace(".", ",")


def _nome_da_unidade(codigo: str | None, quantidade: float) -> str:
    chave = (codigo or "").strip().lower()
    if not chave:
        return ""
    singular, plural = _NOMES.get(chave, (chave.upper(), chave.upper()))
    return singular if abs(abs(float(quantidade)) - 1.0) <= 1e-9 else plural


def texto_da_quantidade(digitada: float, unidade_digitada: str | None, base: float | None, unidade_base: str | None) -> str:
    """"1 ROLO (20 M)" quando a unidade digitada é outra; "2 M" quando é a base."""
    nome = _nome_da_unidade(unidade_digitada, digitada)
    principal = f"{_numero(abs(digitada))} {nome}".strip()
    if base is None:
        return principal
    nome_base = _nome_da_unidade(unidade_base, base)
    if nome_base and nome_base != nome and abs(abs(float(base)) - abs(float(digitada))) > 1e-6:
        return f"{principal} ({_numero(abs(base))} {nome_base})"
    if not nome and nome_base:
        return f"{_numero(abs(base))} {nome_base}"
    return principal


def _do_motor(movimento: StockMovement, unidade_base: str) -> str:
    meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
    base = abs(float(movimento.quantity_base or 0.0))
    try:
        digitada = float(meta.get("input_quantity")) if meta.get("input_quantity") is not None else None
    except (TypeError, ValueError):
        digitada = None
    if digitada is None:
        return texto_da_quantidade(base, unidade_base, None, None)
    return texto_da_quantidade(digitada, str(meta.get("input_unit") or ""), base, unidade_base)


def _detalhe_do_evento(evento: InventarioEvento) -> str | None:
    descricao = (evento.descricao or "").strip()
    if not descricao:
        return None
    partes = []
    motivo = _MOTIVO_RE.search(descricao)
    if motivo:
        partes.append(motivo.group(1).strip())
    par = _EXIBIDO_RE.search(descricao) or _DE_PARA_RE.search(descricao)
    if par:
        partes.append(f"de {_numero(float(par.group(1)))} para {_numero(float(par.group(2)))}")
    if not partes:
        partes.append(descricao[:80])
    return ": ".join(partes).upper()


def detalhar(codigo: str, movimentos: list[dict[str, Any]], limit: int) -> None:
    """Completa (no lugar) a lista de entradas/saídas antigas montada por list_item_movements."""
    item = db.session.get(Item, codigo)
    if item is None:
        return
    unidade_base = resolve_canonical_unit(item) or ""

    ids_por_tipo = {"Saída": [], "Entrada": []}
    for registro in movimentos:
        if registro.get("tipo") in ids_por_tipo and registro.get("id") is not None:
            ids_por_tipo[registro["tipo"]].append(str(registro["id"]))
    referencias = ids_por_tipo["Saída"] + ids_por_tipo["Entrada"]
    do_motor: dict[tuple[str, str], StockMovement] = {}
    if referencias:
        for movimento in (
            StockMovement.query
            .filter(StockMovement.product_id == codigo, StockMovement.reference_id.in_(referencias))
            .order_by(StockMovement.id.asc())
            .all()
        ):
            meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
            if meta.get("source") == "ledger_backfill":
                continue  # reconstrução antiga: o fator nem sempre foi aplicado (13703: 1 rolo = -1)
            tipo = "Saída" if movimento.movement_type == "saida" else "Entrada"
            if tipo == "Entrada" and movimento.reference_type == "entrada_documento_item":
                continue
            do_motor.setdefault((tipo, str(movimento.reference_id)), movimento)
    for registro in movimentos:
        movimento = do_motor.get((registro.get("tipo"), str(registro.get("id"))))
        if movimento is not None:
            registro["quantidade_texto"] = _do_motor(movimento, unidade_base)

    nomes: dict[str, str] = {}

    def _nome(matricula: str | None) -> str:
        chave = str(matricula or "").strip()
        if not chave:
            return "—"
        if chave == _MATRICULA_SISTEMA:
            return "SISTEMA"
        if chave not in nomes:
            usuario = db.session.get(Usuario, chave)
            nomes[chave] = (usuario.nome if usuario and usuario.nome else chave)
        return nomes[chave]

    for evento in (
        InventarioEvento.query
        .filter(InventarioEvento.codigo_item == codigo)
        .order_by(InventarioEvento.data_evento.desc(), InventarioEvento.id_evento.desc())
        .limit(limit)
        .all()
    ):
        tipo_evento = (evento.tipo or "").strip().lower()
        quantidade = float(evento.quantidade or 0.0)
        sinal = "-" if quantidade < 0 else "+"
        if tipo_evento == "devolucao_ferramenta_cancelada":
            sinal = ""
        unidade = _nome_da_unidade(unidade_base, quantidade) if tipo_evento in _EVENTOS_NA_BASE else ""
        movimentos.append({
            "id": f"evento-{evento.id_evento}",
            "tipo": _TIPOS_DE_EVENTO.get(tipo_evento, (evento.tipo or "Ajuste").replace("_", " ").capitalize()),
            "quantidade": abs(quantidade),
            "quantidade_texto": f"{sinal}{_numero(abs(quantidade))} {unidade}".strip(),
            "detalhe": _detalhe_do_evento(evento),
            "data": evento.data_evento,
            "responsavel": _nome(evento.matricula),
        })

    # Entrada da NF pelo documento fiscal (não grava linha em `entradas`) e correção de saída em dobro (só no razão).
    linhas_razao = (
        StockMovement.query
        .filter(
            StockMovement.product_id == codigo,
            StockMovement.reference_type.in_(("entrada_documento_item", "correcao_saida_dobrada")),
        )
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(limit)
        .all()
    )
    ids_documento = [int(m.reference_id) for m in linhas_razao
                     if m.reference_type == "entrada_documento_item" and str(m.reference_id or "").isdigit()]
    documentos = {
        linha.id_documento_item: linha
        for linha in (DocumentoEntradaEstoqueItem.query.filter(DocumentoEntradaEstoqueItem.id_documento_item.in_(ids_documento)).all()
                      if ids_documento else [])
    }
    for movimento in linhas_razao:
        meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
        if movimento.reference_type == "entrada_documento_item":
            linha = documentos.get(int(movimento.reference_id)) if str(movimento.reference_id or "").isdigit() else None
            if linha is not None and getattr(linha, "entrada_id", None):
                continue  # a entrada antiga dessa NF já está na lista
            numero = meta.get("numero_documento") or (linha.documento.numero_documento if linha is not None and linha.documento else None)
            tipo, detalhe = "Entrada", (f"NF {numero}" if numero else "NF")
        else:
            tipo, detalhe = "Correção", "SAÍDA EM DOBRO"
        movimentos.append({
            "id": f"razao-{movimento.id}",
            "tipo": tipo,
            "quantidade": abs(float(movimento.quantity_base or 0.0)),
            "quantidade_texto": ("+" if float(movimento.quantity_base or 0.0) >= 0 else "-") + _do_motor(movimento, unidade_base),
            "detalhe": detalhe,
            "data": movimento.created_at,
            "responsavel": _nome(meta.get("user_id") or meta.get("matricula")),
        })


def texto_do_razao(item: Item | None, movimento: StockMovement) -> str:
    """Texto da quantidade de uma linha do razão (lista sem entradas/saídas antigas)."""
    return _do_motor(movimento, (resolve_canonical_unit(item) if item is not None else "") or "")


__all__ = ["detalhar", "texto_da_quantidade", "texto_do_razao"]
