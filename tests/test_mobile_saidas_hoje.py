"""Saídas de hoje para a lista da Devolução do app (/api/mobile/saidas/hoje, app 2.7.5).

Pedido do usuário em 01/12/2026: "quando dermos um comando de devolução de qualquer material, quero que apareça a
lista de todos os materiais que saíram no dia corrente; então eu escolho e dou a devolução". A rota devolve as
saídas de hoje (materiais e ferramentas), a mais recente primeiro, com quem retirou, o local e se ainda há o que
devolver. Quem tem "App só de retirada" devolve em nome próprio e vê só as saídas dele.
"""
from datetime import datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, Item, RetiradaFerramenta, Saida, Usuario
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

TOKENS = {"admin": "9001", "felipe": "8442390562553", "augusto": "6293486074212"}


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
    agora = datetime(2026, 12, 1, 15, 0)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: agora))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="saidas-hoje", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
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
            Usuario(matricula="1740", nome="LORRAN"),
            Item(codigo_item="PU40", descricao="PU40 BRANCO", unidade="Unidade", categoria="Material de Construção", setor="ALMOXARIFADO"),
            Item(codigo_item="PAPEL", descricao="PAPEL TOALHA INTERFOLHA", unidade="Unidade", categoria="Limpeza", setor="ALMOXARIFADO"),
            Item(codigo_item="TRENA", descricao="TRENA 5M", unidade="Unidade", categoria="Ferramentas", setor="ALMOXARIFADO"),
        ])
        db.session.add_all([
            Entrada(codigo_item="PU40", matricula="9001", quantidade=10, data_entrada=agora - timedelta(days=5)),
            Entrada(codigo_item="PAPEL", matricula="9001", quantidade=20, data_entrada=agora - timedelta(days=5)),
            Saida(codigo_item="PAPEL", matricula="1740", quantidade=3, data_saida=agora - timedelta(days=1), local_servico="ONTEM"),
            Saida(codigo_item="PU40", matricula="1740", quantidade=2, data_saida=agora.replace(hour=8, minute=5), local_servico="BLOCO 3 - 1003"),
            Saida(codigo_item="PAPEL", matricula="8442390562553", quantidade=5, data_saida=agora.replace(hour=9, minute=40), local_servico="PISCINA"),
            Saida(codigo_item="TRENA", matricula="1740", quantidade=1, data_saida=agora.replace(hour=10, minute=15), local_servico="BLOCO 8"),
            RetiradaFerramenta(codigo_item="TRENA", matricula="1740", quantidade=1, status="em_uso"),
        ])
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(TOKENS[token]) if token in TOKENS else None)
        yield app.test_client()
        db.session.remove()


def test_admin_sees_every_exit_of_today_newest_first(client):
    response = client.get("/api/mobile/saidas/hoje", headers=_auth("admin"))
    assert response.status_code == 200, response.get_json()
    linhas = response.get_json()["data"]
    assert [(l["codigo"], l["nome"], l["local"], l["hora"]) for l in linhas] == [
        ("TRENA", "LORRAN", "BLOCO 8", "10:15"),
        ("PAPEL", "FELIPE", "PISCINA", "09:40"),
        ("PU40", "LORRAN", "BLOCO 3 - 1003", "08:05"),
    ]  # a saída de ontem não entra
    trena, papel, pu40 = linhas
    assert trena["ferramenta"] is True and trena["pendente"] is True
    assert pu40["ferramenta"] is False and pu40["quantidade"] == 2.0 and pu40["quantidade_texto"]
    # App 2.8.2 (devolução de vários itens): quanto ainda falta devolver, para vir preenchido.
    assert trena["pendente_quantidade"] == 1.0
    assert pu40["pendente_quantidade"] == 2.0 and pu40["pendente"] is True


def test_app_so_retirada_sees_only_own_exits(client):
    response = client.get("/api/mobile/saidas/hoje", headers=_auth("felipe"))
    assert response.status_code == 200
    assert [(l["codigo"], l["matricula"]) for l in response.get_json()["data"]] == [("PAPEL", "8442390562553")]


def test_without_permission_to_return_is_refused(client):
    assert client.get("/api/mobile/saidas/hoje", headers=_auth("augusto")).status_code == 403


# ---------- Saídas de um colaborador em todos os dias (app 2.12.0, 23/12/2026) ----------
# "quando digitarmos o nome do colaborador vai aparecer a lista de todos os itens que ele retirou, de todos do dia e
# dos dias anteriores, com a opção de selecionar para entrar na lista de devolução, e assim dá uma devolução única".

def test_colaborador_mostra_hoje_e_os_dias_anteriores(client):
    response = client.get("/api/mobile/saidas/colaborador/1740", headers=_auth("admin"))
    assert response.status_code == 200, response.get_json()
    corpo = response.get_json()
    assert corpo["pessoa"] == {"matricula": "1740", "nome": "LORRAN"}
    assert corpo["mais"] is False and corpo["antes"] is None
    assert [(l["codigo"], l["data"], l["local"]) for l in corpo["data"]] == [
        ("TRENA", "2026-12-01", "BLOCO 8"),
        ("PU40", "2026-12-01", "BLOCO 3 - 1003"),
        ("PAPEL", "2026-11-30", "ONTEM"),
    ]
    papel = corpo["data"][2]
    assert papel["pendente"] is True and papel["pendente_saida"] == 3.0


def test_ferramenta_em_uso_fica_na_saida_mais_recente(client):
    # A TRENA também saiu ontem, mas só uma está em uso: a de hoje fica pendente e a de ontem já voltou.
    db.session.add(Saida(codigo_item="TRENA", matricula="1740", quantidade=1, data_saida=datetime(2026, 11, 30, 7, 0), local_servico="BLOCO 2"))
    db.session.commit()
    linhas = client.get("/api/mobile/saidas/colaborador/1740", headers=_auth("admin")).get_json()["data"]
    trenas = [(l["local"], l["pendente"]) for l in linhas if l["codigo"] == "TRENA"]
    assert trenas == [("BLOCO 8", True), ("BLOCO 2", False)]
    # Na lista de hoje continua igual (as mais recentes recebem primeiro).
    hoje = client.get("/api/mobile/saidas/hoje", headers=_auth("admin")).get_json()["data"]
    assert [l["pendente"] for l in hoje if l["codigo"] == "TRENA"] == [True]


def test_colaborador_vem_de_60_em_60(client):
    base = datetime(2026, 10, 1, 8, 0)
    db.session.add_all([
        Saida(codigo_item="PU40", matricula="1740", quantidade=1, data_saida=base + timedelta(hours=n), local_servico=f"L{n}")
        for n in range(65)
    ])
    db.session.commit()
    primeira = client.get("/api/mobile/saidas/colaborador/1740", headers=_auth("admin")).get_json()
    assert len(primeira["data"]) == 60 and primeira["mais"] is True and primeira["antes"] == primeira["data"][-1]["id"]
    segunda = client.get(f"/api/mobile/saidas/colaborador/1740?antes={primeira['antes']}", headers=_auth("admin")).get_json()
    assert len(segunda["data"]) == 68 - 60 and segunda["mais"] is False
    ids = [l["id"] for l in primeira["data"] + segunda["data"]]
    assert len(ids) == len(set(ids)) == 68  # 65 novas + as 3 do LORRAN, sem repetir


def test_colaborador_respeita_quem_pode_ver(client):
    assert client.get("/api/mobile/saidas/colaborador/1740", headers=_auth("felipe")).status_code == 403
    proprias = client.get("/api/mobile/saidas/colaborador/8442390562553", headers=_auth("felipe"))
    assert proprias.status_code == 200 and [l["codigo"] for l in proprias.get_json()["data"]] == ["PAPEL"]
    assert client.get("/api/mobile/saidas/colaborador/1740", headers=_auth("augusto")).status_code == 403
    assert client.get("/api/mobile/saidas/colaborador/0000", headers=_auth("admin")).status_code == 404
