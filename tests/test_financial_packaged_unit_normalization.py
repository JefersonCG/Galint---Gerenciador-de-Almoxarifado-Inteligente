from types import SimpleNamespace

import pytest

from galint_flask.models import Item
from galint_flask.services.finance_service import FinanceService, _resolve_financial_entry_metrics


@pytest.mark.parametrize(
    ("item", "quantity", "quantity_unit", "quantity_base", "unit_price", "unit_price_base", "price_unit", "price_factor", "total", "expected_quantity", "expected_price"),
    [
        (
            Item(codigo_item="HOSE", descricao="MANGUEIRA LED", setor="ALMOX", unidade="Metro",
                 tipo_embalagem_novo="rolo", unidades_por_embalagem=100),
            10, "unidade", 10, 929.90, 9.299, "rolo", 100, 9299.00, 1000, 9.299,
        ),
        (
            Item(codigo_item="TIE", descricao="ABRACADEIRA", setor="ALMOX", unidade="Unidade",
                 tipo_embalagem_novo="pacote", unidades_por_embalagem=100),
            3, "unidade", 3, 37.90, 0.379, "pacote", 100, 113.70, 300, 0.379,
        ),
        (
            Item(codigo_item="PAINT", descricao="TINTA PISO", setor="ALMOX", unidade="Litro",
                 tipo_embalagem_novo="lata", unidades_por_embalagem=18),
            2, "unidade", 2, 405, 22.5, "lata", 18, 810, 36, 22.5,
        ),
        (
            Item(codigo_item="BATTERY", descricao="PILHA AA", setor="ALMOX", unidade="Unidade",
                 tipo_embalagem_novo="caixa", unidades_por_embalagem=60),
            1, "unidade", 1, 49.50, 0.825, "caixa", 60, 49.50, 60, 0.825,
        ),
        (
            Item(codigo_item="CLEANER", descricao="LIMPADOR 120ML", setor="ALMOX", unidade="Litro",
                 tipo_embalagem_novo="lata", unidades_por_embalagem=0.12),
            6, "unidade", 6, 14.06, 117.16666667, "lata", 0.12, 84.36, 0.72, 117.16666667,
        ),
        (
            Item(codigo_item="SCREW", descricao="PARAFUSO DRYWALL", setor="ALMOX", unidade="Unidade",
                 tipo_embalagem_novo="caixa", unidades_por_embalagem=1000),
            2000, "unidade", 2000, 0.08, 0.08, "unidade", 1, 160, 2000, 0.08,
        ),
    ],
)
def test_financial_entry_metrics_use_documented_package_unit_without_reclassifying_pieces(
    item, quantity, quantity_unit, quantity_base, unit_price, unit_price_base,
    price_unit, price_factor, total, expected_quantity, expected_price,
):
    entry = SimpleNamespace(
        item=item,
        quantidade=quantity,
        unidade_quantidade=quantity_unit,
        quantidade_base=quantity_base,
        valor_unitario=unit_price,
        valor_unitario_base=unit_price_base,
        unidade_preco=price_unit,
        fator_preco_base=price_factor,
        valor_total=total,
    )

    metrics = _resolve_financial_entry_metrics(entry)

    assert metrics["quantity_base"] == pytest.approx(expected_quantity)
    assert metrics["unit_price_base"] == pytest.approx(expected_price)


def test_financial_entry_requires_total_to_match_packaged_quantity_before_autofix():
    item = Item(
        codigo_item="TIE",
        descricao="ABRACADEIRA",
        setor="ALMOX",
        unidade="Unidade",
        tipo_embalagem_novo="pacote",
        unidades_por_embalagem=100,
    )
    entry = SimpleNamespace(
        item=item,
        quantidade=3,
        unidade_quantidade="unidade",
        quantidade_base=3,
        valor_unitario=37.90,
        valor_unitario_base=0.379,
        unidade_preco="pacote",
        fator_preco_base=100,
        valor_total=3,
    )

    metrics = _resolve_financial_entry_metrics(entry)

    assert metrics["quantity_base"] == pytest.approx(3)


def test_hose_consumption_uses_cost_per_meter_not_cost_per_roll():
    item = Item(
        codigo_item="HOSE",
        descricao="MANGUEIRA LED",
        setor="ALMOX",
        unidade="Metro",
        tipo_embalagem_novo="rolo",
        unidades_por_embalagem=100,
    )
    entry = SimpleNamespace(
        item=item,
        quantidade=10,
        unidade_quantidade="unidade",
        quantidade_base=10,
        valor_unitario=929.90,
        valor_unitario_base=9.299,
        unidade_preco="rolo",
        fator_preco_base=100,
        valor_total=9299,
    )
    metrics = _resolve_financial_entry_metrics(entry)
    purchase_data = {
        "investido": 9299,
        "quantidade": metrics["quantity_base"],
        "avg_unit": 9299 / metrics["quantity_base"],
    }

    cost_per_meter = FinanceService._resolve_consumption_unit_price({}, purchase_data)

    assert cost_per_meter == pytest.approx(9.299)
    assert round(750 * cost_per_meter, 2) == 6974.25


def test_finance_section_edit_preserves_package_quantity_conversion(monkeypatch):
    from galint_flask.views import inventory as inventory_views

    item = Item(
        codigo_item="H2",
        descricao="MANGUEIRA LED",
        setor="ALMOX",
        unidade="Metro",
        tipo_embalagem_novo="rolo",
        unidades_por_embalagem=100,
        preco_compra_unitario=929.90,
        preco_compra_unidade_preco="rolo",
        preco_compra_fator_base=100,
        preco_compra_unitario_base=9.299,
    )
    entry = SimpleNamespace(
        codigo_item=item.codigo_item,
        categoria_nome="Material",
        quantidade=10,
        unidade_quantidade="unidade",
        quantidade_base=10,
        valor_unitario=929.90,
        valor_unitario_base=9.299,
        unidade_preco="rolo",
        fator_preco_base=100,
        valor_total=9299,
    )

    class _QueryField:
        def __eq__(self, _value):
            return self

        def desc(self):
            return self

    class _Query:
        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def first(self):
            return entry

    class _ItemQuery:
        @staticmethod
        def get(_codigo):
            return item

    class _Session:
        @staticmethod
        def add(_entry):
            return None

        @staticmethod
        def commit():
            return None

    class _ItemModel:
        query = _ItemQuery()

    class _LedgerModel:
        codigo_item = _QueryField()
        data_lancamento = _QueryField()
        id = _QueryField()
        query = _Query()

    monkeypatch.setattr(inventory_views, "Item", _ItemModel)
    monkeypatch.setattr(inventory_views, "FinanceLedgerEntry", _LedgerModel)
    monkeypatch.setattr(inventory_views, "db", SimpleNamespace(session=_Session()))
    monkeypatch.setattr(inventory_views.finance_service, "set_item_supplier_preference", lambda *args, **kwargs: None)

    inventory_views._sync_finance_section_snapshot(
        codigo=item.codigo_item,
        categoria="Material",
        preco_compra_unitario=929.90,
        usuario_id="admin",
        finance_payload={
            "supplier_id": None,
            "origem_valor": "compra_nf",
            "tipo_documento": "nf",
            "numero_documento": "4002",
            "chave_acesso": "",
            "data_emissao_documento": None,
            "data_recebimento_documento": None,
            "comprovacao_status": "comprovado",
            "observacao": "",
        },
    )

    assert entry.unidade_quantidade == "rolo"
    assert entry.quantidade_base == pytest.approx(1000)
    assert entry.valor_total == pytest.approx(9299)
