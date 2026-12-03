"""Morador, Mensageria e Administração em espera (01/12/2026, galint_flask/modulos_em_espera.py).

Pedido do usuário: "vai remover todos esses! O login será via QR Code; deixa Morador, Mensageria e Administração em
total standby no código" (o SGP vai pegar carona no mesmo domínio, fora do GALINT). As rotas respondem 404, os links
somem, o login não aceita esses módulos e a tela de login abre direto o painel de acesso, sem os botões de módulo.
"""
import pytest
from flask import Blueprint, Flask

from galint_flask import modulos_em_espera as espera


@pytest.mark.parametrize("endpoint, esperado", [
    ("condominium.admin_condominium_operations", True),
    ("condominium_portal.login", True),
    ("pages.administration_dashboard", True),
    ("pages.mensageria_maintenance", True),
    ("pages.config", False),
    ("inventory.index", False),
    (None, False),
])
def test_default_standby(monkeypatch, endpoint, esperado):
    monkeypatch.delenv("GALINT_MODULOS_ATIVOS", raising=False)
    assert espera.endpoint_em_espera(endpoint) is esperado


def test_env_turns_modules_back_on(monkeypatch):
    monkeypatch.setenv("GALINT_MODULOS_ATIVOS", "morador")
    assert not espera.endpoint_em_espera("condominium_portal.login")
    assert espera.endpoint_em_espera("condominium.admin_condominium_operations")  # a Mensageria e a Administração seguem
    monkeypatch.setenv("GALINT_MODULOS_ATIVOS", "mensageria")
    assert not espera.endpoint_em_espera("condominium.admin_condominium_operations")  # basta um dos dois
    assert espera.endpoint_em_espera("pages.administration_dashboard")


def test_routes_answer_404_and_links_disappear(monkeypatch):
    monkeypatch.delenv("GALINT_MODULOS_ATIVOS", raising=False)
    app = Flask(__name__)
    condominio = Blueprint("condominium", __name__)
    condominio.add_url_rule("/administracao/condominio", "admin_condominium_operations", lambda: "mensageria")
    estoque = Blueprint("inventory", __name__)
    estoque.add_url_rule("/estoque", "index", lambda: "estoque")
    app.register_blueprint(condominio)
    app.register_blueprint(estoque)
    espera.registrar(app)
    cliente = app.test_client()
    assert cliente.get("/administracao/condominio").status_code == 404
    assert cliente.get("/estoque").status_code == 200
    existe = app.jinja_env.globals["endpoint_exists"]
    assert existe("inventory.index") and not existe("condominium.admin_condominium_operations")


def test_login_module_in_standby_goes_to_the_stock(monkeypatch):
    from galint_flask.views.auth import _normalize_login_module

    monkeypatch.delenv("GALINT_MODULOS_ATIVOS", raising=False)
    assert _normalize_login_module("mensageria") == "almoxarifado"
    assert _normalize_login_module("Administração") == "almoxarifado"
    assert _normalize_login_module("gestao") == "gestao"


@pytest.mark.parametrize("qr_existe", [True, False])
def test_login_page_has_no_module_buttons_and_opens_the_panel(qr_existe):
    """Vale com o servidor antigo (sem a rota do QR, antes de religar) e com o novo."""
    from tests.test_nf_index_template_render import _ambiente

    tela, chamados = _ambiente()
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: qr_existe
    with tela.test_request_context("/auth/login?module=mensageria"):
        html = tela.jinja_env.get_template("auth/login.html").render()
    assert chamados == [], sorted(set(chamados))
    corpo = html.split("</style>")[-1]
    assert 'class="login-module-button' not in corpo and "condominium_portal" not in corpo
    # 03/12/2026: com o QR, o quadro fica embaixo do menu circular (login-sob-menu); sem a rota do QR, como era.
    classe = 'login-shell login-sob-menu' if qr_existe else 'login-shell'
    assert f'class="{classe}" id="login-shell"' in corpo and 'aria-hidden="false"' in corpo
    assert "revealLoginShell(initialModuleName || 'almoxarifado');" in corpo
    assert "const initialModuleName = 'almoxarifado';" in corpo  # ?module=mensageria não vale mais
    assert ('id="login-qr"' in corpo) == qr_existe
    assert "login-management-entry" in corpo  # a engrenagem de Configurações continua
