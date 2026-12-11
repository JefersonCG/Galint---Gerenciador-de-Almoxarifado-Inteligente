"""Baixa de várias ferramentas do card de Custódia Diária de uma vez (09/12/2026).

Pedido do usuário: "toda devolução feita pelo card de custódia diária, sai como saída em grupo para compartilhar pelo
whatsapp. no apk as notificações ficam separadas, se saíram juntas pelo card de custódia diária tem que virar uma imagem
única das devoluções". O endpoint /devolver_custodia_lote devolve tudo numa chamada e manda UMA notificação agrupada
(route_multiple_inventory_events), sem um aviso por item.
"""
from datetime import datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, Saida, Usuario
from galint_flask.services import notification_router
from galint_flask.services.tool_custody_service import ToolCustodyService
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

AUTH = {"Authorization": "Bearer token-ok"}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def ambiente(monkeypatch):
    agora = datetime(2026, 12, 9, 10, 0)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: agora))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="lote", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    avisos: list[dict] = []
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True),
            Usuario(matricula="100", nome="RAIMUNDO", setor="ELETRICISTA"),
            Usuario(matricula="200", nome="NILTON", setor="ZELADOR"),
            Item(codigo_item="F1", descricao="FURADEIRA", unidade="Unidade", categoria="Ferramentas", setor="ALMOX"),
            Item(codigo_item="F2", descricao="ESCADA", unidade="Unidade", categoria="Ferramentas", setor="ALMOX"),
        ])
        s1 = Saida(codigo_item="F1", matricula="100", quantidade=1, data_saida=agora - timedelta(days=2), tipo_custodia="temporaria")
        s2 = Saida(codigo_item="F2", matricula="200", quantidade=1, data_saida=agora - timedelta(days=1), tipo_custodia="temporaria")
        db.session.add_all([s1, s2])
        db.session.commit()
        app.saida_ids = (s1.id_saida, s2.id_saida)
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get("9001") if token == "token-ok" else None)
        # Captura o aviso no nível baixo do router: assim a lógica real de route_multiple_inventory_events roda (monta o
        # payload e a galeria) sem precisar de canal configurado.
        monkeypatch.setattr(
            notification_router.NotificationRouterService, "route_event",
            staticmethod(lambda *, event_name, telegram_callable, notify_payload: (
                avisos.append({"event_name": event_name, "payload": notify_payload}) or {"success": True, "channel": "teste"}
            )),
        )
        yield app, avisos
        db.session.remove()


def test_lote_devolve_tudo_e_manda_uma_notificacao_so(ambiente):
    app, avisos = ambiente
    s1, s2 = app.saida_ids
    resposta = app.test_client().post("/api/mobile/devolver_custodia_lote", headers=AUTH, json={"itens": [
        {"saida_id": s1, "codigo": "F1", "descricao": "FURADEIRA"},
        {"saida_id": s2, "codigo": "F2", "descricao": "ESCADA"},
    ]})
    assert resposta.status_code == 201, resposta.get_json()
    dados = resposta.get_json()
    assert dados["success"] and sum(1 for r in dados["resultados"] if r["success"]) == 2
    assert len(dados["event_ids"]) == 2
    # as duas ferramentas voltaram (um evento de devolução cada)
    assert InventarioEvento.query.filter_by(tipo="devolucao_ferramenta").count() == 2
    # UMA notificação, agrupada; nenhum aviso por item
    assert [a["event_name"] for a in avisos] == ["inventory_batch"]
    assert avisos[0]["payload"]["payload"]["kind"] == "inventory_batch"
    assert len(avisos[0]["payload"]["payload"]["eventIds"]) == 2


def test_um_item_so_cai_no_aviso_normal(ambiente):
    app, avisos = ambiente
    s1, _ = app.saida_ids
    resposta = app.test_client().post("/api/mobile/devolver_custodia_lote", headers=AUTH, json={"itens": [
        {"saida_id": s1, "codigo": "F1", "descricao": "FURADEIRA"},
    ]})
    assert resposta.status_code == 201, resposta.get_json()
    assert [a["event_name"] for a in avisos] == ["inventory_event"]  # um só: aviso normal


def test_register_return_sem_notificar_devolve_o_id_e_nao_avisa(ambiente):
    app, avisos = ambiente
    s1, _ = app.saida_ids
    event_id = ToolCustodyService.register_return(s1, "Devolução via mobile", notificar=False)
    assert isinstance(event_id, int)
    assert avisos == []  # notificar=False: nenhum aviso por item


def test_lote_sem_itens_e_sem_login(ambiente):
    app, _ = ambiente
    http = app.test_client()
    assert http.post("/api/mobile/devolver_custodia_lote", headers=AUTH, json={"itens": []}).status_code == 400
    assert http.post("/api/mobile/devolver_custodia_lote", json={"itens": []}).status_code == 401
