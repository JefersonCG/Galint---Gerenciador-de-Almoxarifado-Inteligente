"""Embalagens a conferir: itens com a unidade do estoque em desacordo com o cadastro (07/12/2026).

Pedido do usuário: "verifica porque a tinta está dando como rolo de um lado e litro do outro! Aproveita e veja se, há
mais desses erros de embalagens, por gentileza preciso que resolva." Aba EMBALAGEM do modal Itens zerados:

- BASE: a base configurada ficou "unidade" num item medido em litro/quilo/metro (TINTA PISO BRANCO: 36 no razão =
  2 latas de 18 L, mostrado como 36 UNIDADES). CORRIGIR troca o rótulo da base; o saldo não muda.
- ROLO: embalagem "rolo" em item de quilo/litro (REJUNTE ACRÍLICO AREIA 1KG como rolo de 100). Só o cadastro resolve.
- UNIDADE: cadastro em quilo/litro/metro e estoque em unidade, sem prova da medida (VIAPLUS 18KG em caixa). Cadastro.
- FERRAMENTA: ferramenta com litro/quilo no razão porque a medida do nome virava conteúdo (CAÇAMBA P/ TINTA 10L).
  O código não faz mais isso; o saldo precisa de contagem.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import Item, StockMovement
from ..utils.time_service import TimeService
from .legacy_stock_normalizer import (
    _extract_measure_from_text,
    _is_tool,
    _normalize_search_text,
    _normalize_simple_unit,
    resolve_canonical_unit,
    resolve_packaging_factor,
    stale_generic_base_unit,
)

_ROTULO = {"un": "UNIDADE", "l": "LITRO", "kg": "QUILO", "m": "METRO", "par": "PAR"}


def _rotulo(unidade: str | None) -> str:
    return _ROTULO.get(str(unidade or ""), str(unidade or "").upper())


def _motivos(item: Item, ferramentas_em_medida: set[str]) -> list[dict[str, str]]:
    base_atual = _normalize_simple_unit(resolve_canonical_unit(item)) or str(resolve_canonical_unit(item) or "")
    unidade_cadastro = _normalize_simple_unit(item.unidade)
    embalagem = (item.tipo_embalagem_novo or "").strip().lower()
    motivos = []
    alvo = stale_generic_base_unit(item)
    if alvo:
        motivos.append({"tipo": "base", "texto": f"ESTOQUE EM UNIDADE, CADASTRO EM {_rotulo(alvo)}"})
    if embalagem == "rolo" and unidade_cadastro in {"kg", "l"}:
        motivos.append({"tipo": "rolo", "texto": f"ROLO EM ITEM DE {_rotulo(unidade_cadastro)}"})
    elif not alvo and embalagem and unidade_cadastro in {"kg", "l", "m"} and base_atual == "un":
        motivos.append({"tipo": "unidade", "texto": f"CADASTRO EM {_rotulo(unidade_cadastro)}, ESTOQUE EM UNIDADE"})
    if item.codigo_item in ferramentas_em_medida:
        motivos.append({"tipo": "ferramenta", "texto": "FERRAMENTA CONTADA EM LITRO/QUILO"})
    return motivos


def _ferramentas_com_medida_no_razao(itens: list[Item]) -> set[str]:
    candidatas = [
        item.codigo_item for item in itens
        if _is_tool(item) and not (item.tipo_embalagem_novo or "").strip()
        and _extract_measure_from_text(_normalize_search_text(item.descricao)) is not None
    ]
    if not candidatas:
        return set()
    linhas = (
        db.session.query(StockMovement.product_id)
        .filter(StockMovement.product_id.in_(candidatas), StockMovement.unit_base.in_(("l", "kg")))
        .distinct()
        .all()
    )
    return {linha[0] for linha in linhas}


def levantar(saldos: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """Itens com problema, com o saldo do razão e o que fazer (corrigir, editar ou contar)."""
    itens = Item.query.options(selectinload(Item.product_units)).order_by(Item.descricao).all()
    ferramentas = _ferramentas_com_medida_no_razao(itens)
    marcados = [(item, motivos) for item in itens if (motivos := _motivos(item, ferramentas))]
    if saldos is None:
        from .balance_provider import balance_provider

        try:
            saldos = {c: float(s.quantity_base) for c, s in balance_provider.get_balances([i.codigo_item for i, _ in marcados]).items()}
        except Exception:
            saldos = {}
    linhas = []
    for item, motivos in marcados:
        tipos = {m["tipo"] for m in motivos}
        base = _normalize_simple_unit(resolve_canonical_unit(item)) or "un"
        alvo = stale_generic_base_unit(item)
        fator = float(resolve_packaging_factor(item) or 0.0)
        linhas.append({
            "codigo": item.codigo_item,
            "descricao": item.descricao,
            "categoria": item.categoria or "Sem categoria",
            "foto_path": item.foto_path,
            "ultima_edicao_em": TimeService.isoformat_utc(item.ultima_edicao_em),
            "saldo": round(float(saldos.get(item.codigo_item, 0.0)), 6),
            "unidade": _rotulo(alvo or base),
            "embalagem": (item.tipo_embalagem_novo or "").upper() or None,
            "fator": round(fator, 6) if fator > 0 else None,
            "motivos": motivos,
            "acao": "corrigir" if tipos == {"base"} else ("contar" if tipos == {"ferramenta"} else "editar"),
        })
    return linhas


def corrigir_base(codigo: str, *, por: str | None) -> dict[str, Any]:
    """Troca a base velha "unidade" pela medida do cadastro e acerta as conversões. O saldo não muda."""
    from .inventory import _sync_packaging_conversion_graph, inventory_service, replace_stale_generic_base_unit

    item = db.session.get(Item, codigo)
    if item is None:
        raise ValueError("Item não encontrado.")
    alvo = replace_stale_generic_base_unit(item)
    if not alvo:
        raise ValueError("A unidade deste item já está de acordo com o cadastro.")
    _sync_packaging_conversion_graph(item)
    item.ultima_edicao_em = TimeService.now_db()
    if por:
        item.ultima_edicao_por = str(por)[:100]
    db.session.commit()
    inventory_service.invalidate_realtime_views()
    return {"codigo": codigo, "descricao": item.descricao, "unidade": _rotulo(alvo)}


def corrigir_todos(*, por: str | None) -> list[dict[str, Any]]:
    """CORRIGIR TODOS: a base velha de todos os itens marcados com CORRIGIR, num commit só (07/12/2026).

    Pedido do usuário (MANGUEIRA LED ROLO C/100M em "Rolo" e "Unidade"): "corrija todos". Os itens de EDITAR e CONTAR
    ficam: precisam do cadastro ou da contagem.
    """
    from .inventory import _sync_packaging_conversion_graph, inventory_service, replace_stale_generic_base_unit

    itens = Item.query.options(selectinload(Item.product_units)).order_by(Item.descricao).all()
    agora = TimeService.now_db()
    corrigidos = []
    for item in itens:
        alvo = replace_stale_generic_base_unit(item)
        if not alvo:
            continue
        _sync_packaging_conversion_graph(item)
        item.ultima_edicao_em = agora
        if por:
            item.ultima_edicao_por = str(por)[:100]
        corrigidos.append({"codigo": item.codigo_item, "descricao": item.descricao, "unidade": _rotulo(alvo)})
    if not corrigidos:
        raise ValueError("Não há unidade para corrigir.")
    db.session.commit()
    inventory_service.invalidate_realtime_views()
    return corrigidos
