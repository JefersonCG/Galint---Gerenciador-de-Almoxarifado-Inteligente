"""Devolução de material acerta rolos e metros soltos do item (18/12/2026).

FIO FLEXSÍVEL 2.5MM BRANCO (rolo de 100 m): o RAIMUNDO retirou 60 m às 13:33 e devolveu os 60 m às 14:57. O razão foi a
160 m (o cartão da devolução mostrou "SALDO ATUAL: 160 METROS (1 ROLO + 60 METROS)"), mas às 15:58 o app ainda mostrava
"Saldo: 100 metros (1 rolo) | Total: 100m" e não deixava retirar os 60 m devolvidos. Num item com embalagem, o saldo que
vai para o app sai das colunas de rolos e soltos do cadastro (estoque_embalagens / estoque_unidades_soltas). A saída as
refaz pelo razão (finalize_ledger_mirror); a devolução de material não refazia, e elas ficavam com o valor de antes da
devolução até a próxima saída do item.

Aqui:
- a devolução pelo app (uma e várias de uma vez) e pelo serviço (site e Central de Kits) deixa 1 rolo + 60 m;
- o app recebe os 160 m na sincronização seguinte;
- a saída continua refazendo rolos e soltos (o caminho que já funcionava).
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, ProductUnit, ProductUnitConversion, StockBalance, StockMovement, Usuario
from galint_flask.services import notification_router
from galint_flask.services.inventory import inventory_service
from galint_flask.views import api_mobile

AUTH = {"Authorization": "Bearer token-ok"}
ADMIN = "9840737226325"
RAIMUNDO = "6772852951062"
FIO = "7898259251860"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="fio-branco", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False,
                      GALINT_DISABLE_BACKGROUND_SERVICES=True)
    app.register_blueprint(api_mobile.blueprint)
    monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(ADMIN) if token == "token-ok" else None)
    monkeypatch.setattr(api_mobile, "_mobile_user_block_info", lambda user: (False, None))
    monkeypatch.setattr(api_mobile, "_validate_mobile_session_token", lambda token, user: (True, None))
    avisos = []
    for nome in ("route_withdrawal", "route_multiple_withdrawal", "route_inventory_event", "route_multiple_inventory_events"):
        monkeypatch.setattr(notification_router.NotificationRouterService, nome,
                            staticmethod(lambda *a, _nome=nome, **k: avisos.append((_nome, a))))
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=ADMIN, nome="JEFERSON DOS SANTOS", is_admin=True),
            Usuario(matricula=RAIMUNDO, nome="RAIMUNDO", setor="OFICIAL DE ELÉTRICA"),
            # Como em produção: unidade Metro, rolo de 100 m, metro como base; 160 m = 1 rolo + 60 m.
            Item(codigo_item=FIO, descricao="FIO FLEXSÍVEL 2.5MM BRANCO", marca="COBRECON", unidade="Metro",
                 categoria="Material Elétrico", setor="ALMOXARIFADO", tipo_embalagem_novo="rolo", unidades_por_embalagem=100,
                 estoque_embalagens=1, estoque_unidades_soltas=60),
            ProductUnit(product_id=FIO, unit_code="metro", unit_label="Metro", dimension="unit", is_base=True, active=True),
            ProductUnit(product_id=FIO, unit_code="rolo", unit_label="Rolo", dimension="length", is_base=False, active=True),
            ProductUnitConversion(product_id=FIO, from_unit="rolo", to_unit="metro", factor=100.0, active=True),
            StockMovement(product_id=FIO, movement_type="entrada", quantity_base=160.0, unit_base="m", reference_type="entrada",
                          reference_id="1", metadata_json={"source": "teste"}, created_at=datetime(2026, 12, 18, 9, 0)),
            StockBalance(product_id=FIO, quantity_base=160.0, read_model_ready=True),
        ])
        db.session.commit()
        cliente = app.test_client()
        cliente.avisos = avisos
        yield cliente
        db.session.remove()


def _retira_60_metros(client):
    resposta = client.post("/api/mobile/retirar_multipla", headers=AUTH, json={
        "matricula_retirante": RAIMUNDO,
        "local_servico": "FERINHA",
        "itens": [{"codigo": FIO, "quantidade": 60, "unidade_saida": "m"}],
    })
    corpo = resposta.get_json()
    assert resposta.status_code in (200, 201), corpo
    assert all(linha.get("success") for linha in corpo.get("resultados") or [{}]), corpo


def _razao():
    db.session.expire_all()
    return float(db.session.get(StockBalance, FIO).quantity_base)


def _rolos_e_soltos():
    db.session.expire_all()
    item = db.session.get(Item, FIO)
    return float(item.estoque_embalagens), float(item.estoque_unidades_soltas)


def _mudancas(client, cursor=None):
    resposta = client.get("/api/mobile/estoque/mudancas", query_string={"cursor": cursor} if cursor else None, headers=AUTH)
    assert resposta.status_code == 200, resposta.get_json()
    return resposta.get_json()


def _fio_no_app(corpo):
    linhas = [linha for linha in corpo["items"] if linha.get("id") == FIO]
    assert len(linhas) == 1, corpo
    return linhas[0]


def test_saida_continua_refazendo_rolos_e_soltos(client):
    _retira_60_metros(client)
    assert _razao() == pytest.approx(100.0)
    assert _rolos_e_soltos() == (1.0, 0.0)


def test_devolucao_pelo_app_volta_a_1_rolo_e_60_metros_e_o_app_recebe_160(client):
    _retira_60_metros(client)
    cursor = _mudancas(client)["cursor"]

    resposta = client.post("/api/mobile/devolver_material", headers=AUTH,
                           json={"codigo": FIO, "quantidade": 60, "unidade": "metro", "matricula_devolvedor": RAIMUNDO})
    assert resposta.status_code == 201, resposta.get_json()

    assert _razao() == pytest.approx(160.0)
    assert _rolos_e_soltos() == (1.0, 60.0)
    corpo = _mudancas(client, cursor)
    assert corpo["full"] is False
    fio = _fio_no_app(corpo)
    assert fio["quantidade"] == pytest.approx(160.0)
    assert "160" in fio["saldo_display"]
    assert (float(fio["estoque_embalagens"]), float(fio["estoque_unidades_soltas"])) == (1.0, 60.0)


def test_devolucao_de_varios_materiais_pelo_app_tambem_acerta(client):
    """Várias de uma vez: o serviço grava sem commit e a rota confirma no fim."""
    _retira_60_metros(client)
    resposta = client.post("/api/mobile/devolver_multipla_materiais", headers=AUTH,
                           json={"matricula": RAIMUNDO, "itens": [{"codigo": FIO, "quantidade": 60}]})
    assert resposta.status_code == 201, resposta.get_json()
    assert _razao() == pytest.approx(160.0)
    assert _rolos_e_soltos() == (1.0, 60.0)
    # 21/12/2026: um aviso só no sino para a leva inteira (antes só ia pelo canal de mensagens antigo).
    devolucoes = [aviso for aviso in client.avisos if "inventory" in aviso[0]]
    assert len(devolucoes) == 1 and devolucoes[0][0] == "route_multiple_inventory_events"
    assert len(devolucoes[0][1][0]) == 1


@pytest.mark.parametrize("commit", [True, False])
def test_devolucao_pelo_servico_acerta_com_e_sem_commit(client, commit):
    """O site (Movimentações) chama com commit; a Central de Kits, sem commit e confirma depois."""
    _retira_60_metros(client)
    inventory_service.registrar_devolucao_material(codigo=FIO, quantidade=60, matricula=RAIMUNDO, from_unit="metro",
                                                   commit=commit)
    if not commit:
        db.session.commit()
    assert _razao() == pytest.approx(160.0)
    assert _rolos_e_soltos() == (1.0, 60.0)
    item = db.session.get(Item, FIO)
    assert item.get_saldo_fisico_total() == pytest.approx(160.0)
