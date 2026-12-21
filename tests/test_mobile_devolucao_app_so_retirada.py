"""Devolução pelo app para quem tem "App só de retirada" (30/11/2026).

Pedido do usuário: supervisores e zeladores usam o app só com Retirada, Devolução e "Será que temos!?". Erro que
originou: FELIPE (zelador, sem ser administrador) recebia "Acesso negado" ao devolver pelo app, porque
/devolver_material e /devolver exigiam administrador ou gerente. Agora a marca basta para devolver em nome próprio;
em nome de outra pessoa continua só administrador/gerente.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, InventarioEvento, Item, RetiradaFerramenta, Saida, Usuario
from galint_flask.views import api_mobile

TOKENS = {"felipe": "8442390562553", "augusto": "6293486074212"}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _auth(nome):
    return {"Authorization": f"Bearer {nome}"}


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="devolucao-app-so-retirada", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True),
            Usuario(matricula="8442390562553", nome="FELIPE", setor="ZELADOR", app_so_retirada=1),
            Usuario(matricula="6293486074212", nome="AUGUSTO CESAR", setor="ZELADOR"),
            Usuario(matricula="1740", nome="GLÁUCIA (SERVIÇOS GERAIS)"),
            Item(codigo_item="PAPEL", descricao="PAPEL TOALHA INTERFOLHA", unidade="Unidade", categoria="Limpeza", setor="ALMOXARIFADO"),
            Item(codigo_item="TRENA", descricao="TRENA 5M", unidade="Unidade", categoria="Ferramentas", setor="ALMOXARIFADO"),
        ])
        db.session.add(Entrada(codigo_item="PAPEL", matricula="9001", quantidade=20, data_entrada=datetime(2026, 11, 20, 8, 0)))
        db.session.add_all([
            Saida(codigo_item="PAPEL", matricula="8442390562553", quantidade=5, data_saida=datetime(2026, 11, 28, 9, 0)),
            Saida(codigo_item="PAPEL", matricula="6293486074212", quantidade=5, data_saida=datetime(2026, 11, 28, 9, 30)),
        ])
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(TOKENS[token]) if token in TOKENS else None)
        from galint_flask.services import notification_router

        avisos = []
        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event",
                            staticmethod(lambda event_id, *args, **kwargs: avisos.append(event_id)))
        cliente = app.test_client()
        cliente.avisos = avisos
        yield cliente
        db.session.remove()


def test_app_so_retirada_returns_material_in_own_name(client):
    response = client.post("/api/mobile/devolver_material", headers=_auth("felipe"),
                           json={"codigo": "PAPEL", "quantidade": 2, "matricula_devolvedor": "8442390562553"})
    assert response.status_code == 201, response.get_json()
    evento = InventarioEvento.query.filter_by(codigo_item="PAPEL", tipo="devolucao_material").one()
    assert (evento.matricula, evento.quantidade) == ("8442390562553", 2.0)


def test_without_the_mark_and_not_admin_is_still_refused(client):
    response = client.post("/api/mobile/devolver_material", headers=_auth("augusto"),
                           json={"codigo": "PAPEL", "quantidade": 1, "matricula_devolvedor": "6293486074212"})
    assert response.status_code == 403
    assert response.get_json()["message"] == "Acesso negado"
    ferramenta = client.post("/api/mobile/devolver", headers=_auth("augusto"), json={"codigo": "TRENA", "quantidade": 1})
    assert ferramenta.status_code == 403


def test_app_so_retirada_cannot_return_in_someone_elses_name(client):
    response = client.post("/api/mobile/devolver_material", headers=_auth("felipe"),
                           json={"codigo": "PAPEL", "quantidade": 1, "matricula_devolvedor": "1740"})
    assert response.status_code == 403
    assert InventarioEvento.query.filter_by(tipo="devolucao_material").count() == 0


def test_app_so_retirada_passes_the_permission_on_tool_return(client):
    # Sem custódia aberta a ferramenta não volta, mas a recusa já não é "Acesso negado".
    response = client.post("/api/mobile/devolver", headers=_auth("felipe"), json={"codigo": "TRENA", "quantidade": 1})
    assert response.status_code == 400
    assert "custódia diária em aberto" in response.get_json()["message"]


@pytest.mark.parametrize("endpoint", ["/api/mobile/devolver", "/api/mobile/devolver_material"])
def test_tool_return_by_a_different_employee_records_both_people(client, endpoint):
    titular = "6293486074212"
    db.session.add(RetiradaFerramenta(
        codigo_item="TRENA",
        matricula=titular,
        quantidade=1,
        status="em_uso",
    ))
    db.session.commit()

    response = client.post(
        endpoint,
        headers=_auth("felipe"),
        json={"codigo": "TRENA", "quantidade": 1, "matricula_devolvedor": "8442390562553"},
    )

    assert response.status_code == 201, response.get_json()
    db.session.remove()
    retirada = RetiradaFerramenta.query.filter_by(codigo_item="TRENA").one()
    evento = InventarioEvento.query.filter_by(codigo_item="TRENA", tipo="devolucao_ferramenta").one()
    assert retirada.status == "devolvida"
    assert retirada.matricula == titular
    assert "Retirado por: AUGUSTO CESAR" in retirada.observacao_devolucao
    assert "Devolvido por: FELIPE" in retirada.observacao_devolucao
    assert evento.matricula == "8442390562553"
    assert "Retirado por: AUGUSTO CESAR" in evento.descricao
    assert "Devolvido por: FELIPE" in evento.descricao
    assert "responsabilidade" in response.get_json()["data"]


def test_multiple_tool_return_also_allows_a_different_holder(client):
    titular = "6293486074212"
    db.session.add(RetiradaFerramenta(
        codigo_item="TRENA",
        matricula=titular,
        quantidade=1,
        status="em_uso",
    ))
    db.session.commit()

    response = client.post(
        "/api/mobile/devolver_multipla_ferramentas",
        headers=_auth("felipe"),
        json={
            "matricula": "8442390562553",
            "itens": [{"codigo": "TRENA", "quantidade": 1}],
        },
    )

    assert response.status_code == 201, response.get_json()
    db.session.remove()
    retirada = RetiradaFerramenta.query.filter_by(codigo_item="TRENA").one()
    evento = InventarioEvento.query.filter_by(codigo_item="TRENA", tipo="devolucao_ferramenta").one()
    assert retirada.status == "devolvida"
    assert retirada.matricula == titular
    assert "Retirado por: AUGUSTO CESAR" in retirada.observacao_devolucao
    assert "Devolvido por: FELIPE" in evento.descricao


def test_tool_return_closes_the_returners_own_withdrawal_first(client):
    """Duas trenas iguais na rua: quem devolve fecha a própria, não a mais antiga do colega (07/12/2026)."""
    from datetime import datetime

    for matricula, dia in (("6293486074212", 1), ("8442390562553", 7)):
        retirada = RetiradaFerramenta(codigo_item="TRENA", matricula=matricula, quantidade=1, status="em_uso")
        retirada.data_retirada = datetime(2026, 12, dia, 7, 0)
        db.session.add(retirada)
    db.session.commit()

    response = client.post(
        "/api/mobile/devolver",
        headers=_auth("felipe"),
        json={"codigo": "TRENA", "quantidade": 1, "matricula_devolvedor": "8442390562553"},
    )

    assert response.status_code == 201, response.get_json()
    db.session.remove()
    status = {r.matricula: r.status for r in RetiradaFerramenta.query.filter_by(codigo_item="TRENA").all()}
    assert status == {"6293486074212": "em_uso", "8442390562553": "devolvida"}
    # 21/12/2026: a devolução de ferramenta pelo app avisa no sino (antes só ia pelo canal de mensagens antigo).
    evento = InventarioEvento.query.filter_by(codigo_item="TRENA").one()
    assert client.avisos == [evento.id_evento]
