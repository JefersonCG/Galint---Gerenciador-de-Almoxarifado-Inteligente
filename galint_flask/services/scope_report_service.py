"""Serviço de geração de Relatório de Escopo - análise executiva multinível."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import func

from ..extensions import db
from ..models import DocumentoEntradaEstoqueItem, Entrada, FinanceLedgerEntry, InventarioEvento, Item, ItemPotentialSupplierQuote, Saida, StockBalance, StockMovement
from ..utils.report_branding import get_company_header_lines
from .escopo_painel_visual import FotosDosItens, criar_painel_visual, link_voltar, linha_depois_de, preparar_impressao
from .legacy_stock_normalizer import ignore_packaging_metadata_for_stock, quantidades_base_das_saidas, resolve_canonical_unit, resolve_packaging_factor
from .price_normalization import infer_document_quantity_unit_for_item, normalize_document_line, should_autofix_packaged_document_unit
from ..utils.time_service import TimeService


class ScopeReportService:
    """Geração de relatório executivo de escopo com visão financeira e timeline."""

    COLOR_HEADER = "0066CC"
    COLOR_HEADER_DARK = "1E3A8A"
    COLOR_SUBHEADER = "0F62FE"
    COLOR_LIGHT = "F6F8FC"
    COLOR_LIGHT_ALT = "EEF4FF"
    COLOR_PANEL = "E8F1FF"
    COLOR_WHITE = "FFFFFF"
    COLOR_TEXT = "0F172A"
    COLOR_MUTED = "475569"
    COLOR_SUCCESS = "15803D"
    COLOR_WARNING = "B45309"
    COLOR_DANGER = "B91C1C"
    COLOR_ALERT = "FEF3C7"
    ANALYSIS_TOLERANCE = 1e-6
    RANKING_CHART_WIDTH = 18.8
    RANKING_CHART_MIN_HEIGHT = 9.2
    RANKING_CHART_MAX_HEIGHT = 12.8
    TIMELINE_CHART_WIDTH = 18.2
    TIMELINE_CHART_HEIGHT = 9.4
    BORDER_THIN = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    @classmethod
    def generate_executive_scope_report(
        cls,
        category_names: str | list[str] | tuple[str, ...] | None = None,
        *,
        raiz_static: Path | None = None,
        gerado_por: str | None = None,
    ) -> BytesIO:
        """Gera relatório executivo completo de escopo.

        A primeira aba é o Painel Visual (cartões, navegação, gráficos e vitrine com foto); as fotos dos itens saem de
        `raiz_static` (a pasta static do app, se não vier) e aparecem também nas abas que listam itens.
        """
        if raiz_static is None:
            try:
                from flask import current_app

                raiz_static = Path(current_app.root_path) / "static"
            except RuntimeError:  # fora do app: relatório sem fotos
                raiz_static = None
        scope_categories = cls._normalize_scope_categories(category_names)
        scope_label = cls._build_scope_label(scope_categories)
        scoped_items = cls._load_scope_items(scope_categories)
        if not scoped_items:
            if scope_categories:
                if len(scope_categories) == 1:
                    raise ValueError(f"Nenhum item encontrado para a categoria '{scope_categories[0]}'.")
                raise ValueError(
                    "Nenhum item encontrado para as categorias selecionadas: "
                    + ", ".join(scope_categories)
                    + "."
                )
            raise ValueError("Nenhum item encontrado para gerar o relatório.")

        items = cls._collect_inventory_data(scoped_items)
        category_analysis = cls._analyze_by_category(items)
        usage_analysis = cls._analyze_operational_usage(scoped_items, items)
        market_analysis = cls._analyze_market_opportunities(items)
        rankings = cls._generate_rankings(items)
        inconsistency_analysis = cls._build_inconsistency_analysis(scoped_items, items)
        timeline = cls._build_timeline(scoped_items)
        fotos = FotosDosItens(raiz_static, items)

        wb = Workbook()
        wb.calculation.calcMode = "auto"
        wb.calculation.fullCalcOnLoad = True
        wb.calculation.forceFullCalc = True
        wb.remove(wb.active)
        cls._create_accounting_snapshot_sheet(wb, category_analysis, items, scope_label)
        cls._create_executive_summary_sheet(wb, category_analysis, items, timeline, scope_label)
        cls._create_timeline_sheet(wb, timeline, scope_label)
        cls._create_replacement_market_sheet(wb, items, market_analysis, scope_label, fotos)
        cls._create_operational_usage_sheet(wb, usage_analysis, scope_label)
        cls._create_rankings_sheet(wb, rankings, scope_label, fotos)
        cls._create_inconsistency_sheet(wb, inconsistency_analysis, scope_label, fotos)
        detail_header_row = cls._create_detailed_sheet(wb, items, scope_label, fotos)
        cls._create_sale_analysis_sheet(wb, items, scope_label, detail_header_row=detail_header_row)
        for ws in wb.worksheets:
            preparar_impressao(ws)

        ultima_movimentacao = max((item.get("ultima_movimentacao_dt") for item in items if item.get("ultima_movimentacao_dt")), default=None)
        criar_painel_visual(
            wb,
            itens=items,
            categorias=category_analysis,
            timeline=timeline,
            rankings=rankings,
            scope_label=scope_label,
            cabecalho=get_company_header_lines(),
            gerado_em=TimeService.now_local().strftime("%d/%m/%Y às %H:%M"),
            gerado_por=gerado_por,
            ultima_movimentacao=cls._format_datetime(ultima_movimentacao),
            fotos=fotos,
        )

        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        return buffer

    @classmethod
    def _normalize_scope_categories(
        cls,
        category_names: str | list[str] | tuple[str, ...] | None,
    ) -> list[str]:
        if category_names is None:
            return []

        raw_values = [category_names] if isinstance(category_names, str) else list(category_names)
        normalized_values: list[str] = []
        seen_values: set[str] = set()

        for value in raw_values:
            normalized_value = str(value or "").strip()
            if not normalized_value:
                continue
            normalized_key = normalized_value.casefold()
            if normalized_key in seen_values:
                continue
            seen_values.add(normalized_key)
            normalized_values.append(normalized_value)

        return normalized_values

    @classmethod
    def _build_scope_label(cls, category_names: list[str]) -> str:
        if not category_names:
            return "Geral"
        if len(category_names) == 1:
            return category_names[0]

        joined_label = ", ".join(category_names)
        if len(joined_label) <= 80:
            return joined_label

        remaining_categories = len(category_names) - 1
        remaining_label = "categoria" if remaining_categories == 1 else "categorias"
        return f"{category_names[0]} + {remaining_categories} {remaining_label}"

    @classmethod
    def _load_scope_items(
        cls,
        category_names: str | list[str] | tuple[str, ...] | None = None,
    ) -> list[Item]:
        scope_categories = cls._normalize_scope_categories(category_names)
        allowed_categories = {category_name.casefold() for category_name in scope_categories}
        scoped_items: list[Item] = []
        for item_obj in Item.query.order_by(Item.categoria.asc(), Item.descricao.asc()).all():
            category_label = str(item_obj.categoria or "Sem categoria").strip() or "Sem categoria"
            if allowed_categories and category_label.casefold() not in allowed_categories:
                continue
            scoped_items.append(item_obj)
        return scoped_items

    @staticmethod
    def _safe_float(value: object) -> float:
        try:
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _format_datetime(value: object) -> str:
        if isinstance(value, datetime):
            return value.strftime("%d/%m/%Y %H:%M")
        return "-"

    @classmethod
    def _normalize_historical_price_candidate(
        cls,
        item: Item,
        *,
        quantity: object,
        quantity_base: object,
        quantity_unit: object,
        price_unit: object,
        unit_price: object,
        total_price: object,
    ) -> dict[str, Any] | None:
        quantity_value = cls._safe_float(quantity)
        if quantity_value <= 0:
            return None

        stored_quantity_unit = (str(quantity_unit or "").strip().lower())
        effective_quantity_unit = stored_quantity_unit
        auto_fixed = False

        if not effective_quantity_unit:
            effective_quantity_unit = infer_document_quantity_unit_for_item(item)
            auto_fixed = True
        elif should_autofix_packaged_document_unit(
            item,
            current_unit=effective_quantity_unit,
            quantity=quantity_value,
            quantity_base=quantity_base,
        ):
            effective_quantity_unit = infer_document_quantity_unit_for_item(item)
            auto_fixed = True

        stored_price_unit = (str(price_unit or "").strip().lower())
        if auto_fixed and (not stored_price_unit or stored_price_unit == stored_quantity_unit):
            effective_price_unit = effective_quantity_unit
        else:
            effective_price_unit = stored_price_unit or effective_quantity_unit

        try:
            normalized = normalize_document_line(
                item,
                quantity=quantity_value,
                quantity_unit=effective_quantity_unit,
                unit_price=float(unit_price) if unit_price not in (None, "") else None,
                total_price=float(total_price) if total_price not in (None, "") else None,
                price_unit=effective_price_unit,
            )
        except Exception:
            return None

        unit_price_base = cls._safe_float(normalized.unit_price_base)
        if unit_price_base <= 0:
            return None

        return {
            "unit_price_base": unit_price_base,
            "price_unit": normalized.price_unit,
            "factor_to_base": cls._safe_float(normalized.factor_to_base) or 1.0,
            "auto_fixed": auto_fixed,
        }

    @classmethod
    def _build_price_override_map(cls, item_map: dict[str, Item]) -> dict[str, dict[str, Any]]:
        if not item_map:
            return {}

        codes = sorted(item_map)
        overrides: dict[str, dict[str, Any]] = {}

        def consider(code: str, candidate: dict[str, Any]) -> None:
            current = overrides.get(code)
            rank = (int(candidate.get("priority", 0)), int(candidate.get("sort_key", 0)))
            if current is None or rank > current["_rank"]:
                candidate["_rank"] = rank
                overrides[code] = candidate

        for row in (
            DocumentoEntradaEstoqueItem.query
            .filter(DocumentoEntradaEstoqueItem.codigo_item.in_(codes))
            .order_by(DocumentoEntradaEstoqueItem.id_documento_item.asc())
            .all()
        ):
            code = str(row.codigo_item or "").strip()
            item = item_map.get(code)
            if item is None:
                continue
            normalized = cls._normalize_historical_price_candidate(
                item,
                quantity=row.quantidade,
                quantity_base=row.quantidade_base,
                quantity_unit=row.unidade_quantidade,
                price_unit=row.unidade_preco,
                unit_price=row.valor_unitario,
                total_price=row.valor_total,
            )
            if not normalized:
                continue
            auto_fixed = bool(normalized["auto_fixed"])
            consider(code, {
                "kind": "real",
                "origin": "NF/Cupom (autocorreção de embalagem)" if auto_fixed else "NF/Cupom",
                "unit_price_base": normalized["unit_price_base"],
                "price_unit": normalized["price_unit"],
                "factor_to_base": normalized["factor_to_base"],
                "warning": "Preço recalculado a partir do histórico documental de embalagem." if auto_fixed else None,
                "priority": 40 if auto_fixed else 20,
                "sort_key": int(row.id_documento_item or 0),
            })

        for row in (
            FinanceLedgerEntry.query
            .filter(FinanceLedgerEntry.codigo_item.in_(codes))
            .order_by(FinanceLedgerEntry.id.asc())
            .all()
        ):
            code = str(row.codigo_item or "").strip()
            item = item_map.get(code)
            if item is None:
                continue
            normalized = cls._normalize_historical_price_candidate(
                item,
                quantity=row.quantidade,
                quantity_base=row.quantidade_base,
                quantity_unit=row.unidade_quantidade,
                price_unit=row.unidade_preco,
                unit_price=row.valor_unitario,
                total_price=row.valor_total,
            )
            if not normalized:
                continue
            auto_fixed = bool(normalized["auto_fixed"])
            consider(code, {
                "kind": "real",
                "origin": "Ledger financeiro (autocorreção de embalagem)" if auto_fixed else "Ledger financeiro",
                "unit_price_base": normalized["unit_price_base"],
                "price_unit": normalized["price_unit"],
                "factor_to_base": normalized["factor_to_base"],
                "warning": "Preço recalculado a partir do histórico financeiro de embalagem." if auto_fixed else None,
                "priority": 30 if auto_fixed else 10,
                "sort_key": int(row.id or 0),
            })

        return {code: {k: v for k, v in data.items() if k != "_rank"} for code, data in overrides.items()}

    @classmethod
    def _is_packaging_price_suspect(cls, item: Item, *, kind: str) -> bool:
        raw_attr = f"preco_{kind}_unitario"
        base_attr = f"preco_{kind}_unitario_base"
        unit_attr = f"preco_{kind}_unidade_preco"
        factor_attr = f"preco_{kind}_fator_base"

        raw_value = cls._safe_float(getattr(item, raw_attr, None))
        base_value = cls._safe_float(getattr(item, base_attr, None))
        stored_factor = cls._safe_float(getattr(item, factor_attr, None))
        packaging_factor = cls._safe_float(resolve_packaging_factor(item))
        stored_unit = (str(getattr(item, unit_attr, None) or "").strip().lower())
        candidate_units = {
            (str(item.unidade or "").strip().lower()),
            (str(resolve_canonical_unit(item) or "").strip().lower()),
        }
        candidate_units.discard("")

        if raw_value <= 0 or base_value <= 0:
            return False
        if packaging_factor <= 1 or ignore_packaging_metadata_for_stock(item):
            return False
        if raw_value < 1.0 and stored_factor in (0.0, 1.0) and stored_unit in candidate_units:
            return False
        if abs(base_value - raw_value) > 1e-8:
            return False
        if stored_factor not in (0.0, 1.0):
            return False
        if stored_unit not in candidate_units:
            return False
        return True

    @classmethod
    def _looks_like_lot_price(cls, item: Item, *, kind: str) -> bool:
        text_parts = [
            getattr(item, f"preco_{kind}_fonte", None),
            getattr(item, f"preco_{kind}_query", None),
            getattr(item, f"preco_{kind}_url", None),
        ]
        text = " ".join(str(part or "").casefold() for part in text_parts)
        if not text:
            return False
        return any(marker in text for marker in ("lote", "pacote", "caixa", "kit", "cartela", "cento"))

    @classmethod
    def _unit_looks_like_packaging(cls, item: Item, unit: str | None) -> bool:
        unit_key = (unit or "").strip().casefold()
        if not unit_key:
            return False
        unit_aliases = {
            "pct": "pacote",
            "pcte": "pacote",
            "pacotes": "pacote",
            "cx": "caixa",
            "caixas": "caixa",
            "fardos": "fardo",
            "rolos": "rolo",
            "sacos": "saco",
            "baldes": "balde",
            "latas": "lata",
            "bombonas": "bombona",
        }
        unit_key = unit_aliases.get(unit_key, unit_key)
        packaging_units = {
            "pacote",
            "pct",
            "caixa",
            "cx",
            "kit",
            "cartela",
            "rolo",
            "saco",
            "balde",
            "lata",
        }
        packaging_type = (str(getattr(item, "tipo_embalagem_novo", None) or getattr(item, "tipo_embalagem", None) or "").strip().casefold())
        if packaging_type:
            packaging_units.add(packaging_type)
        return unit_key in packaging_units

    @classmethod
    def _unit_matches_internal_base(cls, item: Item, unit: str | None) -> bool:
        unit_key = (unit or "").strip().casefold()
        if not unit_key:
            return True
        aliases = {
            "unidade": "un",
            "unidades": "un",
            "pc": "un",
            "pcs": "un",
            "peca": "un",
            "pecas": "un",
            "peça": "un",
            "peças": "un",
            "metro": "m",
            "metros": "m",
            "litro": "l",
            "litros": "l",
            "quilo": "kg",
            "quilos": "kg",
        }
        unit_key = aliases.get(unit_key, unit_key)
        base_candidates = {
            (str(resolve_canonical_unit(item) or "").strip().casefold()),
            (str(getattr(item, "unidade", None) or "").strip().casefold()),
        }
        normalized_candidates = set()
        for candidate in base_candidates:
            if candidate:
                normalized_candidates.add(candidate)
                normalized_candidates.add(aliases.get(candidate, candidate))
        return unit_key in normalized_candidates

    @classmethod
    def _packaging_unit_for_price(cls, item: Item) -> str | None:
        packaging_unit = str(getattr(item, "tipo_embalagem_novo", None) or getattr(item, "tipo_embalagem", None) or "").strip().casefold()
        if packaging_unit and cls._unit_looks_like_packaging(item, packaging_unit):
            return packaging_unit
        inferred_unit = infer_document_quantity_unit_for_item(item)
        if cls._unit_looks_like_packaging(item, inferred_unit):
            return inferred_unit
        return None

    @classmethod
    def _should_treat_raw_price_as_package(
        cls,
        item: Item,
        *,
        raw_value: float,
        base_value: float,
        stored_factor: float,
        stored_unit: str | None,
    ) -> bool:
        packaging_factor = cls._safe_float(resolve_packaging_factor(item))
        if raw_value <= 0 or packaging_factor <= 1 or ignore_packaging_metadata_for_stock(item):
            return False
        if stored_factor > 1:
            return True
        base_missing_or_raw = base_value <= 0 or abs(base_value - raw_value) <= 1e-8
        if not base_missing_or_raw:
            return False
        if cls._unit_looks_like_packaging(item, stored_unit):
            return True
        return bool(
            raw_value >= 1.0
            and cls._packaging_unit_for_price(item)
            and cls._unit_matches_internal_base(item, stored_unit)
        )

    @classmethod
    def _stored_price_reference(cls, item: Item, *, kind: str) -> dict[str, Any]:
        raw_attr = f"preco_{kind}_unitario"
        base_attr = f"preco_{kind}_unitario_base"
        unit_attr = f"preco_{kind}_unidade_preco"
        factor_attr = f"preco_{kind}_fator_base"

        raw_value = cls._safe_float(getattr(item, raw_attr, None))
        base_value = cls._safe_float(getattr(item, base_attr, None))
        stored_factor = cls._safe_float(getattr(item, factor_attr, None))
        stored_unit = (str(getattr(item, unit_attr, None) or "").strip().lower()) or None
        packaging_factor = cls._safe_float(resolve_packaging_factor(item))
        has_packaging_factor = packaging_factor > 1 and not ignore_packaging_metadata_for_stock(item)
        factor_to_base = stored_factor if stored_factor > 0 else 1.0
        unit_price_base = base_value if base_value > 0 else (raw_value if raw_value > 0 else None)
        warning = None
        blocked = False
        correction = None

        if raw_value > 0:
            raw_is_package_price = cls._should_treat_raw_price_as_package(
                item,
                raw_value=raw_value,
                base_value=base_value,
                stored_factor=stored_factor,
                stored_unit=stored_unit,
            )
            can_normalize_from_packaging = (
                has_packaging_factor
                and (
                    stored_factor > 1
                    or cls._unit_looks_like_packaging(item, stored_unit)
                    or cls._looks_like_lot_price(item, kind=kind)
                    or raw_is_package_price
                )
            )
            expected_factor = stored_factor if stored_factor > 1 else packaging_factor
            expected_base = round(raw_value / expected_factor, 8) if expected_factor > 1 else raw_value
            base_missing_or_raw = base_value <= 0 or abs(base_value - raw_value) <= 1e-8
            base_mismatched = expected_factor > 1 and base_value > 0 and abs(base_value - expected_base) > 1e-6

            if can_normalize_from_packaging and expected_factor > 1 and (base_missing_or_raw or base_mismatched):
                unit_price_base = expected_base
                factor_to_base = expected_factor
                correction = "normalizado_por_fator"
                warning = (
                    f"Preço bruto de pacote/lote dividido por fator {expected_factor:g}; "
                    f"base usada no XLS: R$ {expected_base:,.6f}."
                )
                if raw_is_package_price and stored_unit:
                    warning += " Unidade de preco armazenada parecia unidade interna; XLS tratou como embalagem para evitar inflacao."
            elif (
                kind == "reposicao"
                and not has_packaging_factor
                and cls._looks_like_lot_price(item, kind=kind)
                and (base_value <= 0 or abs(base_value - raw_value) <= 1e-8)
            ):
                unit_price_base = None
                factor_to_base = 1.0
                blocked = True
                correction = "bloqueado_lote_sem_fator"
                warning = "Preço de mercado em lote/pacote sem fator confiável; valor bloqueado no consolidado para não inflar o estoque."

        return {
            "raw_price": raw_value or None,
            "unit_price_base": unit_price_base,
            "price_unit": stored_unit,
            "factor_to_base": factor_to_base,
            "warning": warning,
            "blocked": blocked,
            "correction": correction,
        }

    @classmethod
    def _quote_looks_like_lot_price(cls, quote: ItemPotentialSupplierQuote) -> bool:
        text = " ".join(
            str(part or "").casefold()
            for part in (
                quote.source_name,
                quote.offer_title,
                quote.product_url,
                quote.capture_query,
            )
        )
        return any(marker in text for marker in ("lote", "pacote", "caixa", "kit", "cartela", "cento"))

    @classmethod
    def _normalize_market_quote_reference(cls, item: Item, quote: ItemPotentialSupplierQuote) -> dict[str, Any] | None:
        raw_price = cls._safe_float(quote.unit_price)
        if raw_price <= 0:
            return None

        stored_base = cls._safe_float(quote.unit_price_base)
        stored_factor = cls._safe_float(quote.factor_to_base)
        price_unit = (str(quote.price_unit or "").strip().lower()) or None
        unit_price_base = stored_base if stored_base > 0 else None
        factor_to_base = stored_factor if stored_factor > 0 else 1.0
        warning = None
        correction = None
        blocked = False

        raw_is_package_price = cls._should_treat_raw_price_as_package(
            item,
            raw_value=raw_price,
            base_value=stored_base,
            stored_factor=stored_factor,
            stored_unit=price_unit,
        )
        packaging_factor = cls._safe_float(resolve_packaging_factor(item))
        can_normalize_from_packaging = (
            packaging_factor > 1
            and not ignore_packaging_metadata_for_stock(item)
            and (
                stored_factor > 1
                or cls._unit_looks_like_packaging(item, price_unit)
                or cls._quote_looks_like_lot_price(quote)
                or raw_is_package_price
            )
        )

        if can_normalize_from_packaging:
            factor_to_base = stored_factor if stored_factor > 1 else packaging_factor
            expected_base = round(raw_price / factor_to_base, 8)
            base_missing_or_raw = stored_base <= 0 or abs(stored_base - raw_price) <= 1e-8
            base_mismatched = stored_base > 0 and abs(stored_base - expected_base) > 1e-6
            if base_missing_or_raw or base_mismatched:
                unit_price_base = expected_base
                correction = "mercado_normalizado_por_fator"
                warning = (
                    f"Cotacao externa de pacote/lote dividida por fator {factor_to_base:g}; "
                    f"base contabil usada no XLS: R$ {expected_base:,.6f}."
                )

        if unit_price_base is None or unit_price_base <= 0:
            if cls._quote_looks_like_lot_price(quote) and packaging_factor <= 1:
                blocked = True
                warning = "Cotacao externa em lote/pacote sem fator confiavel; valor ignorado no comparativo para nao inflar o estoque."
            else:
                unit_price_base = raw_price / factor_to_base if factor_to_base > 0 else raw_price

        if blocked or unit_price_base is None or unit_price_base <= 0:
            return {
                "blocked": True,
                "warning": warning,
                "raw_price": raw_price,
                "price_unit": price_unit or "-",
                "factor_to_base": factor_to_base,
            }

        return {
            "blocked": False,
            "warning": warning,
            "correction": correction,
            "unit_price_base": unit_price_base,
            "raw_price": raw_price,
            "price_unit": price_unit or "-",
            "factor_to_base": factor_to_base,
        }

    @classmethod
    def _resolve_item_price_context(cls, item: Item, override: dict[str, Any] | None) -> dict[str, Any]:
        kind = None
        unit_price_base = None
        raw_price = None
        origin = "Sem preço"
        price_unit = None
        factor_to_base = None
        warning = None
        blocked = False
        correction = None
        override_applied = False

        compra_ref = cls._stored_price_reference(item, kind="compra")
        reposicao_ref = cls._stored_price_reference(item, kind="reposicao")
        compra_base = compra_ref["unit_price_base"]
        reposicao_base = reposicao_ref["unit_price_base"]

        if cls._safe_float(compra_base) > 0:
            unit_price_base = cls._safe_float(compra_base)
            raw_price = compra_ref["raw_price"]
            price_unit = compra_ref["price_unit"]
            factor_to_base = cls._safe_float(compra_ref["factor_to_base"]) or 1.0
            warning = compra_ref["warning"]
            blocked = bool(compra_ref["blocked"])
            correction = compra_ref["correction"]
            if getattr(item, "preco_compra_documento", None):
                kind = "real"
                origin = f"NF/Cupom: {item.preco_compra_documento}"
            else:
                kind = "estimado"
                fonte_compra = (getattr(item, "preco_compra_fonte", None) or "cadastro manual").strip()
                origin = f"Estimado ({fonte_compra})"
        elif cls._safe_float(reposicao_base) > 0:
            kind = "estimado"
            unit_price_base = cls._safe_float(reposicao_base)
            raw_price = reposicao_ref["raw_price"]
            price_unit = reposicao_ref["price_unit"]
            factor_to_base = cls._safe_float(reposicao_ref["factor_to_base"]) or 1.0
            warning = reposicao_ref["warning"]
            blocked = bool(reposicao_ref["blocked"])
            correction = reposicao_ref["correction"]
            fonte = getattr(item, "preco_reposicao_fonte", None) or "Desconhecida"
            origin = f"Especulativo ({fonte})"
        elif reposicao_ref["blocked"]:
            raw_price = reposicao_ref["raw_price"]
            price_unit = reposicao_ref["price_unit"]
            factor_to_base = reposicao_ref["factor_to_base"]
            warning = reposicao_ref["warning"]
            blocked = True
            correction = reposicao_ref["correction"]
            fonte = getattr(item, "preco_reposicao_fonte", None) or "Desconhecida"
            origin = f"Especulativo bloqueado ({fonte})"

        suspect = False
        if kind == "real":
            suspect = cls._is_packaging_price_suspect(item, kind="compra")
        elif kind == "estimado":
            suspect = cls._is_packaging_price_suspect(item, kind="reposicao")

        if override and (suspect or unit_price_base is None):
            unit_price_base = cls._safe_float(override.get("unit_price_base"))
            price_unit = override.get("price_unit") or price_unit
            factor_to_base = cls._safe_float(override.get("factor_to_base")) or factor_to_base or 1.0
            kind = override.get("kind") or kind or "real"
            origin = override.get("origin") or origin
            warning = override.get("warning")
            blocked = False
            correction = "historico_normalizado" if warning else correction
            override_applied = True
        elif suspect and not warning:
            warning = "Preço base armazenado sugere embalagem ainda não normalizada."

        return {
            "kind": kind,
            "unit_price_base": unit_price_base,
            "raw_price": raw_price,
            "origin": origin,
            "price_unit": price_unit,
            "factor_to_base": factor_to_base,
            "warning": warning,
            "blocked": blocked,
            "correction": correction,
            "override_applied": override_applied,
        }

    @classmethod
    def _build_external_market_map(cls, item_map: dict[str, Item]) -> dict[str, dict[str, Any]]:
        if not item_map:
            return {}

        quotes = (
            ItemPotentialSupplierQuote.query
            .filter(ItemPotentialSupplierQuote.codigo_item.in_(sorted(item_map)))
            .all()
        )
        best_by_code: dict[str, dict[str, Any]] = {}
        for quote in quotes:
            code = str(quote.codigo_item or "").strip()
            if code not in item_map:
                continue
            item = item_map[code]
            normalized_quote = cls._normalize_market_quote_reference(item, quote)
            if not normalized_quote or normalized_quote.get("blocked"):
                continue
            unit_price_base = cls._safe_float(normalized_quote.get("unit_price_base"))

            supplier = quote.potential_supplier.display_name if quote.potential_supplier else (quote.source_name or "Fornecedor potencial")
            current = best_by_code.get(code)
            if current is not None and cls._safe_float(current.get("unit_price_base")) <= unit_price_base:
                continue
            best_by_code[code] = {
                "unit_price_base": unit_price_base,
                "raw_price": cls._safe_float(normalized_quote.get("raw_price")) or None,
                "price_unit": normalized_quote.get("price_unit") or "-",
                "factor_to_base": cls._safe_float(normalized_quote.get("factor_to_base")) or 1.0,
                "warning": normalized_quote.get("warning"),
                "correction": normalized_quote.get("correction"),
                "supplier": supplier,
                "source": quote.source_name or "Fornecedor potencial",
                "title": quote.offer_title or "-",
                "url": quote.product_url or "",
                "captured_at": quote.captured_at,
                "freight_value": cls._safe_float(quote.freight_value) or None,
                "lead_time_days": quote.lead_time_days,
            }
        return best_by_code

    @classmethod
    def _collect_inventory_data(cls, scoped_items: list[Item]) -> list[dict[str, Any]]:
        """Coleta dados do inventário com visão física por item e visão monetária saneada."""
        item_map = {str(item.codigo_item): item for item in scoped_items if item.codigo_item}
        price_overrides = cls._build_price_override_map(item_map)
        external_market = cls._build_external_market_map(item_map)

        result: list[dict[str, Any]] = []
        for item_obj in scoped_items:
            code = str(item_obj.codigo_item or "").strip()
            category_label = str(item_obj.categoria or "Sem categoria").strip() or "Sem categoria"
            marca = str(item_obj.marca or "").strip()
            saldo_base = cls._safe_float(item_obj.get_saldo_fisico_total())
            saldo_display = item_obj.get_saldo_fisico_display()
            entrada_eventos = len(item_obj.entradas or [])
            saida_eventos = len(item_obj.saidas or [])
            total_movimentacoes = entrada_eventos + saida_eventos
            ultima_entrada_dt = max((row.data_entrada for row in (item_obj.entradas or []) if getattr(row, "data_entrada", None)), default=None)
            ultima_saida_dt = max((row.data_saida for row in (item_obj.saidas or []) if getattr(row, "data_saida", None)), default=None)
            ultima_movimentacao_dt = max([dt for dt in (ultima_entrada_dt, ultima_saida_dt) if dt is not None], default=None)

            price_context = cls._resolve_item_price_context(item_obj, price_overrides.get(code))
            preco_real = price_context["unit_price_base"] if price_context["kind"] == "real" else None
            preco_estimado = price_context["unit_price_base"] if price_context["kind"] == "estimado" else None
            valor_total_real = round(cls._safe_float(preco_real) * saldo_base, 2) if preco_real else 0.0
            valor_total_estimado = round(cls._safe_float(preco_estimado) * saldo_base, 2) if preco_estimado else 0.0
            valor_total = round(valor_total_real + valor_total_estimado, 2)
            reposicao_context = cls._stored_price_reference(item_obj, kind="reposicao")
            reposicao_base = cls._safe_float(reposicao_context["unit_price_base"])
            valor_reposicao_total = round(reposicao_base * saldo_base, 2) if reposicao_base > 0 else 0.0
            market_context = external_market.get(code) or {}
            market_base = cls._safe_float(market_context.get("unit_price_base"))
            valor_mercado_total = round(market_base * saldo_base, 2) if market_base > 0 else 0.0
            comparison_base = cls._safe_float(price_context["unit_price_base"])
            economia_potencial = round((comparison_base - market_base) * saldo_base, 2) if comparison_base > 0 and market_base > 0 and market_base < comparison_base else 0.0

            result.append({
                "codigo": code,
                "descricao": item_obj.descricao or "",
                "categoria": category_label,
                "marca": marca,
                "unidade": item_obj.unidade or "un",
                "saldo_base": saldo_base,
                "saldo_display": saldo_display,
                "entrada_eventos": entrada_eventos,
                "saida_eventos": saida_eventos,
                "total_movimentacoes": total_movimentacoes,
                "ultima_entrada_dt": ultima_entrada_dt,
                "ultima_saida_dt": ultima_saida_dt,
                "ultima_movimentacao_dt": ultima_movimentacao_dt,
                "ultima_entrada_label": cls._format_datetime(ultima_entrada_dt),
                "ultima_saida_label": cls._format_datetime(ultima_saida_dt),
                "ultima_movimentacao_label": cls._format_datetime(ultima_movimentacao_dt),
                "preco_real": preco_real,
                "preco_estimado": preco_estimado,
                "preco_tipo_label": "Documentado" if price_context["kind"] == "real" else ("Estimado" if price_context["kind"] == "estimado" else "Sem preço"),
                "preco_unitario_base": cls._safe_float(price_context["unit_price_base"]) or None,
                "preco_bruto": cls._safe_float(price_context["raw_price"]) or None,
                "preco_unidade": price_context["price_unit"] or (resolve_canonical_unit(item_obj) or item_obj.unidade or "un"),
                "preco_fator_base": cls._safe_float(price_context["factor_to_base"]) or 1.0,
                "origem_preco": price_context["origin"],
                "price_alert": price_context["warning"],
                "price_blocked": bool(price_context["blocked"]),
                "price_correction": price_context["correction"],
                "has_price_alert": bool(price_context["warning"] or market_context.get("warning")),
                "valor_total_real": valor_total_real,
                "valor_total_estimado": valor_total_estimado,
                "valor_total": valor_total,
                "preco_reposicao_base": reposicao_base or None,
                "preco_reposicao_bruto": cls._safe_float(reposicao_context["raw_price"]) or None,
                "preco_reposicao_fator_base": cls._safe_float(reposicao_context["factor_to_base"]) or 1.0,
                "preco_reposicao_unidade": reposicao_context["price_unit"] or "-",
                "preco_reposicao_alerta": reposicao_context["warning"],
                "preco_reposicao_bloqueado": bool(reposicao_context["blocked"]),
                "valor_reposicao_total": valor_reposicao_total,
                "mercado_menor_preco_base": market_base or None,
                "mercado_valor_total": valor_mercado_total,
                "mercado_fornecedor": market_context.get("supplier") or "",
                "mercado_fonte": market_context.get("source") or "",
                "mercado_titulo": market_context.get("title") or "",
                "mercado_url": market_context.get("url") or "",
                "mercado_capturado_em": market_context.get("captured_at"),
                "mercado_frete": market_context.get("freight_value"),
                "mercado_prazo_dias": market_context.get("lead_time_days"),
                "mercado_alerta": market_context.get("warning"),
                "mercado_correction": market_context.get("correction"),
                "economia_potencial": economia_potencial,
                "url_fonte": item_obj.preco_reposicao_url or "",
                "foto_path": item_obj.foto_path or "",
            })

        return result

    @classmethod
    def _build_timeline(cls, scoped_items: list[Item]) -> list[dict[str, Any]]:
        buckets: dict[str, dict[str, Any]] = {}

        def ensure_bucket(dt: datetime) -> dict[str, Any]:
            key = dt.strftime("%Y-%m")
            bucket = buckets.get(key)
            if bucket is None:
                bucket = {
                    "period_key": key,
                    "period_label": dt.strftime("%m/%Y"),
                    "period_start": datetime(dt.year, dt.month, 1),
                    "entradas": 0,
                    "saidas": 0,
                    "itens": set(),
                    "categorias": set(),
                    "ultimo_evento_dt": None,
                    "ultimo_evento_tipo": None,
                    "ultimo_item": None,
                }
                buckets[key] = bucket
            return bucket

        for item in scoped_items:
            code = str(item.codigo_item or "").strip()
            descricao = str(item.descricao or code)
            categoria = str(item.categoria or "Sem categoria").strip() or "Sem categoria"
            for entrada in item.entradas or []:
                dt = getattr(entrada, "data_entrada", None)
                if not isinstance(dt, datetime):
                    continue
                bucket = ensure_bucket(dt)
                bucket["entradas"] += 1
                bucket["itens"].add(code)
                bucket["categorias"].add(categoria)
                if bucket["ultimo_evento_dt"] is None or dt > bucket["ultimo_evento_dt"]:
                    bucket["ultimo_evento_dt"] = dt
                    bucket["ultimo_evento_tipo"] = "Entrada"
                    bucket["ultimo_item"] = descricao
            for saida in item.saidas or []:
                dt = getattr(saida, "data_saida", None)
                if not isinstance(dt, datetime):
                    continue
                bucket = ensure_bucket(dt)
                bucket["saidas"] += 1
                bucket["itens"].add(code)
                bucket["categorias"].add(categoria)
                if bucket["ultimo_evento_dt"] is None or dt > bucket["ultimo_evento_dt"]:
                    bucket["ultimo_evento_dt"] = dt
                    bucket["ultimo_evento_tipo"] = "Saída"
                    bucket["ultimo_item"] = descricao

        timeline = []
        for bucket in sorted(buckets.values(), key=lambda row: row["period_start"]):
            timeline.append({
                "period_key": bucket["period_key"],
                "period_label": bucket["period_label"],
                "entradas": int(bucket["entradas"] or 0),
                "saidas": int(bucket["saidas"] or 0),
                "movimentacoes": int((bucket["entradas"] or 0) + (bucket["saidas"] or 0)),
                "itens_movimentados": len(bucket["itens"] or set()),
                "categorias_ativas": len(bucket["categorias"] or set()),
                "ultimo_evento_label": (
                    f"{bucket['ultimo_evento_tipo']} em {cls._format_datetime(bucket['ultimo_evento_dt'])} | {bucket['ultimo_item']}"
                    if bucket.get("ultimo_evento_dt") else "-"
                ),
            })
        if len(timeline) > 18:
            timeline = timeline[-18:]
        return timeline

    @classmethod
    def _analyze_by_category(cls, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        categories: dict[str, dict[str, Any]] = {}
        for item in items:
            cat = item["categoria"]
            if cat not in categories:
                categories[cat] = {
                    "total_itens": 0,
                    "itens_com_saldo": 0,
                    "valor_real": 0.0,
                    "valor_estimado": 0.0,
                    "entrada_eventos": 0,
                    "saida_eventos": 0,
                    "itens_com_alerta": 0,
                    "ultima_movimentacao_dt": None,
                }

            current = categories[cat]
            current["total_itens"] += 1
            current["itens_com_saldo"] += 1 if cls._safe_float(item["saldo_base"]) > 0 else 0
            current["valor_real"] += cls._safe_float(item["valor_total_real"])
            current["valor_estimado"] += cls._safe_float(item["valor_total_estimado"])
            current["entrada_eventos"] += int(item["entrada_eventos"] or 0)
            current["saida_eventos"] += int(item["saida_eventos"] or 0)
            current["itens_com_alerta"] += 1 if item["has_price_alert"] else 0
            latest_dt = item.get("ultima_movimentacao_dt")
            if latest_dt and (current["ultima_movimentacao_dt"] is None or latest_dt > current["ultima_movimentacao_dt"]):
                current["ultima_movimentacao_dt"] = latest_dt

        return categories

    @classmethod
    def _analyze_by_brand(cls, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        brands: dict[str, dict[str, Any]] = {}
        for item in items:
            categoria = item["categoria"]
            marca = item["marca"] or "Sem marca"
            key = f"{categoria}||{marca}"
            if key not in brands:
                brands[key] = {
                    "categoria": categoria,
                    "marca": marca,
                    "total_itens": 0,
                    "itens_com_saldo": 0,
                    "valor_total": 0.0,
                    "itens_com_alerta": 0,
                }
            current = brands[key]
            current["total_itens"] += 1
            current["itens_com_saldo"] += 1 if cls._safe_float(item["saldo_base"]) > 0 else 0
            current["valor_total"] += cls._safe_float(item["valor_total"])
            current["itens_com_alerta"] += 1 if item["has_price_alert"] else 0
        return brands

    @classmethod
    def _analyze_market_opportunities(cls, items: list[dict[str, Any]]) -> dict[str, Any]:
        replacement_total = round(sum(cls._safe_float(item.get("valor_reposicao_total")) for item in items), 2)
        market_total = round(sum(cls._safe_float(item.get("mercado_valor_total")) for item in items if cls._safe_float(item.get("mercado_menor_preco_base")) > 0), 2)
        savings_total = round(sum(cls._safe_float(item.get("economia_potencial")) for item in items), 2)
        blocked_lot_prices = [item for item in items if item.get("preco_reposicao_bloqueado") or item.get("price_blocked")]
        opportunities = sorted(
            [item for item in items if cls._safe_float(item.get("economia_potencial")) > 0],
            key=lambda current: cls._safe_float(current.get("economia_potencial")),
            reverse=True,
        )
        return {
            "replacement_total": replacement_total,
            "market_total": market_total,
            "savings_total": savings_total,
            "blocked_lot_prices": blocked_lot_prices,
            "opportunities": opportunities,
        }

    @classmethod
    def _analyze_operational_usage(
        cls,
        scoped_items: list[Item],
        items: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        item_data = {str(item.get("codigo") or "").strip(): item for item in items if str(item.get("codigo") or "").strip()}
        code_set = {str(item.codigo_item or "").strip() for item in scoped_items if str(item.codigo_item or "").strip()}
        by_context: dict[str, dict[str, Any]] = {}
        by_activity: dict[str, dict[str, Any]] = {}

        def normalize_label(value: object, fallback: str) -> str:
            normalized = str(value or "").strip()
            return normalized or fallback

        em_base: dict[int, float] = {}

        def add(target: dict[str, dict[str, Any]], key: str, saida: Saida, item_summary: dict[str, Any]) -> None:
            current = target.get(key)
            if current is None:
                current = {
                    "label": key,
                    "eventos": 0,
                    "itens": set(),
                    "categorias": set(),
                    "valor_aproximado": 0.0,
                    "ultima_saida_dt": None,
                }
                target[key] = current
            current["eventos"] += 1
            current["itens"].add(str(saida.codigo_item or "").strip())
            current["categorias"].add(str(item_summary.get("categoria") or "Sem categoria"))
            quantidade = em_base.get(int(saida.id_saida or 0), cls._safe_float(saida.quantidade))
            current["valor_aproximado"] += quantidade * cls._safe_float(item_summary.get("preco_unitario_base"))
            if saida.data_saida and (current["ultima_saida_dt"] is None or saida.data_saida > current["ultima_saida_dt"]):
                current["ultima_saida_dt"] = saida.data_saida

        saidas_do_escopo = (
            Saida.query
            .filter(Saida.codigo_item.in_(sorted(code_set)))
            .order_by(Saida.data_saida.desc())
            .all()
        )
        em_base.update(quantidades_base_das_saidas(saidas_do_escopo))  # 1 ROLO digitado como "1" = 20 M (22/12/2026)
        for saida in saidas_do_escopo:
            code = str(saida.codigo_item or "").strip()
            item_summary = item_data.get(code)
            if not item_summary:
                continue
            context_label = normalize_label(saida.local_servico, "Sem local informado")
            activity_label = normalize_label(saida.atividade_operacional, "Sem atividade informada")
            if saida.centro_custo:
                context_label = f"{context_label} | CC {saida.centro_custo}"
            add(by_context, context_label, saida, item_summary)
            add(by_activity, activity_label, saida, item_summary)

        def finalize(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
            result = []
            for row in rows.values():
                result.append({
                    "label": row["label"],
                    "eventos": int(row["eventos"] or 0),
                    "itens_distintos": len(row["itens"] or set()),
                    "categorias_distintas": len(row["categorias"] or set()),
                    "valor_aproximado": round(cls._safe_float(row["valor_aproximado"]), 2),
                    "ultima_saida_dt": row["ultima_saida_dt"],
                    "ultima_saida_label": cls._format_datetime(row["ultima_saida_dt"]),
                })
            return sorted(result, key=lambda current: (int(current["eventos"]), cls._safe_float(current["valor_aproximado"])), reverse=True)

        return {
            "contexts": finalize(by_context),
            "activities": finalize(by_activity),
        }

    @classmethod
    def _generate_rankings(cls, items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        with_value = [item for item in items if cls._safe_float(item["valor_total"]) > 0]
        with_saida = [item for item in items if int(item["saida_eventos"] or 0) > 0]
        with_movement = [item for item in items if int(item["total_movimentacoes"] or 0) > 0]
        with_alert = [item for item in items if item["has_price_alert"]]
        return {
            "mais_caros": sorted(with_value, key=lambda row: row["valor_total"], reverse=True)[:10],
            "mais_usados": sorted(with_saida, key=lambda row: (int(row["saida_eventos"] or 0), row["valor_total"]), reverse=True)[:10],
            "mais_movimentados": sorted(with_movement, key=lambda row: (int(row["total_movimentacoes"] or 0), row["valor_total"]), reverse=True)[:10],
            "com_alerta": sorted(with_alert, key=lambda row: row["valor_total"], reverse=True)[:10],
        }

    @classmethod
    def _build_inconsistency_analysis(
        cls,
        scoped_items: list[Item],
        items: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        codes = sorted({str(item.codigo_item or "").strip() for item in scoped_items if str(item.codigo_item or "").strip()})
        if not codes:
            return {"confirmed": [], "probable": [], "future": []}

        summary_by_code = {str(row.get("codigo") or "").strip(): row for row in items if str(row.get("codigo") or "").strip()}

        entradas_map = {
            str(code or "").strip(): cls._safe_float(total)
            for code, total in (
                db.session.query(Entrada.codigo_item, func.coalesce(func.sum(Entrada.quantidade), 0.0))
                .filter(Entrada.codigo_item.in_(codes))
                .group_by(Entrada.codigo_item)
                .all()
            )
            if str(code or "").strip()
        }
        saidas_map = {
            str(code or "").strip(): cls._safe_float(total)
            for code, total in (
                db.session.query(Saida.codigo_item, func.coalesce(func.sum(Saida.quantidade), 0.0))
                .filter(Saida.codigo_item.in_(codes))
                .group_by(Saida.codigo_item)
                .all()
            )
            if str(code or "").strip()
        }
        eventos_map = {
            str(code or "").strip(): cls._safe_float(total)
            for code, total in (
                db.session.query(InventarioEvento.codigo_item, func.coalesce(func.sum(InventarioEvento.quantidade), 0.0))
                .filter(InventarioEvento.codigo_item.in_(codes))
                .group_by(InventarioEvento.codigo_item)
                .all()
            )
            if str(code or "").strip()
        }
        ledger_map = {
            str(code or "").strip(): cls._safe_float(total)
            for code, total in (
                db.session.query(StockMovement.product_id, func.coalesce(func.sum(StockMovement.quantity_base), 0.0))
                .filter(StockMovement.product_id.in_(codes))
                .group_by(StockMovement.product_id)
                .all()
            )
            if str(code or "").strip()
        }
        cache_map = {
            str(row.product_id or "").strip(): cls._safe_float(row.quantity_base)
            for row in (
                db.session.query(StockBalance)
                .filter(StockBalance.product_id.in_(codes))
                .all()
            )
            if str(row.product_id or "").strip()
        }

        sections: dict[str, list[dict[str, Any]]] = {
            "confirmed": [],
            "probable": [],
            "future": [],
        }

        for item in scoped_items:
            code = str(item.codigo_item or "").strip()
            if not code:
                continue

            summary = summary_by_code.get(code, {})
            saldo_sistema = cls._safe_float(summary.get("saldo_base") or item.get_saldo_fisico_total())
            valor_total = cls._safe_float(summary.get("valor_total"))
            categoria = str(item.categoria or "Sem categoria").strip() or "Sem categoria"
            packaging_type = str(getattr(item, "tipo_embalagem_novo", None) or getattr(item, "tipo_embalagem", None) or "").strip() or "-"
            packaging_factor = cls._safe_float(resolve_packaging_factor(item))
            legacy_balance = cls._safe_float(entradas_map.get(code)) - cls._safe_float(saidas_map.get(code)) + cls._safe_float(eventos_map.get(code))
            ledger_balance = cls._safe_float(ledger_map.get(code))
            cache_balance = cls._safe_float(cache_map.get(code, ledger_balance))

            if ignore_packaging_metadata_for_stock(item):
                if (
                    abs(legacy_balance - ledger_balance) > cls.ANALYSIS_TOLERANCE
                    or abs(ledger_balance - cache_balance) > cls.ANALYSIS_TOLERANCE
                ):
                    sections["confirmed"].append(
                        {
                            "codigo": code,
                            "descricao": item.descricao or code,
                            "categoria": categoria,
                            "saldo_sistema": saldo_sistema,
                            "valor_total": valor_total,
                            "signal": "Toolkit/jogo com saldo inflado por multiplicacao interna",
                            "reference": f"Legado {legacy_balance:g} | Ledger {ledger_balance:g} | Cache {cache_balance:g}",
                            "impact": "Infla saldo fisico e valor monetario do relatório.",
                        }
                    )
                else:
                    sections["future"].append(
                        {
                            "codigo": code,
                            "descricao": item.descricao or code,
                            "categoria": categoria,
                            "saldo_sistema": saldo_sistema,
                            "valor_total": valor_total,
                            "signal": "Toolkit alinhado, mas ainda com metadado de embalagem residual",
                            "reference": f"Tipo {packaging_type} | fator {packaging_factor:g} | embalagem ignorada pelo estoque",
                            "impact": "Pode voltar a inflar em rebuild legado ou leitura financeira futura se o fluxo errado for reativado.",
                        }
                    )

            if packaging_type != "-" and packaging_factor <= 0 and not ignore_packaging_metadata_for_stock(item):
                sections["probable"].append(
                    {
                        "codigo": code,
                        "descricao": item.descricao or code,
                        "categoria": categoria,
                        "saldo_sistema": saldo_sistema,
                        "valor_total": valor_total,
                        "signal": "Embalagem sem fator confiavel de conversao",
                        "reference": f"Tipo {packaging_type} | fator resolvido {packaging_factor:g}",
                        "impact": "Pode distorcer saldo fisico, decomposicao visual e totalizacao por valor.",
                    }
                )

            if bool(summary.get("price_blocked")) or bool(summary.get("preco_reposicao_bloqueado")):
                sections["probable"].append(
                    {
                        "codigo": code,
                        "descricao": item.descricao or code,
                        "categoria": categoria,
                        "saldo_sistema": saldo_sistema,
                        "valor_total": valor_total,
                        "signal": "Preço de lote/pacote sem fator confiável",
                        "reference": str(summary.get("price_alert") or summary.get("preco_reposicao_alerta") or summary.get("origem_preco") or "Sem detalhe"),
                        "impact": "O valor foi bloqueado no consolidado para evitar multiplicar unidade interna por preço de pacote.",
                    }
                )
            elif bool(summary.get("price_alert")):
                sections["probable"].append(
                    {
                        "codigo": code,
                        "descricao": item.descricao or code,
                        "categoria": categoria,
                        "saldo_sistema": saldo_sistema,
                        "valor_total": valor_total,
                        "signal": "Preço de pacote/lote normalizado no relatório" if summary.get("price_correction") else "Preco base com sinal de embalagem nao normalizada",
                        "reference": str(summary.get("price_alert") or summary.get("origem_preco") or "Sem detalhe"),
                        "impact": "O XLS usou preço por unidade interna; revise o cadastro para persistir o fator correto." if summary.get("price_correction") else "Pode inflar ou subestimar o valor em estoque no ranking monetario.",
                    }
                )

            if bool(summary.get("mercado_alerta")):
                sections["probable"].append(
                    {
                        "codigo": code,
                        "descricao": item.descricao or code,
                        "categoria": categoria,
                        "saldo_sistema": saldo_sistema,
                        "valor_total": valor_total,
                        "signal": "Cotacao externa de pacote/lote normalizada no relatorio",
                        "reference": str(summary.get("mercado_alerta") or summary.get("mercado_fonte") or "Sem detalhe"),
                        "impact": "O comparativo de mercado usou valor por unidade interna para evitar multiplicar saldo interno por preco de embalagem.",
                    }
                )

        for key in sections:
            sections[key] = sorted(
                sections[key],
                key=lambda row: (
                    -cls._safe_float(row.get("valor_total")),
                    -cls._safe_float(row.get("saldo_sistema")),
                    str(row.get("descricao") or "").lower(),
                ),
            )

        return sections

    @classmethod
    def _merge_row(cls, ws, row: int, max_col: int, value: str, *, font: Font, fill: PatternFill | None = None, alignment: Alignment | None = None):
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max_col)
        cell = ws.cell(row=row, column=1)
        cell.value = value
        cell.font = font
        if fill is not None:
            cell.fill = fill
        cell.alignment = alignment or Alignment(horizontal="left", vertical="center")

    @classmethod
    def _style_section_banner(cls, ws, *, row: int, max_col: int, title: str, color: str) -> None:
        cls._merge_row(
            ws,
            row,
            max_col,
            title,
            font=Font(size=11, bold=True, color=cls.COLOR_WHITE),
            fill=PatternFill(start_color=color, end_color=color, fill_type="solid"),
            alignment=Alignment(horizontal="center", vertical="center"),
        )
        ws.row_dimensions[row].height = 20

    @classmethod
    def _apply_report_header(cls, ws, *, title: str, scope_label: str, max_col: int, meta_lines: list[str] | None = None) -> int:
        ws.sheet_view.showGridLines = False
        row = 1
        cls._merge_row(
            ws,
            row,
            max_col,
            title,
            font=Font(size=14, bold=True, color=cls.COLOR_WHITE),
            fill=PatternFill(start_color=cls.COLOR_HEADER, end_color=cls.COLOR_HEADER, fill_type="solid"),
            alignment=Alignment(horizontal="center", vertical="center"),
        )
        ws.row_dimensions[row].height = 24
        row += 1

        for line in get_company_header_lines():
            cls._merge_row(
                ws,
                row,
                max_col,
                line,
                font=Font(size=10, bold=True, color=cls.COLOR_HEADER_DARK),
                alignment=Alignment(horizontal="center", vertical="center"),
            )
            row += 1

        for line in [
            f"Escopo: {scope_label}",
            f"Gerado em: {TimeService.now_local().strftime('%d/%m/%Y às %H:%M')}",
            *((meta_lines or [])),
        ]:
            cls._merge_row(
                ws,
                row,
                max_col,
                line,
                font=Font(size=10, color=cls.COLOR_MUTED),
                alignment=Alignment(horizontal="center", vertical="center"),
            )
            row += 1

        # Linha livre antes do conteúdo: o botão de volta ao Painel Visual (1ª aba).
        link_voltar(ws, row, min(max_col, 3))
        return row + 1

    @classmethod
    def _style_table_header(cls, ws, row: int, headers: list[str]) -> None:
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col_num)
            cell.value = header
            cell.font = Font(bold=True, color=cls.COLOR_WHITE, size=10)
            cell.fill = PatternFill(start_color=cls.COLOR_HEADER, end_color=cls.COLOR_HEADER, fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = cls.BORDER_THIN

    @classmethod
    def _style_table_row(cls, ws, row: int, max_col: int, *, alert: bool = False) -> None:
        fill_color = cls.COLOR_ALERT if alert else (cls.COLOR_LIGHT_ALT if row % 2 == 0 else cls.COLOR_WHITE)
        fill = PatternFill(start_color=fill_color, end_color=fill_color, fill_type="solid")
        for col in range(1, max_col + 1):
            cell = ws.cell(row=row, column=col)
            cell.border = cls.BORDER_THIN
            cell.fill = fill
            # Centro na vertical: as linhas com foto são mais altas que o texto.
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    @classmethod
    def _set_widths(cls, ws, widths: dict[str, float]) -> None:
        for column, width in widths.items():
            ws.column_dimensions[column].width = width

    @classmethod
    def _add_ranking_chart(
        cls,
        ws,
        *,
        title: str,
        header_row: int,
        category_col: int,
        value_col: int,
        data_start_row: int,
        data_end_row: int,
        anchor: str,
        color: str,
        value_axis_title: str,
    ) -> float:
        """Põe o gráfico de barras; devolve a altura dele em px (0 se não houver dados)."""
        if data_end_row < data_start_row:
            return 0.0

        row_count = max(1, data_end_row - data_start_row + 1)
        data = Reference(ws, min_col=value_col, min_row=header_row, max_row=data_end_row)
        categories = Reference(ws, min_col=category_col, min_row=data_start_row, max_row=data_end_row)

        chart = BarChart()
        chart.type = "bar"
        chart.style = 10
        chart.title = title
        chart.grouping = "clustered"
        chart.overlap = 0
        chart.height = min(cls.RANKING_CHART_MAX_HEIGHT, max(cls.RANKING_CHART_MIN_HEIGHT, 2.6 + (row_count * 0.82)))
        chart.width = cls.RANKING_CHART_WIDTH
        chart.gapWidth = 45
        chart.y_axis.title = None
        chart.x_axis.title = None
        chart.legend = None
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(categories)
        chart.x_axis.numFmt = '"R$" #,##0.00' if 'R$' in value_axis_title else '#,##0'

        if chart.series:
            series = chart.series[0]
            series.graphicalProperties.solidFill = color
            series.graphicalProperties.line.solidFill = color

        chart.dataLabels = DataLabelList()
        chart.dataLabels.showVal = True
        chart.dataLabels.dLblPos = "outEnd"
        ws.add_chart(chart, anchor)
        return chart.height * 96 / 2.54  # cm -> px

    @classmethod
    def _add_timeline_chart(cls, ws, *, header_row: int, data_start_row: int, data_end_row: int, anchor: str) -> None:
        if data_end_row < data_start_row:
            return

        data = Reference(ws, min_col=2, max_col=4, min_row=header_row, max_row=data_end_row)
        categories = Reference(ws, min_col=1, min_row=data_start_row, max_row=data_end_row)

        chart = LineChart()
        chart.style = 2
        chart.title = "Timeline de movimentações"
        chart.y_axis.title = None
        chart.x_axis.title = None
        chart.height = cls.TIMELINE_CHART_HEIGHT
        chart.width = cls.TIMELINE_CHART_WIDTH
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(categories)

        colors = [cls.COLOR_SUCCESS, cls.COLOR_DANGER, cls.COLOR_HEADER_DARK]
        for index, series in enumerate(chart.series):
            color = colors[index] if index < len(colors) else cls.COLOR_HEADER
            series.graphicalProperties.line.solidFill = color
            series.graphicalProperties.solidFill = color

        ws.add_chart(chart, anchor)

    @classmethod
    def _create_accounting_snapshot_sheet(
        cls,
        wb: Workbook,
        category_analysis: dict[str, dict[str, Any]],
        items: list[dict[str, Any]],
        scope_label: str,
    ) -> None:
        ws = wb.create_sheet("Fotografia Contabil")
        total_valor_real = round(sum(cls._safe_float(item["valor_total_real"]) for item in items), 2)
        total_valor_estimado = round(sum(cls._safe_float(item["valor_total_estimado"]) for item in items), 2)
        total_reposicao = round(sum(cls._safe_float(item.get("valor_reposicao_total")) for item in items), 2)
        total_itens_com_saldo = sum(1 for item in items if cls._safe_float(item["saldo_base"]) > 0)
        total_entradas = sum(int(item.get("entrada_eventos") or 0) for item in items)
        total_saidas = sum(int(item.get("saida_eventos") or 0) for item in items)
        total_sem_preco = sum(1 for item in items if cls._safe_float(item.get("preco_unitario_base")) <= 0)
        total_alertas = sum(1 for item in items if item.get("has_price_alert") or item.get("preco_reposicao_bloqueado"))
        ultima_movimentacao = max((item.get("ultima_movimentacao_dt") for item in items if item.get("ultima_movimentacao_dt")), default=None)

        row = cls._apply_report_header(
            ws,
            title="FOTOGRAFIA CONTABIL DO ALMOXARIFADO",
            scope_label=scope_label,
            max_col=8,
            meta_lines=[
                "Retrato do estoque na data do download, com valores e alertas para apoio a auditoria contabil.",
                "Quantidades heterogeneas nao sao somadas entre unidades diferentes; os valores usam o saldo fisico consolidado por item.",
            ],
        )

        cls._merge_row(
            ws,
            row,
            8,
            "QUADRO DE CORTE",
            font=Font(size=11, bold=True, color=cls.COLOR_HEADER_DARK),
            fill=PatternFill(start_color=cls.COLOR_PANEL, end_color=cls.COLOR_PANEL, fill_type="solid"),
        )
        row += 1

        metrics = [
            ("Itens no escopo", len(items), "Total de itens considerados no XLS."),
            ("Itens com saldo fisico", total_itens_com_saldo, "Itens com saldo maior que zero na data da fotografia."),
            ("Categorias no escopo", len(category_analysis), "Categorias contempladas pelo recorte exportado."),
            ("Movimentos de entrada", total_entradas, "Quantidade de eventos historicos de entrada vinculados aos itens."),
            ("Movimentos de saida", total_saidas, "Quantidade de eventos historicos de saida vinculados aos itens."),
            ("Valor documentado", total_valor_real, "Valor com preco documentado ou tratado como real pelo cadastro."),
            ("Valor estimado", total_valor_estimado, "Valor estimado por ausencia de preco documentado completo."),
            ("Reposicao do saldo atual", total_reposicao, "Custo estimado para recompor o saldo fisico atual."),
            ("Itens sem preco base", total_sem_preco, "Itens que exigem saneamento de preco para fechamento contabil."),
            ("Alertas de auditoria", total_alertas, "Itens com alerta de precificacao ou reposicao bloqueada."),
            ("Ultima movimentacao", cls._format_datetime(ultima_movimentacao), "Movimento mais recente dentro do escopo."),
        ]
        for label, value, note in metrics:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            ws.merge_cells(start_row=row, start_column=3, end_row=row, end_column=4)
            ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=8)
            ws.cell(row=row, column=1, value=label)
            ws.cell(row=row, column=3, value=value)
            ws.cell(row=row, column=5, value=note)
            if isinstance(value, float):
                ws.cell(row=row, column=3).number_format = '"R$" #,##0.00'
            for col in (1, 3, 5):
                cell = ws.cell(row=row, column=col)
                cell.border = cls.BORDER_THIN
                cell.fill = PatternFill(start_color=cls.COLOR_LIGHT_ALT if row % 2 else cls.COLOR_LIGHT, end_color=cls.COLOR_LIGHT_ALT if row % 2 else cls.COLOR_LIGHT, fill_type="solid")
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            ws.cell(row=row, column=1).font = Font(bold=True, color=cls.COLOR_TEXT)
            ws.cell(row=row, column=3).font = Font(bold=True, color=cls.COLOR_HEADER_DARK)
            ws.cell(row=row, column=5).font = Font(size=9, color=cls.COLOR_MUTED)
            row += 1

        row += 1
        category_headers = ["Categoria", "Itens", "Itens com saldo", "Entradas", "Saidas", "Valor documentado", "Valor estimado", "Valor total"]
        cls._style_table_header(ws, row, category_headers)
        header_row = row
        row += 1
        # _analyze_by_category guarda total_itens, valor_real e valor_estimado (não há "itens" nem "valor_total"):
        # antes, a coluna Itens e o Valor total saíam zerados e a ordem ficava solta (24/12/2026).
        def category_total(data: dict[str, Any]) -> float:
            return round(cls._safe_float(data.get("valor_real")) + cls._safe_float(data.get("valor_estimado")), 2)

        for category, data in sorted(category_analysis.items(), key=lambda current: (-category_total(current[1]), current[0])):
            ws.cell(row=row, column=1, value=category)
            ws.cell(row=row, column=2, value=int(data.get("total_itens") or 0))
            ws.cell(row=row, column=3, value=int(data.get("itens_com_saldo") or 0))
            ws.cell(row=row, column=4, value=int(data.get("entrada_eventos") or 0))
            ws.cell(row=row, column=5, value=int(data.get("saida_eventos") or 0))
            ws.cell(row=row, column=6, value=round(cls._safe_float(data.get("valor_real")), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=7, value=round(cls._safe_float(data.get("valor_estimado")), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=8, value=category_total(data)).number_format = '"R$" #,##0.00'
            cls._style_table_row(ws, row, 8)
            for col in range(2, 9):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
            row += 1

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:H{max(row - 1, header_row)}"
        cls._set_widths(ws, {
            "A": 28,
            "B": 12,
            "C": 16,
            "D": 12,
            "E": 12,
            "F": 18,
            "G": 18,
            "H": 18,
        })

    @classmethod
    def _create_executive_summary_sheet(
        cls,
        wb: Workbook,
        category_analysis: dict[str, dict[str, Any]],
        items: list[dict[str, Any]],
        timeline: list[dict[str, Any]],
        scope_label: str,
    ) -> None:
        ws = wb.create_sheet("Resumo Executivo")
        total_valor_real = round(sum(cls._safe_float(item["valor_total_real"]) for item in items), 2)
        total_valor_estimado = round(sum(cls._safe_float(item["valor_total_estimado"]) for item in items), 2)
        total_reposicao = round(sum(cls._safe_float(item.get("valor_reposicao_total")) for item in items), 2)
        total_economia_mercado = round(sum(cls._safe_float(item.get("economia_potencial")) for item in items), 2)
        total_alertas = sum(1 for item in items if item["has_price_alert"])
        total_precos_bloqueados = sum(1 for item in items if item.get("price_blocked") or item.get("preco_reposicao_bloqueado"))
        total_itens_com_saldo = sum(1 for item in items if cls._safe_float(item["saldo_base"]) > 0)
        ultima_movimentacao = max((item.get("ultima_movimentacao_dt") for item in items if item.get("ultima_movimentacao_dt")), default=None)

        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - RESUMO EXECUTIVO",
            scope_label=scope_label,
            max_col=9,
            meta_lines=[
                "Leitura consolidada com cabecalho operacional, timeline e alertas de precificacao.",
                "Obs.: o consolidado evita somar quantidades fisicas heterogeneas entre itens de unidades diferentes.",
            ],
        )

        metrics = [
            ("Itens no escopo", str(len(items))),
            ("Categorias ativas", str(len(category_analysis))),
            ("Itens com saldo", str(total_itens_com_saldo)),
            ("Valor documentado", f"R$ {total_valor_real:,.2f}"),
            ("Valor estimado", f"R$ {total_valor_estimado:,.2f}"),
            ("Reposição do saldo atual", f"R$ {total_reposicao:,.2f}"),
            ("Economia potencial externa", f"R$ {total_economia_mercado:,.2f}"),
            ("Alertas de preco", str(total_alertas)),
            ("Preços bloqueados", str(total_precos_bloqueados)),
            ("Ultima movimentacao", cls._format_datetime(ultima_movimentacao)),
        ]

        panel_title_row = row
        cls._merge_row(
            ws,
            panel_title_row,
            9,
            "PAINEL EXECUTIVO",
            font=Font(size=11, bold=True, color=cls.COLOR_HEADER_DARK),
            fill=PatternFill(start_color=cls.COLOR_PANEL, end_color=cls.COLOR_PANEL, fill_type="solid"),
        )
        row += 1
        for label, value in metrics:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
            ws.merge_cells(start_row=row, start_column=4, end_row=row, end_column=6)
            ws.merge_cells(start_row=row, start_column=7, end_row=row, end_column=9)
            left = ws.cell(row=row, column=1)
            center = ws.cell(row=row, column=4)
            right = ws.cell(row=row, column=7)
            left.value = label
            center.value = value
            if label == "Alertas de preco":
                right.value = "Linhas em alerta aparecem destacadas no detalhamento."
            elif label == "Preços bloqueados":
                right.value = "Preço de lote sem fator não entra no consolidado."
            elif label == "Reposição do saldo atual":
                right.value = "Custo para repor o saldo físico na data do download."
            else:
                right.value = ""
            left.font = Font(bold=True, color=cls.COLOR_TEXT)
            center.font = Font(bold=True, color=cls.COLOR_HEADER_DARK)
            right.font = Font(size=9, color=cls.COLOR_MUTED)
            for cell in (left, center, right):
                cell.border = cls.BORDER_THIN
                cell.fill = PatternFill(start_color=cls.COLOR_LIGHT if row % 2 else cls.COLOR_LIGHT_ALT, end_color=cls.COLOR_LIGHT if row % 2 else cls.COLOR_LIGHT_ALT, fill_type="solid")
                cell.alignment = Alignment(horizontal="left", vertical="center")
            row += 1

        row += 1
        headers = [
            "Categoria",
            "Itens",
            "Itens com saldo",
            "Mov. entradas",
            "Mov. saidas",
            "Valor documentado",
            "Valor estimado",
            "Alertas",
            "Ultima movimentacao",
        ]
        header_row = row
        cls._style_table_header(ws, header_row, headers)
        row += 1

        for category_name, data in sorted(category_analysis.items(), key=lambda row_data: (-(row_data[1]["valor_real"] + row_data[1]["valor_estimado"]), row_data[0])):
            ws.cell(row=row, column=1, value=category_name)
            ws.cell(row=row, column=2, value=int(data["total_itens"] or 0))
            ws.cell(row=row, column=3, value=int(data["itens_com_saldo"] or 0))
            ws.cell(row=row, column=4, value=int(data["entrada_eventos"] or 0))
            ws.cell(row=row, column=5, value=int(data["saida_eventos"] or 0))
            ws.cell(row=row, column=6, value=round(cls._safe_float(data["valor_real"]), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=7, value=round(cls._safe_float(data["valor_estimado"]), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=8, value=int(data["itens_com_alerta"] or 0))
            ws.cell(row=row, column=9, value=cls._format_datetime(data.get("ultima_movimentacao_dt")))
            cls._style_table_row(ws, row, 9, alert=bool(data.get("itens_com_alerta")))
            for col in range(2, 9):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row, column=9).alignment = Alignment(horizontal="left", vertical="center")
            row += 1

        note_row = row + 1
        recent_window = timeline[-3:] if len(timeline) >= 3 else timeline
        timeline_note = " | ".join(
            f"{entry['period_label']}: {entry['movimentacoes']} movimentos"
            for entry in recent_window
        ) or "Sem movimentacoes no periodo auditado."
        cls._merge_row(
            ws,
            note_row,
            9,
            f"TIMELINE RECENTE: {timeline_note}",
            font=Font(size=10, italic=True, color=cls.COLOR_MUTED),
        )

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:I{row - 1}"
        cls._set_widths(ws, {
            "A": 28,
            "B": 10,
            "C": 14,
            "D": 13,
            "E": 13,
            "F": 18,
            "G": 18,
            "H": 10,
            "I": 22,
        })

    @classmethod
    def _create_timeline_sheet(cls, wb: Workbook, timeline: list[dict[str, Any]], scope_label: str) -> None:
        ws = wb.create_sheet("Timeline")
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - TIMELINE OPERACIONAL",
            scope_label=scope_label,
            max_col=7,
            meta_lines=[
                "Timeline mensal de eventos de entrada e saida dentro do escopo selecionado.",
                "Os valores abaixo representam contagem de movimentos, itens e categorias, evitando mistura de unidades fisicas.",
            ],
        )

        headers = [
            "Periodo",
            "Entradas",
            "Saidas",
            "Mov. totais",
            "Itens movimentados",
            "Categorias ativas",
            "Ultimo evento do periodo",
        ]
        header_row = row
        cls._style_table_header(ws, header_row, headers)
        row += 1

        for entry in timeline:
            ws.cell(row=row, column=1, value=entry["period_label"])
            ws.cell(row=row, column=2, value=int(entry["entradas"] or 0))
            ws.cell(row=row, column=3, value=int(entry["saidas"] or 0))
            ws.cell(row=row, column=4, value=int(entry["movimentacoes"] or 0))
            ws.cell(row=row, column=5, value=int(entry["itens_movimentados"] or 0))
            ws.cell(row=row, column=6, value=int(entry["categorias_ativas"] or 0))
            ws.cell(row=row, column=7, value=entry["ultimo_evento_label"])
            cls._style_table_row(ws, row, 7)
            for col in range(2, 7):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
            row += 1

        cls._add_timeline_chart(
            ws,
            header_row=header_row,
            data_start_row=header_row + 1,
            data_end_row=row - 1,
            anchor="I3",
        )

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:G{max(row - 1, header_row)}"
        cls._set_widths(ws, {
            "A": 12,
            "B": 10,
            "C": 10,
            "D": 12,
            "E": 18,
            "F": 16,
            "G": 42,
            "I": 3,
            "J": 12,
            "K": 12,
            "L": 12,
            "M": 12,
            "N": 12,
            "O": 12,
            "P": 12,
            "Q": 12,
            "R": 12,
        })

    @classmethod
    def _create_brand_analysis_sheet(cls, wb: Workbook, brand_analysis: dict[str, dict[str, Any]], scope_label: str) -> None:
        ws = wb.create_sheet("Marcas e Cobertura")
        total_value = round(sum(cls._safe_float(row["valor_total"]) for row in brand_analysis.values()), 2)
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - MARCAS E COBERTURA",
            scope_label=scope_label,
            max_col=6,
            meta_lines=[
                f"Valor total analisado nesta aba: R$ {total_value:,.2f}",
                "A cobertura por marca ajuda a identificar concentracao de valor e lacunas de cadastro.",
            ],
        )

        headers = ["Categoria", "Marca", "Itens", "Itens com saldo", "Valor total", "Alertas"]
        header_row = row
        cls._style_table_header(ws, header_row, headers)
        row += 1

        for data in sorted(brand_analysis.values(), key=lambda current: (-current["valor_total"], current["categoria"], current["marca"])):
            ws.cell(row=row, column=1, value=data["categoria"])
            ws.cell(row=row, column=2, value=data["marca"])
            ws.cell(row=row, column=3, value=int(data["total_itens"] or 0))
            ws.cell(row=row, column=4, value=int(data["itens_com_saldo"] or 0))
            ws.cell(row=row, column=5, value=round(cls._safe_float(data["valor_total"]), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=6, value=int(data["itens_com_alerta"] or 0))
            cls._style_table_row(ws, row, 6, alert=bool(data.get("itens_com_alerta")))
            for col in range(3, 7):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
            row += 1

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:F{row - 1}"
        cls._set_widths(ws, {
            "A": 28,
            "B": 24,
            "C": 10,
            "D": 15,
            "E": 16,
            "F": 10,
        })

    @classmethod
    def _create_replacement_market_sheet(
        cls,
        wb: Workbook,
        items: list[dict[str, Any]],
        market_analysis: dict[str, Any],
        scope_label: str,
        fotos: FotosDosItens,
    ) -> None:
        ws = wb.create_sheet("Reposicao e Mercado")
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - REPOSICAO E MERCADO",
            scope_label=scope_label,
            max_col=12,
            meta_lines=[
                "Custo para repor o saldo fisico atual na data do download e comparativo com cotacoes externas ja capturadas.",
                "Precos de lote/pacote sem fator confiavel ficam bloqueados para nao inflar o total por unidade interna.",
            ],
        )

        metrics = [
            ("Custo de reposicao do saldo", round(cls._safe_float(market_analysis.get("replacement_total")), 2), "Valor estimado para recompor o estoque atual."),
            ("Base externa capturada", round(cls._safe_float(market_analysis.get("market_total")), 2), "Soma dos itens com cotacao potencial normalizada."),
            ("Economia potencial", round(cls._safe_float(market_analysis.get("savings_total")), 2), "Diferenca quando cotacao externa e menor que a referencia usada."),
            ("Precos bloqueados", len(market_analysis.get("blocked_lot_prices") or []), "Itens com lote/pacote sem fator de conversao confiavel."),
        ]
        for label, value, note in metrics:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
            ws.merge_cells(start_row=row, start_column=4, end_row=row, end_column=5)
            ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=12)
            ws.cell(row=row, column=1, value=label)
            ws.cell(row=row, column=4, value=value)
            ws.cell(row=row, column=6, value=note)
            if isinstance(value, float):
                ws.cell(row=row, column=4).number_format = '"R$" #,##0.00'
            for col in (1, 4, 6):
                cell = ws.cell(row=row, column=col)
                cell.font = Font(bold=True, color=cls.COLOR_HEADER_DARK if col != 6 else cls.COLOR_MUTED)
                cell.fill = PatternFill(start_color=cls.COLOR_LIGHT_ALT, end_color=cls.COLOR_LIGHT_ALT, fill_type="solid")
                cell.border = cls.BORDER_THIN
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            row += 1

        row += 1
        headers = [
            "Foto",
            "Codigo",
            "Descricao",
            "Categoria",
            "Saldo fisico",
            "Preco reposicao base",
            "Preco bruto",
            "Valor reposicao",
            "Menor externo base",
            "Fornecedor externo",
            "Economia potencial",
            "Apoio / alerta",
        ]
        header_row = row
        cls._style_table_header(ws, header_row, headers)
        row += 1

        sorted_items = sorted(items, key=lambda current: cls._safe_float(current.get("valor_reposicao_total")), reverse=True)
        for item in sorted_items:
            apoio_parts = []
            if item.get("preco_reposicao_alerta"):
                apoio_parts.append(str(item.get("preco_reposicao_alerta")))
            if item.get("mercado_alerta"):
                apoio_parts.append(str(item.get("mercado_alerta")))
            if item.get("mercado_titulo"):
                apoio_parts.append(f"Cotacao: {item.get('mercado_titulo')}")
            if item.get("mercado_url"):
                apoio_parts.append(str(item.get("mercado_url")))
            ws.cell(row=row, column=2, value=item["codigo"])
            ws.cell(row=row, column=3, value=item["descricao"])
            ws.cell(row=row, column=4, value=item["categoria"])
            ws.cell(row=row, column=5, value=item["saldo_display"])
            ws.cell(row=row, column=6, value=round(cls._safe_float(item.get("preco_reposicao_base")), 6)).number_format = '"R$" #,##0.000000'
            ws.cell(row=row, column=7, value=round(cls._safe_float(item.get("preco_reposicao_bruto")), 6)).number_format = '"R$" #,##0.000000'
            ws.cell(row=row, column=8, value=round(cls._safe_float(item.get("valor_reposicao_total")), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=9, value=round(cls._safe_float(item.get("mercado_menor_preco_base")), 6)).number_format = '"R$" #,##0.000000'
            ws.cell(row=row, column=10, value=item.get("mercado_fornecedor") or "-")
            ws.cell(row=row, column=11, value=round(cls._safe_float(item.get("economia_potencial")), 2)).number_format = '"R$" #,##0.00'
            ws.cell(row=row, column=12, value=" | ".join(apoio_parts) or "-")
            cls._style_table_row(ws, row, 12, alert=bool(item.get("preco_reposicao_bloqueado") or item.get("economia_potencial")))
            for col in (6, 7, 8, 9, 11):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            fotos.na_tabela(ws, row, item["codigo"])
            row += 1

        chart_end = min(row - 1, header_row + 10)
        cls._add_ranking_chart(
            ws,
            title="Top reposicao por item",
            header_row=header_row,
            category_col=3,
            value_col=8,
            data_start_row=header_row + 1,
            data_end_row=chart_end,
            anchor="O8",
            color=cls.COLOR_HEADER_DARK,
            value_axis_title="Valor de reposicao (R$)",
        )

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:L{max(row - 1, header_row)}"
        cls._set_widths(ws, {
            "A": 8.5,
            "B": 16,
            "C": 42,
            "D": 22,
            "E": 26,
            "F": 18,
            "G": 16,
            "H": 18,
            "I": 18,
            "J": 24,
            "K": 18,
            "L": 56,
            "O": 12,
            "P": 12,
            "Q": 12,
            "R": 12,
            "S": 12,
        })

    @classmethod
    def _create_operational_usage_sheet(cls, wb: Workbook, usage_analysis: dict[str, list[dict[str, Any]]], scope_label: str) -> None:
        ws = wb.create_sheet("Uso Operacional")
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - USO OPERACIONAL",
            scope_label=scope_label,
            max_col=8,
            meta_lines=[
                "Onde o estoque e mais usado, com leitura por local/centro de custo e por atividade operacional.",
                "Valor de consumo e aproximado: quantidade registrada na saida multiplicada pelo preco base saneado.",
            ],
        )

        sections = [
            ("LOCAIS / CENTROS DE CUSTO COM MAIS SAIDAS", usage_analysis.get("contexts") or [], cls.COLOR_HEADER_DARK),
            ("ATIVIDADES OPERACIONAIS COM MAIS SAIDAS", usage_analysis.get("activities") or [], cls.COLOR_SUCCESS),
        ]
        headers = ["#", "Contexto", "Saidas", "Itens distintos", "Categorias", "Valor aprox.", "Ultima saida", "Leitura"]

        for title, rows, color in sections:
            section_start = row
            cls._style_section_banner(ws, row=row, max_col=8, title=title, color=color)
            row += 1
            header_row = row
            cls._style_table_header(ws, header_row, headers)
            row += 1
            data_start = row
            if not rows:
                cls._merge_row(
                    ws,
                    row,
                    8,
                    "Nenhuma saida registrada para esta leitura.",
                    font=Font(size=10, italic=True, color=cls.COLOR_MUTED),
                    fill=PatternFill(start_color=cls.COLOR_LIGHT, end_color=cls.COLOR_LIGHT, fill_type="solid"),
                    alignment=Alignment(horizontal="center", vertical="center"),
                )
                row += 2
                continue
            for index, data in enumerate(rows[:30], 1):
                ws.cell(row=row, column=1, value=index)
                ws.cell(row=row, column=2, value=data["label"])
                ws.cell(row=row, column=3, value=int(data["eventos"] or 0))
                ws.cell(row=row, column=4, value=int(data["itens_distintos"] or 0))
                ws.cell(row=row, column=5, value=int(data["categorias_distintas"] or 0))
                ws.cell(row=row, column=6, value=round(cls._safe_float(data["valor_aproximado"]), 2)).number_format = '"R$" #,##0.00'
                ws.cell(row=row, column=7, value=data["ultima_saida_label"])
                ws.cell(row=row, column=8, value="Priorize auditoria de consumo, par minimo e reposicao para contextos recorrentes.")
                cls._style_table_row(ws, row, 8)
                for col in (1, 3, 4, 5, 6):
                    ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                row += 1
            data_end = row - 1
            cls._add_ranking_chart(
                ws,
                title=title.title(),
                header_row=header_row,
                category_col=2,
                value_col=3,
                data_start_row=data_start,
                data_end_row=min(data_end, data_start + 9),
                anchor=f"J{section_start}",
                color=color,
                value_axis_title="Saidas (eventos)",
            )
            row = max(row + 2, section_start + 24)

        ws.freeze_panes = "A8"
        cls._set_widths(ws, {
            "A": 5,
            "B": 42,
            "C": 10,
            "D": 14,
            "E": 12,
            "F": 16,
            "G": 18,
            "H": 48,
            "J": 12,
            "K": 12,
            "L": 12,
            "M": 12,
            "N": 12,
            "O": 12,
        })

    @classmethod
    def _create_rankings_sheet(cls, wb: Workbook, rankings: dict[str, list[dict[str, Any]]], scope_label: str, fotos: FotosDosItens) -> None:
        ws = wb.create_sheet("Rankings")
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - RANKINGS DE LEITURA",
            scope_label=scope_label,
            max_col=20,
            meta_lines=[
                "Rankings priorizam comparacoes monetarias e frequencia de eventos, evitando mistura de quantidades fisicas incompatíveis.",
            ],
        )

        sections = [
            {
                "title": "TOP 10 MAIOR VALOR EM ESTOQUE",
                "color": cls.COLOR_DANGER,
                "rows": rankings.get("mais_caros") or [],
                "headers": ["Foto", "#", "Codigo", "Descricao", "Categoria", "Marca", "Valor total"],
                "chart_title": "Itens com maior valor em estoque",
                "chart_value_title": "Valor em estoque (R$)",
                "type": "valor",
            },
            {
                "title": "TOP 10 MAIOR FREQUENCIA DE SAIDAS",
                "color": cls.COLOR_SUCCESS,
                "rows": rankings.get("mais_usados") or [],
                "headers": ["Foto", "#", "Codigo", "Descricao", "Categoria", "Marca", "Saidas"],
                "chart_title": "Itens com mais saidas",
                "chart_value_title": "Saidas (eventos)",
                "type": "saida_eventos",
            },
            {
                "title": "TOP 10 MAIOR MOVIMENTACAO TOTAL",
                "color": cls.COLOR_HEADER_DARK,
                "rows": rankings.get("mais_movimentados") or [],
                "headers": ["Foto", "#", "Codigo", "Descricao", "Categoria", "Marca", "Mov. totais"],
                "chart_title": "Itens mais movimentados",
                "chart_value_title": "Movimentos (eventos)",
                "type": "total_movimentacoes",
            },
            {
                "title": "TOP 10 ALERTAS DE PRECIFICACAO",
                "color": cls.COLOR_WARNING,
                "rows": rankings.get("com_alerta") or [],
                "headers": ["Foto", "#", "Codigo", "Descricao", "Categoria", "Valor total", "Sinalizacao"],
                "chart_title": None,
                "chart_value_title": None,
                "type": "alerta",
            },
        ]

        current_row = row
        for section in sections:
            section_start_row = current_row
            cls._style_section_banner(
                ws,
                row=current_row,
                max_col=20,
                title=section["title"],
                color=section["color"],
            )
            current_row += 1

            header_row = current_row
            cls._style_table_header(ws, header_row, section["headers"])
            current_row += 1

            data_start_row = current_row
            for index, item in enumerate(section["rows"], 1):
                ws.cell(row=current_row, column=2, value=index)
                ws.cell(row=current_row, column=3, value=item["codigo"])
                ws.cell(row=current_row, column=4, value=item["descricao"])
                ws.cell(row=current_row, column=5, value=item["categoria"])
                if section["type"] == "valor":
                    ws.cell(row=current_row, column=6, value=item["marca"] or "N/D")
                    ws.cell(row=current_row, column=7, value=round(cls._safe_float(item["valor_total"]), 2)).number_format = '"R$" #,##0.00'
                elif section["type"] == "saida_eventos":
                    ws.cell(row=current_row, column=6, value=item["marca"] or "N/D")
                    ws.cell(row=current_row, column=7, value=int(item["saida_eventos"] or 0))
                elif section["type"] == "total_movimentacoes":
                    ws.cell(row=current_row, column=6, value=item["marca"] or "N/D")
                    ws.cell(row=current_row, column=7, value=int(item["total_movimentacoes"] or 0))
                else:
                    ws.cell(row=current_row, column=6, value=round(cls._safe_float(item["valor_total"]), 2)).number_format = '"R$" #,##0.00'
                    ws.cell(row=current_row, column=7, value=item["price_alert"] or item.get("mercado_alerta") or "-")
                cls._style_table_row(ws, current_row, 7, alert=item["has_price_alert"])
                ws.cell(row=current_row, column=2).alignment = Alignment(horizontal="center", vertical="center")
                fotos.na_tabela(ws, current_row, item["codigo"])
                current_row += 1

            data_end_row = current_row - 1
            if section["chart_title"]:
                chart_height = cls._add_ranking_chart(
                    ws,
                    title=section["chart_title"],
                    header_row=header_row,
                    category_col=4,
                    value_col=7,
                    data_start_row=data_start_row,
                    data_end_row=data_end_row,
                    anchor=f"I{header_row}",  # abaixo da faixa da seção, que fica legível
                    color=section["color"],
                    value_axis_title=section["chart_value_title"],
                )
                # Próxima seção abaixo da tabela e do gráfico (as linhas com foto são mais altas).
                current_row = max(current_row + 2, linha_depois_de(ws, header_row, chart_height) + 2)
            else:
                current_row += 2

        ws.freeze_panes = f"A{row + 1}"
        cls._set_widths(ws, {
            "A": 8.5,
            "B": 5,
            "C": 16,
            "D": 44,
            "E": 24,
            "F": 18,
            "G": 22,
            "H": 3,
            "I": 12,
            "J": 12,
            "K": 12,
            "L": 12,
            "M": 12,
            "N": 12,
            "O": 12,
            "P": 12,
            "Q": 12,
            "R": 12,
            "S": 12,
            "T": 12,
        })

    @classmethod
    def _create_inconsistency_sheet(cls, wb: Workbook, analysis: dict[str, list[dict[str, Any]]], scope_label: str, fotos: FotosDosItens) -> None:
        ws = wb.create_sheet("Inconsistencias")
        confirmed = analysis.get("confirmed") or []
        probable = analysis.get("probable") or []
        future = analysis.get("future") or []

        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - INCONSISTENCIAS E RISCOS",
            scope_label=scope_label,
            max_col=10,
            meta_lines=[
                "Esta aba separa o que ja esta inconsistente, o que parece inconsistente e o que pode voltar a quebrar futuramente.",
                "Ela usa sinais do proprio GALINT: toolkit divergente, embalagem sem fator confiavel e alertas de precificacao.",
            ],
        )

        summary_metrics = [
            ("Inconsistencias confirmadas", len(confirmed), cls.COLOR_DANGER),
            ("Provaveis inconsistencias", len(probable), cls.COLOR_WARNING),
            ("Riscos futuros", len(future), cls.COLOR_HEADER_DARK),
        ]
        for label, value, color in summary_metrics:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
            ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=10)
            left = ws.cell(row=row, column=1)
            right = ws.cell(row=row, column=5)
            left.value = label
            right.value = value
            left.font = Font(bold=True, color=cls.COLOR_TEXT)
            right.font = Font(bold=True, color=color)
            for cell in (left, right):
                cell.border = cls.BORDER_THIN
                cell.fill = PatternFill(start_color=cls.COLOR_LIGHT_ALT, end_color=cls.COLOR_LIGHT_ALT, fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            row += 1

        row += 1
        section_specs = [
            ("INCONSISTENCIAS CONFIRMADAS", confirmed, cls.COLOR_DANGER),
            ("PROVAVEIS INCONSISTENCIAS", probable, cls.COLOR_WARNING),
            ("RISCOS FUTUROS", future, cls.COLOR_HEADER_DARK),
        ]
        headers = ["Foto", "#", "Codigo", "Descricao", "Categoria", "Saldo sistema", "Valor estoque", "Sinal", "Leitura de apoio", "Impacto"]

        for title, rows, color in section_specs:
            cls._style_section_banner(ws, row=row, max_col=10, title=title, color=color)
            row += 1
            header_row = row
            cls._style_table_header(ws, header_row, headers)
            row += 1

            if not rows:
                cls._merge_row(
                    ws,
                    row,
                    10,
                    "Nenhum item identificado nesta faixa de analise.",
                    font=Font(size=10, italic=True, color=cls.COLOR_MUTED),
                    fill=PatternFill(start_color=cls.COLOR_LIGHT, end_color=cls.COLOR_LIGHT, fill_type="solid"),
                    alignment=Alignment(horizontal="center", vertical="center"),
                )
                for col in range(1, 11):
                    ws.cell(row=row, column=col).border = cls.BORDER_THIN
                row += 2
                continue

            for index, entry in enumerate(rows, 1):
                ws.cell(row=row, column=2, value=index)
                ws.cell(row=row, column=3, value=entry["codigo"])
                ws.cell(row=row, column=4, value=entry["descricao"])
                ws.cell(row=row, column=5, value=entry["categoria"])
                ws.cell(row=row, column=6, value=round(cls._safe_float(entry["saldo_sistema"]), 2))
                ws.cell(row=row, column=7, value=round(cls._safe_float(entry["valor_total"]), 2)).number_format = '"R$" #,##0.00'
                ws.cell(row=row, column=8, value=entry["signal"])
                ws.cell(row=row, column=9, value=entry["reference"])
                ws.cell(row=row, column=10, value=entry["impact"])
                cls._style_table_row(ws, row, 10, alert=title != "RISCOS FUTUROS")
                for col in (2, 6, 7):
                    ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
                fotos.na_tabela(ws, row, entry["codigo"])
                row += 1

            row += 2

        ws.freeze_panes = "A8"
        cls._set_widths(ws, {
            "A": 8.5,
            "B": 5,
            "C": 16,
            "D": 38,
            "E": 22,
            "F": 14,
            "G": 16,
            "H": 32,
            "I": 36,
            "J": 42,
        })

    @classmethod
    def _create_detailed_sheet(cls, wb: Workbook, items: list[dict[str, Any]], scope_label: str, fotos: FotosDosItens) -> int:
        """Uma linha por item, com foto na coluna A. A aba Analise P Venda lê estas colunas por letra (B a P)."""
        ws = wb.create_sheet("Detalhamento")
        row = cls._apply_report_header(
            ws,
            title="RELATORIO DE ESCOPO - DETALHAMENTO",
            scope_label=scope_label,
            max_col=15,
            meta_lines=[
                "Detalhamento por item para classificacao de estoque entre Manter e Excesso.",
            ],
        )

        headers = [
            "Foto",
            "Codigo",
            "Descricao",
            "Categoria",
            "Marca",
            "Saldo fisico",
            "Saldo base",
            "Entradas",
            "Saidas",
            "Ult. entrada",
            "Ult. saida",
            "Preco bruto",
            "Origem / sinalizacao",
            "Unidade medida",
            "Situação (Manter/Excesso)",
        ]
        header_row = row
        cls._style_table_header(ws, header_row, headers)
        row += 1

        data_start_row = row
        for item in sorted(items, key=lambda current: (current["categoria"], current["descricao"])):
            ws.cell(row=row, column=2, value=item["codigo"])
            ws.cell(row=row, column=3, value=item["descricao"])
            ws.cell(row=row, column=4, value=item["categoria"])
            ws.cell(row=row, column=5, value=item["marca"] or "N/D")
            ws.cell(row=row, column=6, value=item["saldo_display"])
            ws.cell(row=row, column=7, value=round(cls._safe_float(item["saldo_base"]), 4)).number_format = "#,##0.0000"
            ws.cell(row=row, column=8, value=int(item["entrada_eventos"] or 0))
            ws.cell(row=row, column=9, value=int(item["saida_eventos"] or 0))
            ws.cell(row=row, column=10, value=item["ultima_entrada_label"])
            ws.cell(row=row, column=11, value=item["ultima_saida_label"])
            ws.cell(row=row, column=12, value=round(cls._safe_float(item.get("preco_bruto")), 6)).number_format = '"R$" #,##0.000000'
            signal_parts = [item["origem_preco"]]
            if item.get("price_alert"):
                signal_parts.append(f"Estoque: {item['price_alert']}")
            repo_alert = item.get("preco_reposicao_alerta")
            if repo_alert and repo_alert != item.get("price_alert"):
                signal_parts.append(f"Reposição: {repo_alert}")
            market_alert = item.get("mercado_alerta")
            if market_alert:
                signal_parts.append(f"Mercado: {market_alert}")
            ws.cell(row=row, column=13, value=" | ".join(part for part in signal_parts if part) or "-")
            ws.cell(row=row, column=14, value=item["unidade"] or "N/D")
            ws.cell(row=row, column=15, value="Manter")
            ws.cell(row=row, column=16, value=f'=IF($O{row}="Excesso",COUNTIF($O${data_start_row}:$O{row},"Excesso"),"")')
            cls._style_table_row(ws, row, 15, alert=item["has_price_alert"] or bool(item.get("preco_reposicao_bloqueado")))
            for col in (7, 8, 9, 12):
                ws.cell(row=row, column=col).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row, column=14).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row, column=14).fill = PatternFill(start_color="FDE9D9", end_color="FDE9D9", fill_type="solid")
            ws.cell(row=row, column=15).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(row=row, column=15).fill = PatternFill(start_color="FDE9D9", end_color="FDE9D9", fill_type="solid")
            fotos.na_tabela(ws, row, item["codigo"])
            row += 1

        if row > data_start_row:
            situation_validation = DataValidation(type="list", formula1='"Manter,Excesso"', allow_blank=False)
            unit_validation = DataValidation(type="list", formula1='"Unidade,Metro,Litro,Kg,Rolo,Pacote,Caixa,Fardo,Balde,Bombona,Saco,Peca"', allow_blank=True)
            ws.add_data_validation(situation_validation)
            ws.add_data_validation(unit_validation)
            unit_validation.add(f"N{data_start_row}:N{row - 1}")
            situation_validation.add(f"O{data_start_row}:O{row - 1}")

        ws.freeze_panes = f"A{header_row + 1}"
        ws.auto_filter.ref = f"A{header_row}:O{row - 1}"
        cls._set_widths(ws, {
            "A": 8.5,
            "B": 16,
            "C": 40,
            "D": 24,
            "E": 18,
            "F": 28,
            "G": 12,
            "H": 10,
            "I": 10,
            "J": 18,
            "K": 18,
            "L": 16,
            "M": 52,
            "N": 16,
            "O": 24,
        })
        ws.column_dimensions["P"].hidden = True
        return header_row

    @classmethod
    def _create_sale_analysis_sheet(cls, wb: Workbook, items: list[dict[str, Any]], scope_label: str, *, detail_header_row: int) -> None:
        ws = wb.create_sheet("Analise P Venda")
        row = cls._apply_report_header(
            ws,
            title="ANALISE P/VENDA",
            scope_label=scope_label,
            max_col=15,
            meta_lines=[
                "Visao filtrada dos itens marcados como Excesso na aba Detalhamento.",
                "Preencha quantidade a manter, valor de mercado e uso no condominio para estimar venda.",
            ],
        )

        headers = [
            "Código de barras",
            "Descrição do material",
            "Categoria",
            "Marca",
            "Unidade medida",
            "Data Entrada",
            "Data Saída",
            "Saldo atual",
            "Qtd. para manter",
            "Qtd. para vender",
            "Valor unitário informado",
            "Usa no condomínio? (SIM/NÃO)",
            "Valor unitário de mercado",
            "Valor estimado de venda",
            "Nota fiscal/origem do valor",
        ]
        header_row = row
        cls._style_table_header(ws, header_row, headers)

        detail_first_row = detail_header_row + 1
        detail_last_row = max(detail_first_row, detail_first_row + len(items) - 1)
        data_start_row = header_row + 1
        analysis_rows = max(len(items) + 25, 50)
        data_end_row = data_start_row + analysis_rows - 1
        # Colunas do Detalhamento (a coluna A de lá é a foto; P é o contador de "Excesso").
        lookup_columns = {
            1: "B",
            2: "C",
            3: "D",
            4: "E",
            5: "N",
            6: "J",
            7: "K",
            8: "G",
            11: "L",
            15: "M",
        }
        input_fill = PatternFill(start_color="FDE9D9", end_color="FDE9D9", fill_type="solid")
        formula_fill = PatternFill(start_color=cls.COLOR_LIGHT, end_color=cls.COLOR_LIGHT, fill_type="solid")

        for row_index in range(data_start_row, data_end_row + 1):
            nth = row_index - data_start_row + 1
            index_formula = f'MATCH({nth},Detalhamento!$P${detail_first_row}:$P${detail_last_row},0)'
            for column_index in range(1, 16):
                cell = ws.cell(row=row_index, column=column_index)
                cell.border = cls.BORDER_THIN
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                if column_index in lookup_columns:
                    source_column = lookup_columns[column_index]
                    cell.value = f'=IFERROR(INDEX(Detalhamento!${source_column}${detail_first_row}:${source_column}${detail_last_row},{index_formula}),"")'
                    cell.fill = formula_fill
                elif column_index == 10:
                    cell.value = f'=IF($A{row_index}="","",MAX(0,$H{row_index}-$I{row_index}))'
                    cell.fill = formula_fill
                elif column_index == 14:
                    cell.value = f'=IF($A{row_index}="","",$J{row_index}*$M{row_index})'
                    cell.fill = formula_fill
                if column_index in {8, 9, 10, 11, 13, 14}:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                if column_index in {11, 13, 14}:
                    cell.number_format = '"R$" #,##0.00'
                if column_index in {9, 12, 13}:
                    cell.fill = input_fill

        condo_validation = DataValidation(type="list", formula1='"SIM,NÃO"', allow_blank=True)
        ws.add_data_validation(condo_validation)
        condo_validation.add(f"L{data_start_row}:L{data_end_row}")
        ws.freeze_panes = f"A{data_start_row}"
        ws.auto_filter.ref = f"A{header_row}:O{data_end_row}"
        cls._set_widths(ws, {
            "A": 18,
            "B": 42,
            "C": 24,
            "D": 18,
            "E": 16,
            "F": 18,
            "G": 18,
            "H": 16,
            "I": 18,
            "J": 18,
            "K": 20,
            "L": 22,
            "M": 22,
            "N": 22,
            "O": 44,
        })
