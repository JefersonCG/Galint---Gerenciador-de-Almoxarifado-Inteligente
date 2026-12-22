"""Retirada assistida (22/12/2026, services/retirada_assistida.py e views/retirada_assistida.py).

Pedido do usuário: o que se digita na Retirada do app aparece ao vivo no site, com os valores. Decisões dele: só o app
começa ("retirada na web não vira assistida no apk"); o site pode mexer e registrar ("Sim, pelos dois"). Banco SQLite
em memória: nada aqui toca a produção.
"""
import re
from datetime import datetime, timedelta

import pytest
from flask import Blueprint, Flask
from flask_login import login_user
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db, login_manager
from galint_flask.models import Item, RetiradaAssistida, Saida, Usuario
from galint_flask.services import retirada_assistida as assistida
from galint_flask.views import retirada_assistida as rotas

EU = "1234567890123"
LINHA = {"id": "a1", "codigo": "ALG", "descricao": "ALGICIDA", "modo": "base", "quantidade": 2, "quantidade_base": 2}
GRUPO = {"id": "555::PISCINA", "matricula": "555", "nome": "MARCELO", "local": "PISCINA", "itens": [LINHA]}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="assistida", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(rotas.blueprint)
    entrada = Blueprint("auth", __name__)
    entrada.add_url_rule("/auth/login", "login_form", lambda: "entrar")
    app.register_blueprint(entrada)

    @app.post("/_entrar")
    def _entrar():
        login_user(db.session.get(Usuario, EU))
        return "ok"

    with app.app_context():
        db.init_app(app)
        login_manager.init_app(app)
        login_manager.user_loader(lambda matricula: db.session.get(Usuario, matricula))
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=EU, nome="JEFERSON", setor="ALMOXARIFADO", cargo="ADMINISTRADOR", senha_hash="x"),
            Usuario(matricula="555", nome="MARCELO", setor="TERCERIZADOS - NATURALLE", cargo="ZELADOR", senha_hash="x"),
            Item(codigo_item="ALG", descricao="ALGICIDA DE MANUTENÇÃO 1L", setor="PISCINA", categoria="Material Piscina",
                 unidade="Litro", preco_compra_unitario_base=29.0, foto_path="uploads/itens/alg.webp"),
            Item(codigo_item="MART", descricao="MARTELO", setor="FERRAMENTAS", categoria="Ferramentas", preco_compra_unitario_base=33.22),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def _estado(grupos=None, local="PISCINA", digitando=None):
    return {"tipo": "retirada", "grupos": [GRUPO] if grupos is None else grupos,
            "atual": {"retirante": {"matricula": "555", "nome": "MARCELO"}, "local": local}, "digitando": digitando}


def test_so_o_app_comeca_e_tela_vazia_nao_cria_nada(app):
    vazio = {"tipo": "retirada", "grupos": [], "atual": {"retirante": None, "local": ""}, "digitando": None}
    assert assistida.gravar(EU, origem="app", autor="app-1", estado=vazio) == {"versao": 0, "ativa": False}
    assert RetiradaAssistida.query.count() == 0
    with pytest.raises(assistida.Recusada) as recusa:
        assistida.gravar(EU, origem="site", autor="site-1", estado=_estado())
    assert recusa.value.status == 409
    dados = assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    assert dados["ativa"] and dados["versao"] == 1 and dados["estado"]["grupos"][0]["itens"][0]["codigo"] == "ALG"


def test_consulta_de_cada_segundo_so_diz_que_nao_mudou(app):
    assert assistida.ler(EU, 0) == {"versao": 0, "mudou": False}
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    assert assistida.ler(EU, 1) == {"versao": 1, "mudou": False}
    assert assistida.ler(EU, 0)["estado"]["atual"]["local"] == "PISCINA"


def test_site_mexe_sem_apagar_o_que_o_app_digita_e_versao_velha_e_recusada(app):
    digitando = {"codigo": "MART", "quantidade": 1, "tipo": "ferramenta"}
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado(digitando=digitando))
    mais = dict(GRUPO, itens=[dict(LINHA, quantidade=3, quantidade_base=3)])
    dados = assistida.gravar(EU, origem="site", autor="site-1", estado=_estado(grupos=[mais]), base=1)
    assert dados["versao"] == 2 and dados["origem"] == "site"
    assert dados["estado"]["digitando"] == digitando and dados["estado"]["grupos"][0]["itens"][0]["quantidade"] == 3
    with pytest.raises(assistida.Recusada) as recusa:
        assistida.gravar(EU, origem="app", autor="app-1", estado=_estado(), base=1)
    assert recusa.value.status == 409 and recusa.value.registro["versao"] == 2


def test_quem_registra_trava_o_outro_e_ao_terminar_a_assistida_acaba(app):
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    travada = assistida.travar(EU, origem="site", autor="site-1")
    assert travada["trava"] == "site"
    with pytest.raises(assistida.Recusada) as recusa:
        assistida.gravar(EU, origem="app", autor="app-1", estado=_estado(), base=travada["versao"])
    assert recusa.value.status == 423 and recusa.value.mensagem == "A SAÍDA ESTÁ SENDO REGISTRADA NO COMPUTADOR."
    with pytest.raises(assistida.Recusada):
        assistida.travar(EU, origem="app", autor="app-1")
    vazio = {"grupos": [], "atual": {"retirante": None, "local": ""}}
    fim = assistida.gravar(EU, origem="site", autor="site-1", estado=vazio, motivo="registrada")
    assert fim["ativa"] is False and fim["motivo"] == "registrada" and fim["trava"] is None
    assert assistida.ler(EU, 0)["motivo"] == "registrada"


def test_trava_vence_em_um_minuto_e_soltar_libera_na_hora(app, monkeypatch):
    agora = datetime(2026, 12, 22, 10, 0)
    monkeypatch.setattr(assistida, "_agora", lambda: agora)
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    assistida.travar(EU, origem="app", autor="app-1")
    with pytest.raises(assistida.Recusada):
        assistida.travar(EU, origem="site", autor="site-1")
    agora += timedelta(seconds=61)
    assert assistida.travar(EU, origem="site", autor="site-1")["trava"] == "site"
    assert assistida.soltar(EU, autor="site-1")["trava"] is None


def test_assistida_parada_ha_mais_de_24_horas_some(app, monkeypatch):
    agora = datetime(2026, 12, 22, 10, 0)
    monkeypatch.setattr(assistida, "_agora", lambda: agora)
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    agora += timedelta(hours=25)
    assert assistida.ler(EU)["ativa"] is False
    with pytest.raises(assistida.Recusada):
        assistida.gravar(EU, origem="site", autor="site-1", estado=_estado())


def test_site_recebe_foto_preco_ferramenta_pessoa_e_o_gasto_de_hoje_no_local(app):
    db.session.add(Saida(codigo_item="ALG", quantidade=4, local_servico="PISCINA", matricula="555", data_saida=datetime.now()))
    db.session.commit()
    digitando = {"codigo": "MART", "quantidade": 1, "tipo": "ferramenta"}
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado(digitando=digitando))
    cliente = app.test_client()
    assert cliente.get("/assistida/estado").status_code in (302, 401)  # sem login
    cliente.post("/_entrar")
    resposta = cliente.get("/assistida/estado?desde=0")
    dados = resposta.get_json()
    assert resposta.headers["Cache-Control"] == "no-store"
    assert dados["itens"]["ALG"] == {"descricao": "ALGICIDA DE MANUTENÇÃO 1L", "foto_url": "/static/uploads/itens/alg.webp",
                                     "preco": 29.0, "ferramenta": False}
    assert dados["itens"]["MART"]["ferramenta"] is True
    assert dados["pessoas"]["555"]["nome"] == "MARCELO" and dados["pessoas"]["555"]["setor"] == "TERCERIZADOS - NATURALLE"
    assert dados["hoje"] == {"PISCINA": 116.0}
    assert cliente.get("/assistida/estado?desde=1").get_json() == {"versao": 1, "mudou": False}


def test_rotas_do_site_gravam_travam_e_devolvem_a_recusa_com_o_estado(app):
    assistida.gravar(EU, origem="app", autor="app-1", estado=_estado())
    cliente = app.test_client()
    cliente.post("/_entrar")
    certo = cliente.post("/assistida/", json={"autor": "site-1", "base": 1, "estado": _estado()})
    assert certo.status_code == 200 and certo.get_json()["versao"] == 2
    velho = cliente.post("/assistida/", json={"autor": "site-1", "base": 1, "estado": _estado()})
    assert velho.status_code == 409 and velho.get_json()["registro"]["versao"] == 2
    assert cliente.post("/assistida/travar", json={"autor": "site-1"}).get_json()["trava"] == "site"
    assert cliente.post("/assistida/soltar", json={"autor": "site-1"}).get_json()["trava"] is None


@pytest.mark.parametrize("admin", [True, False])
def test_as_duas_bases_do_site_ligam_o_painel_e_so_o_administrador_registra(admin):
    """O painel abre em qualquer página: a base Mako (templates_mako/base.mako) e a Jinja (templates/base.html) trazem
    a configuração, o CSS e o JS. "REGISTRAR" no painel só para administrador (a saída múltipla exige administrador)."""
    import json
    from types import SimpleNamespace

    from test_nf_index_template_render import _ambiente
    from test_saida_mako_render import _render

    esperado = "podeRegistrar: true," if admin else "podeRegistrar: false,"
    mako = _render(admin)
    assert "window.galintAssistidaConfig" in mako and esperado in mako
    assert "estado: '/retirada_assistida.estado'," in mako
    # o url_for de faz de conta não leva o arquivo; a versão do ?v= muda a cada troca do script
    assert re.search(r'<script src="/static\?v=\d{8}\w*"></script>', mako)

    app, chamados = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda nome: True
    app.jinja_env.globals["url_for"] = lambda endpoint, **k: "/" + (k.get("filename") or endpoint)
    usuario = SimpleNamespace(is_authenticated=True, is_admin=admin, nome="TESTE", matricula="1", setor="", cargo="", username="t")
    with app.test_request_context("/"):
        jinja = app.jinja_env.from_string('{% extends "base.html" %}{% block content %}X{% endblock %}').render(
            current_user=usuario, tojson=json.dumps)
    assert "window.galintAssistidaConfig" in jinja and esperado in jinja
    assert "saidaMultipla: '/movements.registrar_saida_multipla'," in jinja
    assert "js/retirada-assistida.js" in jinja and "css/retirada-assistida.css" in jinja


def test_rotas_do_app_fazem_o_caminho_do_celular(app, monkeypatch):
    """O caminho da Retirada do app 2.11.5 (FilaSaidaScreen): grava com a versão em que mexeu, recebe o estado do site
    quando a versão ficou velha (409 com o registro), não dá saída com o computador registrando (423) e, depois de
    registrar, grava o que sobrou como "registrada" (o painel do site mostra "SAÍDA REGISTRADA NO APP")."""
    from galint_flask.views import api_mobile

    app.register_blueprint(api_mobile.blueprint)
    monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: db.session.get(Usuario, EU) if token == "app" else None)
    app_ = app.test_client()
    site = app.test_client()
    site.post("/_entrar")
    cabecalho = {"Authorization": "Bearer app"}

    assert app_.get("/api/mobile/assistida?desde=0", headers={}).status_code == 401
    assert app_.get("/api/mobile/assistida?desde=0", headers=cabecalho).get_json() == {"versao": 0, "mudou": False}
    um = app_.post("/api/mobile/assistida", json={"autor": "app-1", "base": 0, "estado": _estado()}, headers=cabecalho).get_json()
    assert um["versao"] == 1 and um["ativa"] and um["origem"] == "app"
    assert app_.get("/api/mobile/assistida?desde=1", headers=cabecalho).get_json() == {"versao": 1, "mudou": False}

    mais = dict(GRUPO, itens=[dict(LINHA, quantidade=5, quantidade_base=5)])
    assert site.post("/assistida/", json={"autor": "site-1", "base": 1, "estado": _estado(grupos=[mais])}).status_code == 200
    visto = app_.get("/api/mobile/assistida?desde=1", headers=cabecalho).get_json()
    assert visto["versao"] == 2 and visto["origem"] == "site" and visto["estado"]["grupos"][0]["itens"][0]["quantidade"] == 5

    velho = app_.post("/api/mobile/assistida", json={"autor": "app-1", "base": 1, "estado": _estado()}, headers=cabecalho)
    assert velho.status_code == 409 and velho.get_json()["registro"]["origem"] == "site"

    assert site.post("/assistida/travar", json={"autor": "site-1"}).get_json()["trava"] == "site"
    recusa = app_.post("/api/mobile/assistida/travar", json={"autor": "app-1"}, headers=cabecalho)
    assert recusa.status_code == 423 and recusa.get_json()["message"] == "A SAÍDA ESTÁ SENDO REGISTRADA NO COMPUTADOR."
    site.post("/assistida/soltar", json={"autor": "site-1"})

    travada = app_.post("/api/mobile/assistida/travar", json={"autor": "app-1"}, headers=cabecalho).get_json()
    assert travada["trava"] == "app" and travada["ativa"]
    vazio = {"tipo": "retirada", "grupos": [], "atual": {"retirante": None, "local": ""}, "digitando": None}
    fim = app_.post("/api/mobile/assistida", json={"autor": "app-1", "base": 0, "estado": vazio, "motivo": "registrada"},
                    headers=cabecalho).get_json()
    assert fim["ativa"] is False and fim["motivo"] == "registrada" and fim["origem"] == "app" and fim["trava"] is None
    assert site.get(f"/assistida/estado?desde={fim['versao'] - 1}").get_json()["motivo"] == "registrada"
