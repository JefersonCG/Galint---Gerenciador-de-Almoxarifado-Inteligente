"""Primeiro acesso de uma empresa nova (21/12/2026, services/primeiro_acesso.py).

Erro que originou: com o banco vazio (banco embarcado) ninguém entrava; o único caminho era a conta "Administrador"
(0000000000000) que o login recriava com uma senha fixa escrita no código. Agora:
- com a tabela de usuários vazia, a entrada leva ao primeiro acesso (empresa, CNPJ se quiser, administrador e senha);
- o primeiro acesso cria a empresa e o administrador e já entra; depois disso a tela some (404);
- nunca pelo endereço publicado na internet nem de fora da rede local;
- o login não recria mais o administrador padrão.
"""
import jinja2
import pytest
from flask import Blueprint, Flask, get_flashed_messages
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles
from werkzeug.security import check_password_hash

from galint_flask.extensions import db, login_manager
from galint_flask.models import EmpresaConfig, Usuario
from galint_flask.services.users import user_service
from galint_flask.views import auth

REDE = {"REMOTE_ADDR": "127.0.0.1"}
CERTO = {
    "empresa": "construtora  alfa",
    "cnpj": "11.222.333/0001-81",
    "nome": "maria da silva",
    "senha": "Segredo-2026",
    "confirmacao": "Segredo-2026",
}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="primeiro-acesso", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    painel = Blueprint("dashboard", __name__)
    painel.add_url_rule("/", "index", lambda: "painel")
    app.register_blueprint(painel)
    app.register_blueprint(auth.blueprint)
    telas = []
    monkeypatch.setattr(auth, "render_template", lambda nome, **ctx: telas.append((nome, ctx)) or nome)
    app.telas = telas
    with app.app_context():
        db.init_app(app)
        login_manager.init_app(app)
        login_manager.user_loader(lambda matricula: db.session.get(Usuario, matricula))
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


def test_banco_vazio_a_entrada_leva_ao_primeiro_acesso(app):
    cliente = app.test_client()
    entrada = cliente.get("/auth/login", environ_base=REDE)
    assert entrada.status_code == 302 and entrada.headers["Location"].endswith("/auth/primeiro-acesso")
    tela = cliente.get("/auth/primeiro-acesso", environ_base=REDE)
    assert tela.status_code == 200 and app.telas[-1][0] == "auth/primeiro_acesso.html"
    assert "no-store" in tela.headers["Cache-Control"]


def test_primeiro_acesso_cria_empresa_e_administrador_e_ja_entra(app):
    cliente = app.test_client()
    resposta = cliente.post("/auth/primeiro-acesso", data=CERTO, environ_base=REDE)
    assert resposta.status_code == 302 and resposta.headers["Location"].endswith("/")

    usuario = Usuario.query.one()
    assert usuario.nome == "MARIA DA SILVA" and usuario.is_admin == 1 and usuario.pode_ajustar_estoque == 1
    assert len(usuario.matricula) == 13 and usuario.matricula != "0000000000000"
    assert check_password_hash(usuario.senha_hash, CERTO["senha"])

    empresa = EmpresaConfig.query.one()
    assert empresa.nome_empresa == "CONSTRUTORA ALFA" and empresa.cnpj == "11.222.333/0001-81"
    assert empresa.setup_completo and not empresa.primeira_execucao

    with cliente.session_transaction() as sessao:
        assert sessao["_user_id"] == usuario.matricula and sessao["galint_is_admin"] is True
        assert ("success", f"SUA MATRÍCULA: {usuario.matricula}") in sessao["_flashes"]


def test_depois_do_primeiro_administrador_a_tela_some(app):
    app.test_client().post("/auth/primeiro-acesso", data=CERTO, environ_base=REDE)
    outro = app.test_client()
    assert outro.get("/auth/primeiro-acesso", environ_base=REDE).status_code == 404
    segundo = dict(CERTO, nome="INTRUSO")
    assert outro.post("/auth/primeiro-acesso", data=segundo, environ_base=REDE).status_code == 404
    assert Usuario.query.count() == 1
    entrada = outro.get("/auth/login", environ_base=REDE)
    assert entrada.status_code == 200 and app.telas[-1][0] == "auth/login.html"


def test_cadastro_excluido_tambem_encerra_o_primeiro_acesso(app):
    from galint_flask.utils.time_service import TimeService

    db.session.add(Usuario(matricula="1234567890128", nome="ANTIGO", excluido_em=TimeService.now_db()))
    db.session.commit()
    assert app.test_client().get("/auth/primeiro-acesso", environ_base=REDE).status_code == 404


@pytest.mark.parametrize(
    "publico, endereco",
    [(True, "127.0.0.1"), (False, "200.150.10.20"), (False, "")],
    ids=["endereco_publicado", "de_fora_da_rede", "sem_endereco"],
)
def test_nao_existe_pela_internet_nem_de_fora_da_rede(app, publico, endereco):
    app.config["GALINT_PUBLICO"] = publico
    cliente = app.test_client()
    assert cliente.get("/auth/primeiro-acesso", environ_base={"REMOTE_ADDR": endereco}).status_code == 404
    assert cliente.post("/auth/primeiro-acesso", data=CERTO, environ_base={"REMOTE_ADDR": endereco}).status_code == 404
    assert cliente.get("/auth/login", environ_base={"REMOTE_ADDR": endereco}).status_code == 200
    assert Usuario.query.count() == 0


@pytest.mark.parametrize(
    "troca, aviso",
    [
        ({"empresa": "   "}, "INFORME O NOME DA EMPRESA."),
        ({"cnpj": "12.345.678/0001-00"}, "CNPJ INVÁLIDO."),
        ({"nome": ""}, "INFORME O NOME DO ADMINISTRADOR."),
        ({"senha": "1234567", "confirmacao": "1234567"}, "A SENHA PRECISA DE 8 CARACTERES OU MAIS."),
        ({"confirmacao": "Outra-senha-1"}, "AS SENHAS NÃO CONFEREM."),
    ],
)
def test_dado_recusado_nao_cria_nada_e_guarda_o_que_foi_digitado(app, troca, aviso):
    resposta = app.test_client().post("/auth/primeiro-acesso", data=dict(CERTO, **troca), environ_base=REDE)
    assert resposta.status_code == 400
    nome, ctx = app.telas[-1]
    assert nome == "auth/primeiro_acesso.html" and ctx["erro"] == aviso
    assert ctx["dados"]["empresa"] == dict(CERTO, **troca)["empresa"] and "senha" not in ctx["dados"]
    assert Usuario.query.count() == 0


def test_cnpj_e_opcional(app):
    resposta = app.test_client().post("/auth/primeiro-acesso", data=dict(CERTO, cnpj=""), environ_base=REDE)
    assert resposta.status_code == 302 and EmpresaConfig.query.one().cnpj is None


def test_login_nao_recria_mais_o_administrador_padrao(app):
    resposta = app.test_client().post("/auth/login", data={"matricula": "0000000000000", "senha": "qualquer"}, environ_base=REDE)
    assert resposta.status_code == 302
    assert Usuario.query.count() == 0
    assert not hasattr(user_service, "ensure_default_admin")


def _tela_de_verdade():
    tela = Flask(__name__, template_folder="../galint_flask/templates")
    tela.config.update(SECRET_KEY="primeiro-acesso-tela", SERVER_NAME="localhost")
    tela.jinja_env.undefined = jinja2.ChainableUndefined
    for nome in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        tela.jinja_env.filters[nome] = lambda value, *args, **kwargs: str(value)
    for nome in ("build_sidebar_navigation", "system_image_path", "system_image_url", "csrf_token"):
        tela.jinja_env.globals[nome] = lambda *args, **kwargs: ""
    tela.jinja_env.globals["endpoint_exists"] = lambda nome: False
    tela.jinja_env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}"
    return tela


def test_tela_renderiza_compacta_em_maiusculas_e_sem_textos(app):
    import re

    tela = _tela_de_verdade()
    with tela.test_request_context("/auth/primeiro-acesso"):
        html = tela.jinja_env.get_template("auth/primeiro_acesso.html").render(
            dados={"empresa": "CONSTRUTORA ALFA"}, erro="CNPJ INVÁLIDO.", get_flashed_messages=get_flashed_messages
        )
    miolo = html.split('<main class="primeiro-acesso">')[1].split("</main>")[0]
    assert 'action="/auth.primeiro_acesso_submit"' in miolo and 'value="CONSTRUTORA ALFA"' in miolo
    assert re.findall(r'name="(\w+)"', miolo) == ["empresa", "cnpj", "nome", "senha", "confirmacao"]
    assert miolo.count('type="password"') == 2
    # Verbosidade zero: além do título, do aviso e do botão, nenhum texto (os campos se explicam pelo placeholder).
    texto = " ".join(re.sub(r"<[^>]+>", " ", miolo).split())
    assert texto == "PRIMEIRO ACESSO CNPJ INVÁLIDO. CRIAR E ENTRAR"
    assert texto == texto.upper()
