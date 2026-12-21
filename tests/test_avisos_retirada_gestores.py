"""Avisos de retirada e devolução também para os administradores (07/12/2026).

Erro que originou (06/12/2026): com o canal de mensagens antigo parado (0 de 6 cadastros ativos), o aviso de retirada ia só para quem
retirou. O administrador não recebia nada no 🔔 e não tinha o cartão para mandar ao WhatsApp.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, Saida, Usuario
from galint_flask.services.notification_router import NotificationRouterService


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        excluido = Usuario(matricula="1111111111111", nome="EX ADMIN", setor="ADM", is_admin=1)
        excluido.excluido_em = datetime(2026, 12, 1, 8, 0)
        db.session.add_all([
            Usuario(matricula="9840737226325", nome="JEFERSON DOS SANTOS", setor="ADM", is_admin=1),
            Usuario(matricula="8993280963450", nome="RONALDO", setor="ADM", is_admin=1),
            Usuario(matricula="8364585680302", nome="RAPHAEL", setor="SUPERVISAO", is_admin=1, app_so_retirada=1),
            Usuario(matricula="0000000000000", nome="Administrador", setor="ADM", is_admin=1),
            Usuario(matricula="8442390562553", nome="FELIPE", setor="ZELADORIA"),
            excluido,
            Item(codigo_item="M1", descricao="MASSA CORRIDA", setor="ALMOX", categoria="Material de Pintura", unidade="KG"),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_retirada_vai_para_quem_retirou_e_para_os_administradores(app):
    saida = Saida(codigo_item="M1", matricula="8442390562553", quantidade=1, data_saida=datetime(2026, 12, 7, 8, 0))
    db.session.add(saida)
    db.session.commit()

    assert NotificationRouterService._resolve_saida_recipients(saida) == [
        "8442390562553", "8993280963450", "9840737226325",
    ]


def test_devolucao_tambem_vai_para_os_administradores(app):
    evento = InventarioEvento(codigo_item="M1", matricula="8442390562553", tipo="devolucao_material", quantidade=1.0,
                              data_evento=datetime(2026, 12, 7, 9, 0))
    db.session.add(evento)
    db.session.commit()

    assert NotificationRouterService._resolve_inventory_recipients(evento) == [
        "8442390562553", "8993280963450", "9840737226325",
    ]


def test_supervisor_que_retira_recebe_o_proprio_aviso(app):
    saida = Saida(codigo_item="M1", matricula="8364585680302", quantidade=1, data_saida=datetime(2026, 12, 7, 8, 0))
    db.session.add(saida)
    db.session.commit()

    assert "8364585680302" in NotificationRouterService._resolve_saida_recipients(saida)
