"""Rota de dados aberta na barra de endereços (16/12/2026).

Erro que originou: o usuário chegou a /api/custody/active pelo navegador e recebeu a custódia inteira em JSON cru
na tela — as 11 ferramentas em texto, sem página nenhuma. Rota de dados é para o script da página: quem chega
navegando tem de ir para a tela que mostra aquilo. O fetch da própria página e o app continuam recebendo JSON.
"""
import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.utils.navegacao import abriu_no_navegador
from galint_flask.views import dashboard, ferramentas, movements


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


# O que o Chrome manda ao abrir o endereço numa aba, e o que o script da página manda no fetch.
ABA_DO_NAVEGADOR = {
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
}
FETCH_DA_PAGINA = {
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Accept": "application/json",
}


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="navegacao",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        LOGIN_DISABLED=True,
    )
    app.register_blueprint(dashboard.blueprint)
    app.register_blueprint(ferramentas.blueprint)
    app.register_blueprint(movements.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def test_custodia_aberta_na_barra_de_enderecos_abre_a_aba_custodia_diaria(client):
    resposta = client.get("/api/custody/active", headers=ABA_DO_NAVEGADOR)

    assert resposta.status_code == 302
    assert "aba=custodia" in resposta.headers["Location"]
    assert "json" not in resposta.headers.get("Content-Type", "").lower()


def test_custodia_continua_devolvendo_json_para_o_feed_da_pagina(client):
    resposta = client.get("/api/custody/active", headers=FETCH_DA_PAGINA)

    assert resposta.status_code == 200
    assert resposta.is_json
    assert resposta.get_json() == {"items": [], "total": 0}


def test_cliente_que_aceita_qualquer_coisa_recebe_json(client):
    """App e scripts mandam Accept: */* e nenhum Sec-Fetch-Dest: não podem cair no desvio."""
    resposta = client.get("/api/custody/active", headers={"Accept": "*/*"})

    assert resposta.status_code == 200
    assert resposta.is_json


def test_navegador_antigo_sem_sec_fetch_tambem_sai_do_json(client):
    resposta = client.get("/api/custody/active", headers={"Accept": "text/html,application/xhtml+xml"})

    assert resposta.status_code == 302
    assert "aba=custodia" in resposta.headers["Location"]


def test_feed_de_saidas_aberto_na_barra_de_enderecos_volta_para_o_painel(client):
    resposta = client.get("/saidas-feed", headers=ABA_DO_NAVEGADOR)

    assert resposta.status_code == 302
    assert resposta.headers["Location"].endswith("/")


@pytest.mark.parametrize(
    "rota",
    [
        "/movimentos/painel-espelho/custody-active",
        "/movimentos/painel-espelho/insights",
        "/movimentos/painel-espelho/state",
    ],
)
def test_rotas_do_painel_espelho_abrem_a_tela_do_painel(client, rota):
    resposta = client.get(rota, headers=ABA_DO_NAVEGADOR)

    assert resposta.status_code == 302
    assert "/painel-espelho" in resposta.headers["Location"]
    assert "custody-active" not in resposta.headers["Location"]


def test_quem_nao_declara_nada_e_tratado_como_programa(app):
    with app.test_request_context("/api/custody/active", headers={}):
        from flask import request

        assert abriu_no_navegador(request) is False
