"""Saídas de teste gravadas no banco de produção por um script manual (07/12/2026).

Pedido do usuário (print do card de custódia do Dashboard: RONALDO com a BOMBA SAPO 400W, "1 dia"): "ninguém retirou isso
por essa semana". Erro que originou: `scripts/tests/test_ferramenta.py` tem nome de teste e, ao ser só importado (descoberta
de testes do pytest, painel de testes do VS Code), cria uma Saida de ferramenta para o primeiro administrador, com a
observação "TESTE DE NOTIFICACAO FERRAMENTA", direto na tabela (sem o razão). Foram 9 entre 24/01 e 05/12/2026 (8 da
bomba no RONALDO). Cada "Baixar / devolver" dessas saídas pelo Dashboard pôs +1 no razão: a bomba chegou a saldo 8.

Excluir: apaga as saídas de teste e as devoluções que as fecharam, e acerta o razão com um ajuste por movimento que elas
deixaram (referência "correcao_registro_teste"), como na correção da saída em dobro. A devolução entra no par quando é do
mesmo item, do titular da saída de teste (matrícula, ou "Retirado por: <nome>" quando outra pessoa devolveu) e a última
retirada desse titular antes dela é de teste. Só administrador; o resto do histórico não muda.

09/12/2026 (print do usuário: "Erro ao excluir registros de teste: ... ForeignKeyViolation ... telegram_outbox_inventario_
evento_id_fkey"): as mensagens do Telegram (telegram_outbox, telegram_notifications) e o material_inventario apontam para a
saída ou a devolução, e o PostgreSQL recusou apagar (nada mudou). O teste rodava em SQLite sem checar chave estrangeira.
Agora o vínculo é solto antes (a mensagem fica no histórico) e a que ainda não saiu vira "dead", para não ser enviada.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import or_

from ..extensions import db
from ..models import (
    InventarioEvento,
    Item,
    MaterialInventario,
    RetiradaFerramenta,
    Saida,
    StockMovement,
    TelegramNotification,
    TelegramOutbox,
    Usuario,
)

MARCADOR = "TESTE DE NOTIFICACAO FERRAMENTA"
REFERENCIA = "correcao_registro_teste"  # stock_movements.reference_type (até 50)
FONTE = "registro_teste"  # operation_logs.source tem 20 caracteres
_TIPOS_DEVOLUCAO = ("devolucao_ferramenta", "devolucao_material", "quebra_ferramenta", "reparo_ferramenta")
_RETIRADO_POR = re.compile(r"^\s*Retirado por:\s*(.+?)\s*\|", re.IGNORECASE)
_TIPOS_SAIDA = ("saida", "legacy_movimento", "movements_saida_multipla", "api_mobile_retirar", "api_mobile_retirar_multipla")


def _titular_do_evento(evento: InventarioEvento, matricula_por_nome: dict[str, str]) -> str:
    achado = _RETIRADO_POR.match(str(evento.descricao or ""))
    if achado:
        matricula = matricula_por_nome.get(achado.group(1).strip().upper())
        if matricula:
            return matricula
    return str(evento.matricula or "")


def levantar() -> dict[str, Any]:
    """O que seria excluído, sem mexer em nada."""
    saidas = Saida.query.filter(Saida.observacao == MARCADOR).order_by(Saida.data_saida, Saida.id_saida).all()
    if not saidas:
        return {"saidas": [], "eventos": [], "movimentos": []}
    codigos = sorted({s.codigo_item for s in saidas if s.codigo_item})
    titulares = {s.matricula for s in saidas if s.matricula}
    matricula_por_nome = {
        str(u.nome or "").strip().upper(): u.matricula
        for u in Usuario.query.filter(Usuario.matricula.in_(titulares)).all()
    }
    inicio = min(s.data_saida for s in saidas)

    # Aberturas (saída ou retirada) por titular e item: a última antes da devolução diz de quem ela é.
    aberturas: dict[tuple[str, str], list[tuple[datetime, bool]]] = {}
    for s in Saida.query.filter(Saida.codigo_item.in_(codigos), Saida.matricula.in_(titulares)).all():
        aberturas.setdefault((s.matricula, s.codigo_item), []).append((s.data_saida, s.observacao == MARCADOR))
    for r in RetiradaFerramenta.query.filter(RetiradaFerramenta.codigo_item.in_(codigos), RetiradaFerramenta.matricula.in_(titulares)).all():
        if r.data_retirada:
            aberturas.setdefault((r.matricula, r.codigo_item), []).append((r.data_retirada, False))

    eventos = []
    candidatos = (
        InventarioEvento.query
        .filter(InventarioEvento.codigo_item.in_(codigos), InventarioEvento.tipo.in_(_TIPOS_DEVOLUCAO),
                InventarioEvento.data_evento >= inicio)
        .order_by(InventarioEvento.data_evento)
        .all()
    )
    for evento in candidatos:
        titular = _titular_do_evento(evento, matricula_por_nome)
        anteriores = [a for a in aberturas.get((titular, evento.codigo_item), []) if a[0] <= evento.data_evento]
        if anteriores and max(anteriores)[1]:
            eventos.append(evento)

    ids_eventos = [str(e.id_evento) for e in eventos]
    ids_saidas = [str(s.id_saida) for s in saidas]
    movimentos = []
    if ids_eventos:
        movimentos += StockMovement.query.filter(
            StockMovement.reference_type.in_(("tool_custody_service", "inventario_evento")),
            StockMovement.reference_id.in_(ids_eventos),
        ).all()
    movimentos += StockMovement.query.filter(
        StockMovement.reference_type.in_(_TIPOS_SAIDA), StockMovement.reference_id.in_(ids_saidas),
    ).all()
    ja_corrigidos = {
        m.reference_id for m in StockMovement.query.filter(StockMovement.reference_type == REFERENCIA).all()
    }
    movimentos = [m for m in movimentos if f"mov:{m.id}" not in ja_corrigidos]
    return {"saidas": saidas, "eventos": eventos, "movimentos": movimentos}


def _soltar_vinculos(ids_saidas: list[int], ids_eventos: list[int]) -> None:
    """Tira das mensagens e do material_inventario a saída/devolução que vai ser apagada (sem isso o banco recusa)."""
    filtros = []
    if ids_saidas:
        filtros.append(TelegramOutbox.saida_id.in_(ids_saidas))
    if ids_eventos:
        filtros.append(TelegramOutbox.inventario_evento_id.in_(ids_eventos))
    if filtros:
        TelegramOutbox.query.filter(or_(*filtros), TelegramOutbox.status.in_(("pending", "failed"))).update(
            {TelegramOutbox.status: "dead", TelegramOutbox.last_error: "Registro de teste excluído"},
            synchronize_session=False,
        )
    if ids_saidas:
        TelegramOutbox.query.filter(TelegramOutbox.saida_id.in_(ids_saidas)).update(
            {TelegramOutbox.saida_id: None}, synchronize_session=False
        )
        TelegramNotification.query.filter(TelegramNotification.saida_id.in_(ids_saidas)).update(
            {TelegramNotification.saida_id: None}, synchronize_session=False
        )
        MaterialInventario.query.filter(MaterialInventario.saida_id.in_(ids_saidas)).update(
            {MaterialInventario.saida_id: None}, synchronize_session=False
        )
    if ids_eventos:
        TelegramOutbox.query.filter(TelegramOutbox.inventario_evento_id.in_(ids_eventos)).update(
            {TelegramOutbox.inventario_evento_id: None}, synchronize_session=False
        )


def resumo() -> dict[str, Any]:
    achado = levantar()
    itens = {}
    for s in achado["saidas"]:
        itens.setdefault(s.codigo_item, {"codigo": s.codigo_item, "saidas": 0, "devolucoes": 0, "ajuste": 0.0})
        itens[s.codigo_item]["saidas"] += 1
    for e in achado["eventos"]:
        itens.setdefault(e.codigo_item, {"codigo": e.codigo_item, "saidas": 0, "devolucoes": 0, "ajuste": 0.0})
        itens[e.codigo_item]["devolucoes"] += 1
    for m in achado["movimentos"]:
        itens.setdefault(m.product_id, {"codigo": m.product_id, "saidas": 0, "devolucoes": 0, "ajuste": 0.0})
        itens[m.product_id]["ajuste"] -= float(m.quantity_base or 0.0)
    for linha in itens.values():
        item = db.session.get(Item, linha["codigo"])
        linha["descricao"] = item.descricao if item else linha["codigo"]
        linha["ajuste"] = round(linha["ajuste"], 6)
    return {
        "saidas": len(achado["saidas"]),
        "devolucoes": len(achado["eventos"]),
        "itens": sorted(itens.values(), key=lambda linha: linha["descricao"]),
    }


def excluir(*, matricula: str | None) -> dict[str, Any]:
    """Apaga as saídas de teste e as devoluções delas e acerta o razão. Erro se não houver nada."""
    from .inventory import inventory_service
    from .inventory_engine import inventory_engine

    antes = resumo()
    achado = levantar()
    if not achado["saidas"]:
        raise ValueError("Não há saída de teste para excluir.")
    tocados: set[str] = set()
    for movimento in achado["movimentos"]:
        quantidade = -float(movimento.quantity_base or 0.0)
        if abs(quantidade) < 1e-9:
            continue
        inventory_engine.register_adjustment(
            product_id=movimento.product_id,
            quantity=quantidade,
            from_unit=movimento.unit_base or "un",
            metadata={
                "source": FONTE,
                "channel": "estoque",
                "reference_type": REFERENCIA,
                "reference_id": f"mov:{movimento.id}",
                "user_id": matricula,
                "matricula": matricula,
                "observacao": "Registro de teste excluído",
            },
            commit=False,
            write_audit=True,
        )
        tocados.add(movimento.product_id)
    _soltar_vinculos([s.id_saida for s in achado["saidas"]], [e.id_evento for e in achado["eventos"]])
    for evento in achado["eventos"]:
        db.session.delete(evento)
    for saida in achado["saidas"]:
        tocados.add(saida.codigo_item)
        db.session.delete(saida)
    db.session.commit()
    for codigo in tocados:
        try:
            inventory_engine.sync_packaging_read_model(product_id=codigo, commit=True)
        except Exception:  # noqa: BLE001 - o saldo do razão já está certo
            db.session.rollback()
    inventory_service.invalidate_realtime_views()
    return antes
