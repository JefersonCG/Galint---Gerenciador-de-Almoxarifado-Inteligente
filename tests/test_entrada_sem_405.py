"""Entrar não pode jogar ninguém numa tela de erro.

17/12/2026, print do usuário: HTTP 405 "MethodNotAllowed — GET /auth/session-activity" ocupando a tela inteira.
O keepalive da sessão é um POST que só o script da página faz. Quando ele batia sem sessão valendo, o GALINT
respondia mandando entrar e guardava AQUELE endereço no `next`; depois que a pessoa entrava, o navegador tentava
ABRIR o endereço do keepalive por GET, e a rota só atende POST. Aqui ficam as três travas disso.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from flask import Blueprint, Flask, request

from galint_flask.utils.navegacao import pagina_de_origem
from galint_flask.views import auth as auth_views

PAGINA = "https://galint-almoxarifado.com.br/movimentos/registro-de-saidas"
ABA_DO_NAVEGADOR = {"Sec-Fetch-Dest": "document"}
FETCH_DA_PAGINA = {"Sec-Fetch-Dest": "empty"}


def _app() -> Flask:
    """O GALINT em miniatura: a entrada de verdade (que traz o POST /auth/session-activity) e duas páginas."""
    app = Flask(__name__)
    app.config.update(SECRET_KEY="entrada", TESTING=True)
    app.register_blueprint(auth_views.blueprint)

    painel = Blueprint("dashboard", __name__)
    painel.add_url_rule("/painel", "index", lambda: "painel")
    painel.add_url_rule("/itens", "itens", lambda: "itens")
    painel.add_url_rule("/movimentos/salvar", "salvar", lambda: "salvo", methods=["POST"])
    app.register_blueprint(painel)
    return app


# ---------------------------------------------------------------- o destino depois de entrar


@pytest.mark.parametrize(
    "pedido, esperado",
    [
        ("/auth/session-activity", "/painel"),   # o defeito do print: só atende POST, não é destino de ninguém
        ("/movimentos/salvar", "/painel"),       # qualquer rota de gravar tem o mesmo problema
        ("/pagina/que/nao/existe", "/painel"),   # atalho velho não vira tela de "não encontrado"
        ("/painel", "/painel"),                  # continua voltando para onde a pessoa estava
        ("/itens?busca=CABO+2%2C5", "/itens?busca=CABO+2%2C5"),  # com a busca que ela estava vendo
    ],
)
def test_destino_de_entrada_so_aceita_pagina_que_abre(pedido, esperado):
    app = _app()
    with app.test_request_context("/auth/login", method="POST", data={"next": pedido}):
        assert auth_views._destino_depois_da_entrada("/painel") == esperado


def test_entrar_vindo_do_keepalive_leva_ao_painel_e_nao_ao_405(monkeypatch):
    """Ponta a ponta: o caminho exato do print não termina mais em tela de erro."""
    from types import SimpleNamespace

    from galint_flask.services import login_tentativas

    app = _app()
    usuario = SimpleNamespace(matricula="1", nome="JEFERSON DOS SANTOS", is_admin=0, cargo="", setor="")
    monkeypatch.setattr(auth_views, "authenticate", lambda matricula, senha: usuario)
    monkeypatch.setattr(login_tentativas, "minutos_de_bloqueio", lambda chave: 0)
    monkeypatch.setattr(login_tentativas, "conta_bloqueada_na_internet", lambda matricula: False)
    monkeypatch.setattr(login_tentativas, "registrar_sucesso", lambda chave: None)

    cliente = app.test_client()
    resposta = cliente.post(
        "/auth/login", data={"matricula": "1", "senha": "x", "next": "/auth/session-activity"}
    )

    assert resposta.status_code == 302
    assert resposta.headers["Location"].endswith("/painel")
    assert "session-activity" not in resposta.headers["Location"]
    assert cliente.get(resposta.headers["Location"]).status_code == 200  # a página abre mesmo


def test_a_rota_do_keepalive_continua_sendo_so_de_post():
    """A trava existe porque a rota é POST: se um dia virar GET, este teste avisa que a trava mudou de sentido."""
    app = _app()
    regras = [r for r in app.url_map.iter_rules() if r.rule == "/auth/session-activity"]

    assert regras and "GET" not in regras[0].methods


# ---------------------------------------------------------------- de onde a pessoa veio


def test_fetch_manda_de_volta_para_a_pagina_e_nao_para_o_endereco_do_fetch():
    app = _app()
    with app.test_request_context(
        "/auth/session-activity", method="POST", headers={**FETCH_DA_PAGINA, "Referer": PAGINA}
    ):
        assert pagina_de_origem(request) == PAGINA


def test_fetch_sem_pagina_de_origem_nao_inventa_destino():
    app = _app()
    with app.test_request_context("/auth/session-activity", method="POST", headers=FETCH_DA_PAGINA):
        assert pagina_de_origem(request) == ""


def test_aba_do_navegador_volta_para_o_proprio_endereco():
    """Quem foi tirado de uma página pela sessão terminada volta para ela — o que já valia desde 16/12."""
    app = _app()
    with app.test_request_context("/itens?busca=CABO", headers=ABA_DO_NAVEGADOR):
        assert pagina_de_origem(request).endswith("/itens?busca=CABO")


def test_referer_de_fora_nao_passa_pela_entrada():
    """O Referer vem do navegador: quem decide se ele serve é a mesma trava do `next`."""
    app = _app()
    with app.test_request_context("/auth/login", method="POST", data={"next": "https://site-de-fora.com/x"}):
        assert auth_views._destino_depois_da_entrada("/painel") == "/painel"


# ---------------------------------------------------------------- o keepalive no navegador


def test_keepalive_pede_resposta_em_json():
    """Sem o Accept, o GALINT respondia ao POST do keepalive com a TELA DE ENTRADA, e o `next` saía errado."""
    script = Path("galint_flask/static/js/session-activity.js").read_text(encoding="utf-8")

    assert "'Accept': 'application/json'" in script
    assert "method: 'POST'" in script
