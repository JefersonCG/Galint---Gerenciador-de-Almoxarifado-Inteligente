"""Destaques do Dashboard (01/12/2026): saídas de hoje (com ontem para comparar) e quem mais retira material no mês
(sem ferramentas, que têm custódia própria)."""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, Saida, Usuario
from galint_flask.services import dashboard_destaques


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


AGORA = datetime(2026, 12, 15, 14, 0)


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="destaques", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, SERVER_NAME="galint.test")
    monkeypatch.setattr(dashboard_destaques.ToolCustodyService, "get_employee_photo_path", classmethod(lambda cls, matricula: None))
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="1", nome="LORRAN SILVA"),
            Usuario(matricula="2", nome="ANA PAULA"),
            Usuario(matricula="3", nome="BRUNO"),
            Item(codigo_item="MASSA", descricao="MASSA", unidade="Unidade", categoria="Pintura", setor="ALMOXARIFADO"),
            Item(codigo_item="TRENA", descricao="TRENA", unidade="Unidade", categoria="Ferramentas", setor="ALMOXARIFADO"),
        ])
        hoje = AGORA.replace(hour=8)
        db.session.add_all([
            Saida(codigo_item="MASSA", matricula="1", quantidade=1, data_saida=hoje),
            Saida(codigo_item="MASSA", matricula="1", quantidade=1, data_saida=hoje.replace(hour=11, minute=30)),
            Saida(codigo_item="MASSA", matricula="2", quantidade=1, data_saida=hoje.replace(day=14)),        # ontem
            Saida(codigo_item="MASSA", matricula="2", quantidade=1, data_saida=hoje.replace(day=3)),
            Saida(codigo_item="MASSA", matricula="2", quantidade=1, data_saida=hoje.replace(day=2)),
            Saida(codigo_item="TRENA", matricula="3", quantidade=1, data_saida=hoje.replace(day=5)),         # ferramenta
            Saida(codigo_item="TRENA", matricula="3", quantidade=1, data_saida=hoje.replace(day=6)),
            Saida(codigo_item="TRENA", matricula="3", quantidade=1, data_saida=hoje.replace(day=7)),
            Saida(codigo_item="TRENA", matricula="3", quantidade=1, data_saida=hoje.replace(day=8)),
            Saida(codigo_item="MASSA", matricula="3", quantidade=1, data_saida=datetime(2026, 11, 30, 9, 0)),  # mês passado
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_saidas_de_hoje_e_ontem(app):
    resultado = dashboard_destaques.saidas_hoje(AGORA)
    assert resultado == {"total": 2, "colaboradores": 1, "itens": 1, "ultima": "11:30", "ontem": 1}


def test_ranking_do_mes_so_com_material(app):
    with app.test_request_context():
        ranking = dashboard_destaques.ranking_retiradas(agora=AGORA)
    # Bruno tem 4 retiradas no mês, mas são ferramentas; a de 30/11 é do mês passado.
    assert [(r["posicao"], r["nome"], r["retiradas"]) for r in ranking] == [(1, "ANA PAULA", 3), (2, "LORRAN SILVA", 2)]
    assert ranking[1]["iniciais"] == "LS" and ranking[0]["foto_url"] is None
