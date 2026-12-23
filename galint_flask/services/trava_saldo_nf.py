"""Trava do saldo pela NF (23/12/2026).

Pedido do usuário, com o print do TECHPLUS TOP 1000 18KG (NF de 5 unidades e 90 no Editar item): "o que for cadastrado
via NF é a quantidade que tem que ser em editar item. tempos que ter uma trava para isso ... se tentarmos colocar um
valor maior ou menor <10, >10 o sistema busca na NF se a quantidade bate" e "depois que salva é só retirada e devolução
que muda alguma coisa."

Regra: o item que entrou por documento (NF, cupom ou nota interna dos Documentos Fiscais) só aceita no ajuste manual
(Editar item → Ajustar quantidade, modal da contagem, conferência do app) o saldo que já tem ou o que bate com a NF.
"Bate com a NF" = o que havia antes da primeira entrada por documento + as entradas + as retiradas e devoluções + as
correções de defeito feitas pelo sistema; os ajustes manuais feitos depois da primeira NF não contam. Qualquer outro
valor é recusado com o motivo (a NF, a data e as contas).
"""
from __future__ import annotations

from typing import Any

from ..extensions import db
from ..models import Item, StockMovement

TOLERANCIA = 1e-6
# Ajustes feitos à mão (contagem, "CORREÇÃO", modal, app). Correções de defeito gravadas pelo sistema têm referência
# própria (correcao_saida_dobrada, correcao_entrada_em_caixa, entrada_documento_item_repair...) e contam.
_AJUSTE_MANUAL = {"admin_balance_override", "manual_correction", "ajuste_manual_assistido"}
# Ajustes de admin_balance_override que o sistema gravou ao trocar a embalagem ou ao consertar o razão: contam.
_MOTIVOS_DO_SISTEMA = ("reclassificacao_embalagem", "correcao_embalagem", "fase 2", "ledger")


def _manual(movimento: StockMovement) -> bool:
    if movimento.movement_type != "ajuste" or movimento.reference_type not in _AJUSTE_MANUAL:
        return False
    meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
    motivo = str(meta.get("reason") or meta.get("motivo") or "").strip().lower()
    return not any(chave in motivo for chave in _MOTIVOS_DO_SISTEMA)


def saldo_pela_nf(codigo: str) -> dict[str, Any] | None:
    """As contas do saldo pela NF, ou None quando o item nunca entrou por documento (sem trava)."""
    movimentos = (
        StockMovement.query.filter(StockMovement.product_id == codigo)
        .order_by(StockMovement.created_at.asc(), StockMovement.id.asc())
        .all()
    )
    primeira = next(
        (indice for indice, mov in enumerate(movimentos)
         if mov.movement_type == "entrada" and mov.reference_type == "entrada_documento_item"),
        None,
    )
    if primeira is None:
        return None
    contas = {"antes": 0.0, "entradas": 0.0, "retiradas": 0.0, "devolucoes": 0.0, "correcoes": 0.0, "ajustes_manuais": 0.0}
    for mov in movimentos[:primeira]:
        contas["antes"] += float(mov.quantity_base or 0.0)
    for mov in movimentos[primeira:]:
        quantidade = float(mov.quantity_base or 0.0)
        if _manual(mov):
            contas["ajustes_manuais"] += quantidade
        elif mov.movement_type == "entrada":
            contas["entradas"] += quantidade
        elif mov.movement_type == "saida":
            contas["retiradas"] += quantidade
        elif mov.movement_type == "devolucao":
            contas["devolucoes"] += quantidade
        else:
            contas["correcoes"] += quantidade
    contas["saldo"] = round(contas["antes"] + contas["entradas"] + contas["retiradas"] + contas["devolucoes"] + contas["correcoes"], 6)
    return contas


def _texto(valor: float, item: Item | None) -> str:
    from .operation_visual_payload import OperationVisualPayloadService

    try:
        texto = OperationVisualPayloadService.format_balance_display(valor, item)
    except Exception:  # noqa: BLE001 - a mensagem sai mesmo sem a unidade
        texto = None
    if not texto:
        texto = f"{valor:.3f}".rstrip("0").rstrip(".").replace(".", ",") or "0"
    return str(texto).upper()


def _nfs(codigo: str) -> str:
    from .stock_count_service import ultimas_entradas

    try:
        entradas = ultimas_entradas(codigo)
    except Exception:  # noqa: BLE001
        return ""
    partes = []
    for nf in entradas:
        numero = str(nf.get("numero") or "").strip()
        if not numero:
            continue
        data = f" DE {nf['data_display']}" if nf.get("data_display") else ""
        quantidade = f": {str(nf['quantidade_display']).upper()}" if nf.get("quantidade_display") else ""
        partes.append(f"{numero}{data}{quantidade}")
    if not partes:
        return ""
    return ("NFS " if len(partes) > 1 else "NF ") + "; ".join(partes)


def conferir(codigo: str, novo_saldo: float, saldo_atual: float) -> None:
    """Recusa (ValueError com o motivo) o saldo manual que não bate com a NF. Sem NF, ou saldo igual, passa."""
    if abs(float(novo_saldo) - float(saldo_atual)) <= TOLERANCIA:
        return
    contas = saldo_pela_nf(codigo)
    if contas is None or abs(float(novo_saldo) - contas["saldo"]) <= TOLERANCIA:
        return
    item = db.session.get(Item, codigo)
    origem = _nfs(codigo) or "NF"
    partes = [f"NÃO ALTERADO: {origem}."]
    if abs(contas["antes"]) > TOLERANCIA:
        partes.append(f"ANTES DA NF: {_texto(contas['antes'], item)}.")
    partes.append(
        f"ENTRARAM {_texto(contas['entradas'], item)}, SAÍRAM {_texto(abs(contas['retiradas']), item)}"
        f" E VOLTARAM {_texto(contas['devolucoes'], item)}."
    )
    partes.append(f"PELA NF O SALDO É {_texto(contas['saldo'], item)}; DIGITADO {_texto(float(novo_saldo), item)}.")
    partes.append("SÓ RETIRADA E DEVOLUÇÃO MUDAM O SALDO.")
    raise ValueError(" ".join(partes))
