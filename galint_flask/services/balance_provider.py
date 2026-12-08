from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import func

from ..extensions import db
from ..models import Entrada, InventarioEvento, Item, Saida, StockBalance, stock_balance_supports_read_model_ready
from .legacy_stock_normalizer import (
    build_normalized_legacy_movements,
    quantidades_convertidas_pelo_motor,
    resolve_canonical_unit,
    resolve_packaging_factor,
)


@dataclass(slots=True)
class BalanceSnapshot:
    product_id: str
    quantity_base: float
    unit_base: str | None
    source: str
    migrated: bool


# Saldos já calculados em lote para o bloco atual (ver BalanceProvider.prefetched_balances).
_PREFETCHED_BALANCES: ContextVar[dict[str, BalanceSnapshot] | None] = ContextVar(
    "galint_prefetched_balances",
    default=None,
)


class BalanceProvider:
    """Centraliza leitura de saldo durante a migração para ledger."""

    @contextmanager
    def prefetched_balances(self, items: Iterable[Item]) -> Iterator[dict[str, BalanceSnapshot]]:
        """Calcula o saldo de vários itens de uma vez e o usa em get_balance dentro do bloco.

        Listas que percorrem o estoque inteiro (app, resumo, soma do estoque) chamavam
        get_balance item a item: ~20 consultas por item. Em lote são ~100 no total, com o mesmo
        resultado. Vale só dentro do `with` (e só nesta thread): ao sair, o saldo volta a ser
        lido do banco, então nada fica guardado velho depois de uma gravação.
        """
        by_id = {item.codigo_item: item for item in items if getattr(item, "codigo_item", None)}
        snapshots = self.get_balances(list(by_id), items_by_id=by_id) if by_id else {}
        token = _PREFETCHED_BALANCES.set(snapshots)
        try:
            yield snapshots
        finally:
            _PREFETCHED_BALANCES.reset(token)

    @staticmethod
    def _should_prefer_stock_balance_for_nf_origin(item: Item | None, balance: StockBalance | None) -> bool:
        if item is None or balance is None:
            return False
        origem = (getattr(item, "pre_cadastro_origem", "") or "").strip().lower()
        if origem != "nf":
            return False
        try:
            canonical_unit = (resolve_canonical_unit(item) or "").strip().lower()
            packaging_factor = float(resolve_packaging_factor(item) or 0.0)
            if (
                canonical_unit in {"un", "par"}
                and 0 < packaging_factor <= 1.0
                and BalanceProvider._has_legacy_history(item.codigo_item)
            ):
                return False
        except Exception:
            pass
        return True

    @staticmethod
    def get_balances(product_ids: list[str], *, items_by_id: dict[str, Item] | None = None) -> dict[str, BalanceSnapshot]:
        normalized_ids = []
        seen_ids: set[str] = set()
        for raw_product_id in product_ids:
            product_id = (raw_product_id or "").strip()
            if product_id and product_id not in seen_ids:
                seen_ids.add(product_id)
                normalized_ids.append(product_id)

        if not normalized_ids:
            return {}

        item_lookup = dict(items_by_id or {})
        missing_ids = [product_id for product_id in normalized_ids if product_id not in item_lookup]
        if missing_ids:
            rows = Item.query.filter(Item.codigo_item.in_(missing_ids)).all()
            item_lookup.update({item.codigo_item: item for item in rows if item.codigo_item})

        balance_rows = {
            row.product_id: row
            for row in StockBalance.query.filter(StockBalance.product_id.in_(normalized_ids)).all()
        }

        migrated_ids: set[str] = set()
        if stock_balance_supports_read_model_ready():
            migrated_ids = {
                product_id
                for product_id, row in balance_rows.items()
                if bool(getattr(row, "read_model_ready", False))
            }

        migrated_ids.update(
            product_id
            for product_id, row in balance_rows.items()
            if BalanceProvider._should_prefer_stock_balance_for_nf_origin(item_lookup.get(product_id), row)
        )

        legacy_candidate_ids = [product_id for product_id in normalized_ids if product_id not in migrated_ids]
        legacy_history_ids: set[str] = set()
        legacy_balances: dict[str, float] = {}

        if legacy_candidate_ids:
            for model in (Entrada, Saida, InventarioEvento):
                rows = (
                    db.session.query(model.codigo_item)
                    .filter(model.codigo_item.in_(legacy_candidate_ids))
                    .distinct()
                    .all()
                )
                legacy_history_ids.update(codigo for (codigo,) in rows if codigo)

            if legacy_history_ids:
                entries_by_product: dict[str, list[Entrada]] = defaultdict(list)
                exits_by_product: dict[str, list[Saida]] = defaultdict(list)
                events_by_product: dict[str, list[InventarioEvento]] = defaultdict(list)

                for entry in (
                    Entrada.query
                    .filter(Entrada.codigo_item.in_(legacy_history_ids))
                    .order_by(Entrada.data_entrada.asc(), Entrada.id_entrada.asc())
                    .all()
                ):
                    if entry.codigo_item:
                        entries_by_product[entry.codigo_item].append(entry)

                for exit_row in (
                    Saida.query
                    .filter(Saida.codigo_item.in_(legacy_history_ids))
                    .order_by(Saida.data_saida.asc(), Saida.id_saida.asc())
                    .all()
                ):
                    if exit_row.codigo_item:
                        exits_by_product[exit_row.codigo_item].append(exit_row)

                for event in (
                    InventarioEvento.query
                    .filter(InventarioEvento.codigo_item.in_(legacy_history_ids))
                    .order_by(InventarioEvento.data_evento.asc(), InventarioEvento.id_evento.asc())
                    .all()
                ):
                    if event.codigo_item:
                        events_by_product[event.codigo_item].append(event)

                # Quantidade convertida pelo motor para as saídas/entradas marcadas (08/12/2026), numa consulta só.
                motor_por_produto = quantidades_convertidas_pelo_motor(list(legacy_history_ids))
                for product_id in legacy_history_ids:
                    item = item_lookup.get(product_id)
                    if item is None:
                        legacy_balances[product_id] = 0.0
                        continue
                    legacy_balances[product_id] = float(sum(
                        movement.quantity_base
                        for movement in build_normalized_legacy_movements(
                            item,
                            entries=entries_by_product.get(product_id, []),
                            exits=exits_by_product.get(product_id, []),
                            events=events_by_product.get(product_id, []),
                            quantidades_do_motor=motor_por_produto.get(product_id, {}),
                        )
                    ))

        snapshots: dict[str, BalanceSnapshot] = {}
        for product_id in normalized_ids:
            item = item_lookup.get(product_id)
            unit_base = BalanceProvider._resolve_unit_base(item) if item else None

            if product_id in migrated_ids:
                balance = balance_rows.get(product_id)
                snapshots[product_id] = BalanceSnapshot(
                    product_id=product_id,
                    quantity_base=float(balance.quantity_base if balance else 0.0),
                    unit_base=unit_base,
                    source="stock_balance",
                    migrated=True,
                )
                continue

            if product_id in legacy_history_ids:
                snapshots[product_id] = BalanceSnapshot(
                    product_id=product_id,
                    quantity_base=float(legacy_balances.get(product_id, 0.0)),
                    unit_base=unit_base,
                    source="legacy",
                    migrated=False,
                )
                continue

            balance = balance_rows.get(product_id)
            if balance is not None:
                snapshots[product_id] = BalanceSnapshot(
                    product_id=product_id,
                    quantity_base=float(balance.quantity_base or 0.0),
                    unit_base=unit_base,
                    source="stock_balance_pending_cutover",
                    migrated=False,
                )
                continue

            snapshots[product_id] = BalanceSnapshot(
                product_id=product_id,
                quantity_base=0.0,
                unit_base=unit_base,
                source="legacy",
                migrated=False,
            )

        return snapshots

    @staticmethod
    def _has_legacy_history(product_id: str) -> bool:
        product_id = (product_id or "").strip()
        if not product_id:
            return False
        return bool(
            db.session.query(Entrada.codigo_item)
            .filter(Entrada.codigo_item == product_id)
            .first()
            or db.session.query(Saida.codigo_item)
            .filter(Saida.codigo_item == product_id)
            .first()
            or db.session.query(InventarioEvento.codigo_item)
            .filter(InventarioEvento.codigo_item == product_id)
            .first()
        )

    @staticmethod
    def is_product_migrated(product_id: str) -> bool:
        product_id = (product_id or "").strip()
        if not product_id:
            return False
        if not stock_balance_supports_read_model_ready():
            return False
        return (
            db.session.query(StockBalance.product_id)
            .filter(
                StockBalance.product_id == product_id,
                StockBalance.read_model_ready.is_(True),
            )
            .first()
            is not None
        )

    @staticmethod
    def get_balance(product_id: str, *, item: Item | None = None) -> BalanceSnapshot:
        product_id = (product_id or "").strip()
        if not product_id:
            raise ValueError("product_id é obrigatório")

        prefetched = _PREFETCHED_BALANCES.get()
        if prefetched:
            snapshot = prefetched.get(product_id)
            if snapshot is not None:
                return snapshot

        item = item or Item.query.get(product_id)
        if not item:
            raise ValueError("Produto não encontrado")

        balance = StockBalance.query.get(product_id)
        if BalanceProvider.is_product_migrated(product_id) or BalanceProvider._should_prefer_stock_balance_for_nf_origin(item, balance):
            quantity = float(balance.quantity_base if balance else 0.0)
            unit_base = BalanceProvider._resolve_unit_base(item)
            return BalanceSnapshot(
                product_id=product_id,
                quantity_base=quantity,
                unit_base=unit_base,
                source="stock_balance" if BalanceProvider.is_product_migrated(product_id) else "stock_balance_nf_origin",
                migrated=BalanceProvider.is_product_migrated(product_id),
            )

        quantity = BalanceProvider._get_legacy_balance(product_id)
        unit_base = BalanceProvider._resolve_unit_base(item)
        if not BalanceProvider._has_legacy_history(product_id):
            if balance is not None:
                return BalanceSnapshot(
                    product_id=product_id,
                    quantity_base=float(balance.quantity_base or 0.0),
                    unit_base=unit_base,
                    source="stock_balance_pending_cutover",
                    migrated=False,
                )
        return BalanceSnapshot(
            product_id=product_id,
            quantity_base=quantity,
            unit_base=unit_base,
            source="legacy",
            migrated=False,
        )

    @staticmethod
    def _get_legacy_balance(product_id: str) -> float:
        item = Item.query.get(product_id)
        if item is None:
            return 0.0
        return float(sum(movement.quantity_base for movement in build_normalized_legacy_movements(item)))

    @staticmethod
    def _resolve_unit_base(item: Item) -> str | None:
        canonical_unit = resolve_canonical_unit(item)
        if canonical_unit:
            return canonical_unit

        base_unit = next((unit for unit in item.product_units if unit.is_base and unit.active), None)
        if base_unit:
            return base_unit.unit_code
        return (item.unidade or "").strip() or None


balance_provider = BalanceProvider()
