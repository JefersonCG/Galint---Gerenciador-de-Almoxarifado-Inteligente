"""Saída em embalagem lida como unidade base no saldo antigo (08/12/2026).

FITA ISOLANTE SCOTCH 20M: o app mostrava 31 rolos + 16 m e a fita estava zerada. O item lê o saldo antigo
(stock_balances.read_model_ready = False) e tem unidades configuradas (metro base, rolo de 20 m); a linha de `saidas`
guarda só o número digitado (1 rolo = "1"), e o saldo antigo tirava 1 metro por rolo, enquanto o motor tirava 20.

Aqui:
- a saída registrada agora (movimento marcado com a linha antiga) tira 20 m do saldo exibido, item a item e em lote;
- a saída antiga, sem a marca, continua como estava (o passado não muda);
- a retirada fracionada ("RETIRADA FRACIONADA: 2 M") vale o que a linha diz, mesmo se o motor recebeu rolo.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import (
    InventarioEvento,
    Item,
    ProductUnit,
    ProductUnitConversion,
    Saida,
    StockBalance,
    StockMovement,
    Usuario,
)

FITA = "7891040004416"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="fita", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add(Usuario(matricula="9001", nome="FABRICIO"))
        db.session.add(Item(codigo_item=FITA, descricao="FITA ISOLANTE SCOTCH 20M", unidade="Rolo", categoria="Material/Uso geral",
                            setor="ALMOXARIFADO", tipo_embalagem_novo="rolo", unidades_por_embalagem=20))
        db.session.add_all([
            ProductUnit(product_id=FITA, unit_code="metro", unit_label="Metro", dimension="length", is_base=True, active=True),
            ProductUnit(product_id=FITA, unit_code="rolo", unit_label="Rolo", dimension="length", is_base=False, active=True),
            ProductUnitConversion(product_id=FITA, from_unit="rolo", to_unit="metro", factor=20.0, active=True),
        ])
        # Contagem: 100 m. Saldo antigo (read_model_ready = False), como a fita em produção.
        db.session.add(InventarioEvento(codigo_item=FITA, matricula="9001", tipo="ajuste_admin_saldo", quantidade=100.0,
                                        descricao="Contagem", data_evento=datetime(2026, 11, 1, 8, 0)))
        db.session.add(StockBalance(product_id=FITA, quantity_base=100.0, read_model_ready=False))
        db.session.commit()
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_withdrawal", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event", staticmethod(lambda *a, **k: None))
        yield app
        db.session.remove()


def _saida(quantidade, quando, *, motor, observacao=None, marcada=True, unidade="rolo"):
    """Linha de `saidas` e o movimento do motor ligado a ela (como a saída múltipla grava)."""
    saida = Saida(codigo_item=FITA, matricula="9001", quantidade=quantidade, data_saida=quando, observacao=observacao)
    db.session.add(saida)
    db.session.flush()
    meta = {"source": "inventory_engine", "input_unit": unidade, "input_quantity": quantidade}
    if marcada:
        meta["linha_antiga"] = "saidas"
    db.session.add(StockMovement(product_id=FITA, movement_type="saida", quantity_base=-motor, unit_base="m",
                                 reference_type="movements_saida_multipla", reference_id=str(saida.id_saida),
                                 metadata_json=meta, created_at=quando))
    db.session.commit()
    return saida


def _saldo_exibido():
    from galint_flask.services.balance_provider import balance_provider

    item = db.session.get(Item, FITA)
    um = balance_provider.get_balance(FITA, item=item)
    lote = balance_provider.get_balances([FITA], items_by_id={FITA: item})[FITA]
    assert um.source == "legacy" and lote.source == "legacy"
    assert um.quantity_base == pytest.approx(lote.quantity_base)
    return um.quantity_base


def test_saida_de_rolo_marcada_tira_20_metros_do_saldo_antigo(app):
    with app.app_context():
        assert _saldo_exibido() == pytest.approx(100.0)
        _saida(1.0, datetime(2026, 12, 8, 9, 43), motor=20.0)
        assert _saldo_exibido() == pytest.approx(80.0)


def test_saida_antiga_sem_marca_continua_como_estava(app):
    """O passado não muda: a saída de 07/12 sem a marca segue tirando 1 (como em produção antes da correção)."""
    with app.app_context():
        _saida(1.0, datetime(2026, 12, 7, 9, 43), motor=20.0, marcada=False)
        assert _saldo_exibido() == pytest.approx(99.0)


def test_retirada_fracionada_vale_o_que_a_linha_diz(app):
    """App antigo (api_mobile_retirar, 26/11): "2 M" foi ao motor como 2 rolos (40 m); quem saiu foram 2 metros."""
    with app.app_context():
        _saida(2.0, datetime(2026, 12, 8, 10, 0), motor=40.0, observacao="RETIRADA FRACIONADA: 2 M")
        assert _saldo_exibido() == pytest.approx(98.0)


def test_saida_pelo_servico_marca_o_movimento_e_o_saldo_baixa_20(app):
    """Ponta a ponta: registrar_saida (1 rolo) grava a marca no movimento e o saldo exibido baixa 20 m."""
    from galint_flask.services.inventory import MovimentoPayload, inventory_service

    with app.app_context():
        saida_id = inventory_service.registrar_saida(
            MovimentoPayload(codigo=FITA, quantidade=1.0, matricula="9001", em_embalagens=True),
            skip_notification=True,
        )
        movimento = StockMovement.query.filter_by(product_id=FITA, movement_type="saida").one()
        assert movimento.reference_id == str(saida_id)
        assert movimento.metadata_json.get("linha_antiga") == "saidas"
        assert movimento.quantity_base == pytest.approx(-20.0)
        assert db.session.get(Saida, saida_id).quantidade == pytest.approx(1.0)  # a linha antiga segue com o digitado
        assert _saldo_exibido() == pytest.approx(80.0)
        item = db.session.get(Item, FITA)
        assert (item.estoque_embalagens, item.estoque_unidades_soltas) == (4.0, 0.0)  # 80 m = 4 rolos


def test_historico_mostra_unidade_e_ajuste(app):
    """Movimentações Recentes: "1 ROLO (20 M)" para o rolo, "2 M" para a fracionada e o ajuste com o "de/para"."""
    from galint_flask.services.historico_do_item import texto_da_quantidade
    from galint_flask.services.inventory import inventory_service

    assert texto_da_quantidade(1, "rolo", 20, "m") == "1 ROLO (20 M)"
    assert texto_da_quantidade(2, "rolo", 40, "m") == "2 ROLOS (40 M)"
    assert texto_da_quantidade(2.5, "m", 2.5, "m") == "2,5 M"
    with app.app_context():
        _saida(1.0, datetime(2026, 12, 7, 9, 43), motor=20.0)
        _saida(2.0, datetime(2026, 12, 8, 10, 0), motor=2.0, observacao="RETIRADA FRACIONADA: 2 M", unidade="m")
        db.session.add(InventarioEvento(codigo_item=FITA, matricula="0000000000000", tipo="ajuste_admin_saldo", quantidade=418.0,
                                        descricao="Ajuste administrativo de saldo [Correcao de divergencia]: exibido 237 -> 655",
                                        data_evento=datetime(2026, 8, 19, 11, 42)))
        db.session.commit()
        linhas = inventory_service.list_item_movements(FITA, limit=20)
        textos = [(r["tipo"], r.get("quantidade_texto"), r.get("detalhe"), r["responsavel"]) for r in linhas]
        assert ("Saída", "1 ROLO (20 M)", None, "FABRICIO") in textos
        assert ("Saída", "2 M", None, "FABRICIO") in textos
        assert ("Ajuste de saldo", "+418 M", "CORRECAO DE DIVERGENCIA: DE 237 PARA 655", "SISTEMA") in textos
