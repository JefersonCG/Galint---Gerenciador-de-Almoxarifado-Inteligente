"""GALINT pronto para a internet (01/12/2026), como o Pipocas: galint-almoxarifado.com.br pelo Cloudflare Tunnel.

- galint_flask/publico.py: só o domínio e o www, http → https para quem vem pela Cloudflare e o que só vale no computador
  bloqueado (webhook do Telegram, restaurar/converter banco, foto pela matrícula no login);
- services/login_tentativas.py: 5 senhas erradas bloqueiam pessoa e endereço por 15 minutos (IP real pelo
  CF-Connecting-IP no processo publicado), e as contas de teste/padrão não entram pela internet — a "Administrador"
  (0000000000000) é recriada pelo ensure_default_admin com a senha padrão do código, então apagá-la não resolveria;
- a página de erro 500 do processo publicado não mostra traceback.
"""
import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Usuario
from galint_flask.publico import GalintPublico
from galint_flask.views import api_mobile


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


# ---------- Filtro do processo publicado ----------
def _chamar(environ_extra):
    chamado = []

    def app(environ, start_response):
        chamado.append(environ["PATH_INFO"])
        start_response("200 OK", [])
        return [b"ok"]

    respostas = []
    environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/", "QUERY_STRING": "", "wsgi.url_scheme": "https", **environ_extra}
    corpo = b"".join(GalintPublico(app, "galint-almoxarifado.com.br")(environ, lambda status, cabecalhos: respostas.append((status, dict(cabecalhos)))))
    return respostas[0][0], respostas[0][1], corpo, chamado


@pytest.mark.parametrize("extra, status, local", [
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "PATH_INFO": "/movimentos/saida/page"}, "200 OK", None),
    ({"HTTP_HOST": "outro.com.br"}, "404 Not Found", None),
    ({"HTTP_HOST": "www.galint-almoxarifado.com.br", "PATH_INFO": "/auth/login", "QUERY_STRING": "x=1"}, "301 Moved Permanently", "https://galint-almoxarifado.com.br/auth/login?x=1"),
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "wsgi.url_scheme": "http", "HTTP_CF_CONNECTING_IP": "200.1.2.3", "PATH_INFO": "/auth/login"}, "301 Moved Permanently", "https://galint-almoxarifado.com.br/auth/login"),
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "PATH_INFO": "/telegram/webhook"}, "404 Not Found", None),
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "PATH_INFO": "/configuracoes/restaurar/iniciar"}, "404 Not Found", None),
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "PATH_INFO": "/configuracoes/conversionengine/implantar/1"}, "404 Not Found", None),
    ({"HTTP_HOST": "galint-almoxarifado.com.br", "PATH_INFO": "/auth/login-photo"}, "404 Not Found", None),
    ({"HTTP_HOST": "127.0.0.1:5010", "wsgi.url_scheme": "http", "PATH_INFO": "/api/mobile/health"}, "200 OK", None),
])
def test_published_process_filter(extra, status, local):
    obtido, cabecalhos, _, chamado = _chamar(extra)
    assert obtido == status
    if local:
        assert cabecalhos["Location"] == local
    assert bool(chamado) == (status == "200 OK")


# ---------- Login do app: tentativas e contas de teste ----------
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GALINT_IP_HEADER", "CF-Connecting-IP")
    app = Flask(__name__)
    app.config.update(SECRET_KEY="publicacao", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        for matricula, nome in (("8442390562553", "FELIPE"), ("0000000000000", "Administrador")):
            usuario = Usuario(matricula=matricula, nome=nome, is_admin=matricula.startswith("0"))
            usuario.set_password("senha-certa-1")
            db.session.add(usuario)
        db.session.commit()
        monkeypatch.setattr(api_mobile, "authenticate", lambda matricula, senha: None)
        yield app
        db.session.remove()


def _login(app, matricula, senha, ip="200.1.2.3"):
    return app.test_client().post("/api/mobile/login", json={"matricula": matricula, "senha": senha}, headers={"CF-Connecting-IP": ip})


def test_five_wrong_passwords_block_the_person_for_15_minutes(client):
    for _ in range(5):
        assert _login(client, "8442390562553", "errada").status_code == 401
    bloqueado = _login(client, "8442390562553", "senha-certa-1")
    assert bloqueado.status_code == 429 and "15 minutos" in bloqueado.get_json()["message"]
    # Outro endereço também não passa: a pessoa ficou bloqueada (não só o IP).
    assert _login(client, "8442390562553", "senha-certa-1", ip="177.9.9.9").status_code == 429


def test_right_password_clears_the_count(client):
    for _ in range(4):
        _login(client, "8442390562553", "errada")
    resposta = _login(client, "8442390562553", "senha-certa-1")
    assert resposta.status_code != 429 and resposta.status_code != 401


def test_default_admin_does_not_enter_over_the_internet(client):
    assert _login(client, "0000000000000", "senha-certa-1").status_code != 401  # rede local: entra
    client.config["GALINT_PUBLICO"] = True
    assert _login(client, "0000000000000", "senha-certa-1").status_code == 401  # endereço publicado: recusada


# ---------- Página de erro ----------
def test_error_page_hides_internal_details_only_on_the_published_process():
    from galint_flask import _build_error_context

    app = Flask(__name__)
    try:
        raise RuntimeError("senha do banco: X")
    except RuntimeError as erro:
        excecao = erro
    with app.test_request_context("/movimentos/saida/page"):
        local = _build_error_context(excecao, 500)
        assert local["show_traceback"] is True and "senha do banco" in local["error_message"]
        app.config["GALINT_PUBLICO"] = True
        publico = _build_error_context(excecao, 500)
        assert publico["show_traceback"] is False and publico["traceback_text"] == ""
        assert "senha do banco" not in publico["error_message"]


# ---------- Onde achar o GALINT (app 2.7.7: a porta mudou, o app se reencontra) ----------
def test_server_tells_the_app_where_it_is(monkeypatch):
    monkeypatch.setenv("GALINT_PUBLIC_URL", "https://galint-almoxarifado.com.br/")
    monkeypatch.setattr(api_mobile, "_ips_da_rede", lambda: ["10.0.0.245"])
    app = Flask(__name__)
    app.config.update(SECRET_KEY="servidor")
    app.register_blueprint(api_mobile.blueprint)
    direto = app.test_client().get("/api/mobile/servidor", base_url="http://10.0.0.245:5123").get_json()
    assert direto == {"success": True, "publico": "https://galint-almoxarifado.com.br", "rede": ["http://10.0.0.245:5123"]}
    app.config["GALINT_PUBLICO"] = True  # pelo publicado, a porta da rede vem do .env (padrão 5000)
    pelo_dominio = app.test_client().get("/api/mobile/servidor").get_json()
    assert pelo_dominio["rede"] == ["http://10.0.0.245:5000"]
