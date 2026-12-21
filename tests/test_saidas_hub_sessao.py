"""O quadro dos Lançamentos nunca mostra a tela de entrada dentro da página (16/12/2026).

Erro que originou: print do usuário ("olha isso!!! está errado") com a tela de Lançamentos e, no lugar do
formulário, um retângulo escuro com o ◆ do menu no canto — era a TELA DE ENTRADA desenhada DENTRO do quadro.
A aba estava aberta desde antes, a sessão terminou (2 horas sem interação) e o pedido do formulário voltou
para a entrada; a página de fora, já desenhada, continuava mostrando o usuário.

Agora o quadro reconhece a entrada: confere a sessão e, se ela terminou, leva a JANELA INTEIRA para a tela de
entrada, já com a volta para os Lançamentos. Se a sessão ainda vale, pede o formulário de novo uma vez (sem o
guardado do navegador) e, se repetir, fica o aviso no lugar da tela escura.

O JavaScript da página é executado de verdade no Node, com um DOM de mentira.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from test_saida_mako_render import _render_saidas_hub

ORIGEM = "https://galint-almoxarifado.com.br"
ENTRADA = "/auth.login_form"  # url_for de mentira do teste do hub


def _node() -> Path | None:
    return next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)


def _script_do_hub() -> str:
    html = _render_saidas_hub()
    for script in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S):
        if "saida-mode-track" in script:
            return script
    raise AssertionError("script do hub não encontrado na página")


_HARNESS = """
const registro = { replace: [], src: [], fetch: [] };
const respostaDaSessao = __RESPOSTA__;
const ORIGEM = "__ORIGEM__";
const ENTRADA = "__ENTRADA__";

function elemento(dados) {
  return {
    dataset: dados || {},
    style: { setProperty() {} },
    classList: {
      _c: new Set(),
      add(c) { this._c.add(c); },
      remove(c) { this._c.delete(c); },
      contains(c) { return this._c.has(c); },
      toggle(c, v) { if (v) { this._c.add(c); } else { this._c.delete(c); } }
    },
    hidden: false,
    tabIndex: 0,
    textContent: '',
    innerHTML: '',
    ouvintes: {},
    addEventListener(nome, fn) { (this.ouvintes[nome] = this.ouvintes[nome] || []).push(fn); },
    setAttribute() {},
    getAttribute() { return null; },
    focus() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 320 }; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    appendChild() {}
  };
}

function quadro(modo, src) {
  const el = elemento({ mode: modo, src: src });
  let valor = '';
  Object.defineProperty(el, 'src', {
    get() { return valor; },
    set(novo) { valor = novo; registro.src.push(novo); }
  });
  el.contentWindow = { location: { href: 'about:blank' } };
  el.contentDocument = null;
  return el;
}

const modos = ['materiais', 'ferramentas', 'fracionados', 'devolucoes'];
const botoes = modos.map((m) => elemento({ mode: m }));
const quadros = modos.map((m) => quadro(m, '/movimentos/' + m));
const track = elemento({});
track.querySelectorAll = () => botoes;
const painel = elemento({ entrada: ENTRADA, sessao: '/auth.session_activity' });
painel.querySelectorAll = () => quadros;
const carregando = elemento({});
const descricao = elemento({});

const porId = {
  'saida-mode-track': track,
  'saida-form-panel': painel,
  'saida-form-loading': carregando,
  'saida-mode-description': descricao
};

globalThis.document = {
  ouvintes: {},
  addEventListener(nome, fn) { (this.ouvintes[nome] = this.ouvintes[nome] || []).push(fn); },
  getElementById(id) { return porId[id] || null; },
  createElement() { return elemento({}); },
  querySelector() { return null; },
  head: elemento({}),
  body: elemento({}),
  documentElement: elemento({})
};

globalThis.window = {
  location: {
    origin: ORIGEM,
    href: ORIGEM + '/movimentos/registro-de-saidas',
    hash: '',
    replace(endereco) { registro.replace.push(endereco); }
  },
  addEventListener() {}
};
globalThis.window.top = globalThis.window;
globalThis.history = { replaceState() {} };
globalThis.fetch = function (endereco, opcoes) {
  registro.fetch.push({ endereco: endereco, metodo: (opcoes || {}).method, aceita: ((opcoes || {}).headers || {}).Accept });
  return Promise.resolve(respostaDaSessao);
};

// ----- script da página -----
__SCRIPT__
// ----- fim -----

(document.ouvintes['DOMContentLoaded'] || []).forEach((fn) => fn());

const ativo = quadros[0];
ativo.classList.add('is-ready');  // como se o formulário já tivesse aparecido antes
ativo.contentWindow.location.href = ORIGEM + ENTRADA + '?next=' + encodeURIComponent(ORIGEM + '/movimentos/saida/page');
(ativo.ouvintes['load'] || []).forEach((fn) => fn());

setTimeout(() => setTimeout(() => {
  console.log(JSON.stringify({
    registro: registro,
    mostrando: ativo.classList.contains('is-ready'),
    aviso: carregando.textContent,
    carregandoEscondido: carregando.hidden
  }));
}, 0), 0);
"""


def _rodar(tmp_path: Path, resposta: dict) -> dict:
    node = _node()
    if node is None:
        pytest.skip("Node não instalado")
    codigo = (
        _HARNESS.replace("__RESPOSTA__", json.dumps(resposta))
        .replace("__ORIGEM__", ORIGEM)
        .replace("__ENTRADA__", ENTRADA)
        .replace("__SCRIPT__", _script_do_hub())
    )
    arquivo = tmp_path / "hub.mjs"
    arquivo.write_text(codigo, encoding="utf-8")
    saida = subprocess.run([str(node), str(arquivo)], capture_output=True, text=True, encoding="utf-8")
    assert saida.returncode == 0, saida.stderr[:800]
    return json.loads(saida.stdout.strip().splitlines()[-1])


def test_sessao_terminada_leva_a_janela_inteira_para_a_entrada(tmp_path):
    """Sessão terminada: a tela de entrada não fica dentro do quadro; a janela inteira vai para ela e volta aqui."""
    resultado = _rodar(tmp_path, {"ok": False, "status": 401})

    assert len(resultado["registro"]["replace"]) == 1
    destino = resultado["registro"]["replace"][0]
    assert destino.startswith(ORIGEM + ENTRADA)
    assert "next=" + "https%3A%2F%2Fgalint-almoxarifado.com.br%2Fmovimentos%2Fregistro-de-saidas" in destino
    # O quadro com a tela de entrada some da tela em vez de aparecer como um retângulo escuro.
    assert resultado["mostrando"] is False
    # A sessão foi conferida por POST, esperando resposta em JSON (que não redireciona para a entrada).
    assert resultado["registro"]["fetch"] == [
        {"endereco": "/auth.session_activity", "metodo": "POST", "aceita": "application/json"}
    ]


def test_sessao_viva_pede_o_formulario_de_novo_sem_o_guardado(tmp_path):
    """Sessão viva e mesmo assim veio a entrada (resposta guardada no navegador): pede o formulário outra vez."""
    resultado = _rodar(tmp_path, {"ok": True, "status": 200})

    assert resultado["registro"]["replace"] == []  # ninguém é jogado para fora com a sessão valendo
    pedidos = resultado["registro"]["src"]
    assert len(pedidos) == 2 and pedidos[0] == "/movimentos/materiais"
    assert pedidos[1].startswith("/movimentos/materiais?_novo=")


def test_sem_resposta_do_galint_fica_o_aviso_em_vez_da_tela_escura(tmp_path):
    """Servidor fora do ar (503): a página não vai para a entrada nem mostra a tela escura — fica o aviso."""
    resultado = _rodar(tmp_path, {"ok": False, "status": 503})

    assert resultado["registro"]["replace"] == []
    assert resultado["registro"]["src"] == ["/movimentos/materiais"]  # sem nova tentativa
    assert resultado["aviso"].startswith("Não foi possível exibir este formulário")
    assert resultado["carregandoEscondido"] is False


def test_pagina_leva_os_enderecos_da_entrada_e_da_sessao():
    html = _render_saidas_hub()
    assert 'data-entrada="/auth.login_form"' in html and 'data-sessao="/auth.session_activity"' in html


def _app_da_entrada():
    from flask import Blueprint, Flask

    from galint_flask.views import auth as auth_views

    app = Flask(__name__)
    app.config.update(SECRET_KEY="entrada", TESTING=True)
    app.register_blueprint(auth_views.blueprint)

    painel = Blueprint("dashboard", __name__)  # só para os endereços existirem, sem subir o GALINT inteiro
    painel.add_url_rule("/painel", "index", lambda: "painel")
    # 17/12/2026: o destino precisa ser uma página que ABRE por GET (auth._abre_por_get), senão a entrada manda
    # para o painel. Erro que originou: o endereço do keepalive da sessão virava destino e dava HTTP 405.
    painel.add_url_rule("/movimentos/registro-de-saidas", "saidas", lambda: "saidas")
    painel.add_url_rule("/itens", "itens", lambda: "itens")
    app.register_blueprint(painel)
    return app, auth_views


@pytest.mark.parametrize(
    "pedido, esperado",
    [
        ("", "/painel"),                                                        # sem next: o painel de sempre
        ("/movimentos/registro-de-saidas", "/movimentos/registro-de-saidas"),   # volta para os Lançamentos
        ("http://localhost/movimentos/registro-de-saidas#materiais", "/movimentos/registro-de-saidas"),
        ("/itens?busca=CABO+2%2C5", "/itens?busca=CABO+2%2C5"),                 # com a busca que ela estava vendo
        ("https://site-de-fora.com/entrar", "/painel"),                         # endereço de fora não leva ninguém
        ("//site-de-fora.com/entrar", "/painel"),
        ("javascript:alert(1)", "/painel"),
        ("/auth/login", "/painel"),                                             # a própria entrada não é destino
    ],
)
def test_depois_de_entrar_a_pessoa_volta_para_onde_estava(pedido, esperado):
    """O GALINT já mandava o `next` ao pedir que alguém entrasse (extensions.py) e a entrada o ignorava."""
    app, auth_views = _app_da_entrada()
    with app.test_request_context("/auth/login", method="POST", data={"next": pedido}):
        assert auth_views._destino_depois_da_entrada("/painel") == esperado


def test_entrar_com_matricula_e_senha_volta_para_os_lancamentos(monkeypatch):
    """A entrada de verdade (POST /auth/login) usa o destino: antes todo mundo caía no painel."""
    from types import SimpleNamespace

    from galint_flask.services import login_tentativas

    app, auth_views = _app_da_entrada()
    usuario = SimpleNamespace(matricula="1", nome="JEFERSON DOS SANTOS", is_admin=0, cargo="", setor="")
    monkeypatch.setattr(auth_views, "authenticate", lambda matricula, senha: usuario)
    monkeypatch.setattr(login_tentativas, "minutos_de_bloqueio", lambda chave: 0)
    monkeypatch.setattr(login_tentativas, "conta_bloqueada_na_internet", lambda matricula: False)
    monkeypatch.setattr(login_tentativas, "registrar_sucesso", lambda chave: None)

    resposta = app.test_client().post(
        "/auth/login",
        data={"matricula": "1", "senha": "x", "next": "/movimentos/registro-de-saidas"},
    )

    assert resposta.status_code == 302
    assert resposta.headers["Location"].endswith("/movimentos/registro-de-saidas")


def test_formulario_da_entrada_manda_o_next():
    """O campo vai dentro do formulário de matrícula e senha, senão o `next` se perde no caminho."""
    from jinja2 import Environment

    fonte = Path("galint_flask/templates/auth/login.html").read_text(encoding="utf-8")
    Environment().parse(fonte)  # a tela de entrada continua válida (lição de 30/11/2026)

    inicio = fonte.index('<form method="post" class="login-form">')
    fim = fonte.index("</form>", inicio)
    campo = fonte.index('<input type="hidden" name="next"')
    assert inicio < campo < fim


def test_tela_de_entrada_nao_fica_guardada_no_navegador(monkeypatch):
    """A tela de entrada com no-store: guardada, ela reaparecia depois (foi assim que surgiu dentro do quadro) e o
    QR, que vale 2 minutos, voltaria vencido. App mínimo, sem create_app e sem banco."""
    from flask import Flask

    from galint_flask.views import auth as auth_views

    monkeypatch.setattr(auth_views.ConfigService, "get_empresa_config", staticmethod(lambda: None))
    monkeypatch.setattr(auth_views.ConfigService, "get_login_branding_config", staticmethod(lambda: None))
    monkeypatch.setattr(auth_views, "render_template", lambda *args, **kwargs: "<html>entrada</html>")
    # 21/12/2026: sem banco aqui; com usuários cadastrados a entrada não desvia para o primeiro acesso.
    monkeypatch.setattr(auth_views.primeiro_acesso, "liberado", lambda: False)

    app = Flask(__name__)
    app.config.update(SECRET_KEY="entrada", TESTING=True)
    app.register_blueprint(auth_views.blueprint)

    resposta = app.test_client().get("/auth/login")

    assert resposta.status_code == 200
    assert "no-store" in resposta.headers.get("Cache-Control", "")
