"""Login web pelo QR com o app (01/12/2026, services/login_qr.py), como o Pipocas.

O Almoxarifado aceita QR ou matrícula e senha na rede e no endereço publicado. O acesso gerencial usa QR no publicado.
O QR vale 2 minutos e uma vez; o app lê, a pessoa toca no número da tela e o navegador que mostrou o QR entra.
"""
from datetime import datetime, timedelta

import jinja2
import pytest
from flask import Blueprint, Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db, login_manager
from galint_flask.models import QrLogin, Usuario
from galint_flask.services import login_qr
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile, auth

TOKENS = {"felipe": "8442390562553", "lorran": "1740"}


def _template_environment():
    app = Flask(__name__, template_folder="../galint_flask/templates")
    app.config.update(SECRET_KEY="login-template", SERVER_NAME="localhost")
    app.jinja_env.undefined = jinja2.ChainableUndefined
    for name in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[name] = lambda value, *args, **kwargs: str(value)
    for name in ("endpoint_exists", "build_sidebar_navigation", "system_image_path", "system_image_url", "csrf_token"):
        app.jinja_env.globals[name] = lambda *args, **kwargs: ""
    app.jinja_env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}"
    return app, []


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="login-qr", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    painel = Blueprint("dashboard", __name__)
    painel.add_url_rule("/", "index", lambda: "painel")
    app.register_blueprint(painel)
    app.register_blueprint(auth.blueprint)
    app.register_blueprint(api_mobile.blueprint)
    with app.app_context():
        db.init_app(app)
        login_manager.init_app(app)
        login_manager.user_loader(lambda matricula: db.session.get(Usuario, matricula))
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([Usuario(matricula="8442390562553", nome="FELIPE"), Usuario(matricula="1740", nome="LORRAN")])
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: db.session.get(Usuario, TOKENS[token]) if token in TOKENS else None)
        yield app
        db.session.remove()


def _app_celular(app, rota, quem, corpo):
    return app.test_client().post(f"/api/mobile/qr/{rota}", json=corpo, headers={"Authorization": f"Bearer {quem}"})


def test_browser_enters_after_the_app_reads_and_confirms(app):
    navegador = app.test_client()
    novo = navegador.post("/auth/qr/novo", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/130 Edg/130"})
    assert novo.status_code == 200
    dados = novo.get_json()
    assert dados["imagem"].startswith("data:image/png;base64,") and 10 <= dados["numero"] <= 99
    assert navegador.get("/auth/qr/estado").get_json()["status"] == "aguardando"
    registro = QrLogin.query.one()
    assert registro.navegador == "Edge no Windows"

    # O texto do QR só existe na imagem; aqui o app "aprova" direto no registro deste navegador.
    registro.status, registro.matricula, registro.approved_at = "aprovado", "8442390562553", TimeService.now_db()
    db.session.commit()
    estado = navegador.get("/auth/qr/estado").get_json()
    assert estado == {"status": "entrou", "destino": "/"}
    assert db.session.get(QrLogin, registro.id).status == "usado"
    assert navegador.get("/auth/qr/estado").get_json()["status"] == "novo"  # uma vez só


def test_full_flow_through_the_app_routes(app):
    registro, texto, _ = login_qr.novo_qr("Chrome no Windows", "10.0.0.5")
    lido = _app_celular(app, "ler", "felipe", {"qr": texto})
    assert lido.status_code == 200
    dados = lido.get_json()["data"]
    assert dados["computador"] == "Chrome no Windows" and registro.numero in dados["opcoes"] and len(set(dados["opcoes"])) == 3
    confirmado = _app_celular(app, "confirmar", "felipe", {"qr": texto, "numero": registro.numero})
    assert confirmado.status_code == 200, confirmado.get_json()
    assert db.session.get(QrLogin, registro.id).status == "aprovado"
    assert login_qr.entrar(db.session.get(QrLogin, registro.id)).matricula == "8442390562553"
    assert login_qr.entrar(db.session.get(QrLogin, registro.id)) is None


def test_wrong_number_cancels_and_other_phone_cannot_take_it(app):
    registro, texto, _ = login_qr.novo_qr("Chrome", "")
    assert _app_celular(app, "ler", "felipe", {"qr": texto}).status_code == 200
    assert _app_celular(app, "ler", "lorran", {"qr": texto}).status_code == 409
    assert _app_celular(app, "confirmar", "lorran", {"qr": texto, "numero": registro.numero}).status_code == 400
    errado = 10 if registro.numero != 10 else 11
    resposta = _app_celular(app, "confirmar", "felipe", {"qr": texto, "numero": errado})
    assert resposta.status_code == 403 and resposta.get_json()["codigo"] == "numero_errado"
    assert db.session.get(QrLogin, registro.id).status == "recusado"


def test_expired_qr_is_refused(app):
    registro, texto, _ = login_qr.novo_qr("Chrome", "")
    registro.expires_at = TimeService.now_db() - timedelta(seconds=1)
    db.session.commit()
    resposta = _app_celular(app, "ler", "felipe", {"qr": texto})
    assert resposta.status_code == 400 and resposta.get_json()["codigo"] == "qr_vencido"


def test_public_login_accepts_digitavel_credentials_but_keeps_management_qr_only(app, monkeypatch):
    app.config["GALINT_PUBLICO"] = True
    monkeypatch.setattr(
        auth,
        "authenticate",
        lambda matricula, senha: db.session.get(Usuario, matricula) if senha == "correta" else None,
    )
    client = app.test_client()

    resposta = client.post(
        "/auth/login",
        data={"matricula": "8442390562553", "senha": "correta", "modulo": "almoxarifado"},
    )
    assert resposta.status_code == 302 and resposta.headers["Location"].endswith("/")
    with client.session_transaction() as browser_session:
        assert browser_session["galint_user_id"] == "8442390562553"

    gestao = app.test_client().post(
        "/auth/login",
        data={"matricula": "8442390562553", "senha": "correta", "modulo": "gestao"},
    )
    assert gestao.status_code == 302 and "gestao=1" in gestao.headers["Location"]


def test_browser_name_is_readable():
    assert login_qr.navegador_legivel("Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit Chrome/130 Safari/537 Edg/130") == "Edge no Windows"
    assert login_qr.navegador_legivel("Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile Safari/537") == "Chrome no Android"


# ---------- A tela de login renderiza com o QR (lição de 30/11/2026: modelo quebrado derruba a página) ----------
@pytest.mark.parametrize("publico, gestao", [(False, False), (True, False), (False, True), (True, True)])
def test_login_page_renders_with_the_qr(publico, gestao):
    tela, chamados = _template_environment()
    tela.config["GALINT_PUBLICO"] = publico
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: True
    with tela.test_request_context("/auth/login" + ("?gestao=1" if gestao else "")):
        html = tela.jinja_env.get_template("auth/login.html").render()
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    # 03/12/2026: sem as frases; em cima "SOMENTE PARA APP GALINT" (link do APK), o número embaixo do QR.
    assert 'id="login-qr"' in html and "SOMENTE PARA <a class=\"login-qr-app\"" in html and "Entrar no computador" not in html
    qr = html.split('id="login-qr"')[1]
    assert qr.index("login-qr-topo") < qr.index("login-qr-caixa") < qr.index('class="login-qr-numero"')
    assert ('data-modulo="gestao"' in html) == gestao
    # 03/12/2026: menu circular (QR Code / Digitável) sempre à vista no canto onde era a engrenagem, que saiu.
    assert ('id="login-radial"' in html) == (not gestao)
    assert ('data-so-qr="0"' in html) == (not gestao)
    if not gestao:
        assert 'class="login-form"' in html  # matrícula e senha podem ser abertas pelo modo Digitável também na internet.
        assert 'class="login-management-entry"' not in html and "login-sob-menu" in html
        # O menu começa fechado: o ◆ é um botão que abre as fatias; nenhum modo é aplicado ao abrir a página.
        assert '<button type="button" class="login-radial-centro"' in html and "aplicar(lerModo())" not in html
    elif publico:
        assert 'class="management-login-form login-so-qr"' in html


def test_senha_guardada_so_entra_sozinha_com_o_digitavel_aberto():
    """09/12/2026, print do Upload NF: "está conectando direto sem digitar ... não deveria ser assim para os outros". O
    navegador preenche a matrícula e a senha guardadas no Digitável, mesmo escondido. No 1º clique (◆, Upload NF, NOME),
    a entrada automática conectava o usuário salvo."""
    tela, _ = _template_environment()
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: True
    with tela.test_request_context("/auth/login"):
        html = tela.jinja_env.get_template("auth/login.html").render()
    assert html.count("function scheduleAutoLogin()") == 1
    assert "return !shell.classList.contains('login-sob-menu') || shell.dataset.modo === 'digitavel';" in html
    agenda = html.split("function scheduleAutoLogin()")[1].split("function persistState()")[0]
    antes, depois = agenda.split("autoLoginTimer = window.setTimeout")
    assert "!digitavelNaTela()" in antes  # nem agenda com outra fatia (ou nenhuma) aberta
    assert "!digitavelNaTela()" in depois  # nem envia se trocou de fatia nos 0,9 s
    troca = html.split("window.addEventListener('galint:modo-login', function (evento) {")[1].split("});")[0]
    assert "window.clearTimeout(autoLoginTimer)" in troca and "scheduleAutoLogin()" in troca


def test_upload_nf_agradece_e_abre_o_painel_com_as_boas_vindas():
    """09/12/2026: "ao finalizar o último ele manda a mensagem de agradecimento e abre o dashboard, com um modal de tela
    de boas vindas". Antes abria Documentos Fiscais."""
    from pathlib import Path

    import galint_flask

    tela, _ = _template_environment()
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: True
    with tela.test_request_context("/auth/login"):
        html = tela.jinja_env.get_template("auth/login.html").render()
    assert 'data-painel="/dashboard.index"' in html
    envio = html.split("window.GalintNfUpload.enviar(campo.files, {")[1].split("\n        });")[0]
    assert "nome: sessao.nome" in envio
    assert "window.GalintNfUpload.guardarBoasVindas({ nome: sessao.nome, ate: sessao.ate, resumo });" in envio
    assert "window.location.href = caixa.dataset.painel || sessao.destino;" in envio
    assert "sessao.ate = Date.now() + 30 * 60 * 1000;" in html

    # O painel mostra a tela de boas-vindas só na visita do Upload NF (e o modelo continua compilando).
    painel = (Path(galint_flask.__file__).parent / "templates/dashboard/index.html").read_text(encoding="utf-8-sig")
    tela.jinja_env.parse(painel)
    scripts = painel.split("{% block scripts %}")[1]
    inicio = scripts.index("{% if visita_de_cortesia|default(false) %}")
    assert inicio < scripts.index("window.GalintNfUpload.boasVindas()") < scripts.index("{% endif %}", inicio)


def test_login_page_without_the_qr_route_keeps_the_html_balanced():
    """Modelo copiado antes de religar (o servidor ainda sem /auth/qr/novo): o QR some inteiro, sem </div> sobrando."""
    tela, chamados = _template_environment()
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: False
    for endereco in ("/auth/login", "/auth/login?gestao=1"):
        with tela.test_request_context(endereco):
            html = tela.jinja_env.get_template("auth/login.html").render()
        corpo = html.split("{% block content %}")[-1]
        assert 'id="login-qr"' not in html and "login-so-qr" not in html.split("</style>")[-1]
        assert corpo.count("<div") == corpo.count("</div>"), endereco
