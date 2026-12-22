"""As telas de Registro de Saídas renderizam sem as frases explicativas (22/12/2026).

Pedido do usuário: "remove as verbosidades por favor!" (regra de 02/12/2026: verbosidade zero, dúvidas só no Sobre).
Saíram o subtítulo do cabeçalho, o quadro "Dica", a frase embaixo de cada aba e as frases da prévia ("Selecione ou
adicione..."). Ficam os avisos curtos de erro e de lista vazia. Renderiza sem banco, como a lição de 30/11/2026 manda
(erro de template derruba a página).
"""
import json
from types import SimpleNamespace

import pytest
from flask import Flask

from galint_flask.mako_renderer import _lookup
from test_nf_index_template_render import _ambiente
from test_saida_mako_render import _render, _render_saidas_hub

FRASES = (
    "Dica:", "operation-preview-note\">Selecione", "Selecione ou adicione", "Selecione um item para exibir",
    "saida-mode-description", "novo padrão visual dark", "novo container dark", "registre a devolução de uma só vez",
    "Materiais comuns e ferramentas disponíveis", "draft-autosave-status",
)


def _mako(caminho: str, **extra) -> str:
    app = Flask(__name__)
    app.config.update(SECRET_KEY="x", SERVER_NAME="localhost")
    usuario = SimpleNamespace(is_authenticated=True, is_admin=True, nome="TESTE", matricula="1", setor="", cargo="", username="t")
    contexto = dict(
        url_for=lambda endpoint, **k: "/" + endpoint,
        current_user=usuario,
        get_flashed_messages=lambda **k: [],
        request=SimpleNamespace(path="/", endpoint="x", args={}, url_rule=None, full_path="/"),
        system_name="GALINT",
        tojson=lambda valor: json.dumps(valor),
        endpoint_exists=lambda nome: True,
        build_sidebar_navigation=lambda: {"entries": [], "footer_user_label": "TESTE"},
        usuarios=[],
        itens=[],
        **extra,
    )
    with app.test_request_context("/"):
        return _lookup.get_template(caminho).render(**contexto)


def _entrada() -> str:
    app, chamados = _ambiente()
    usuario = SimpleNamespace(is_authenticated=True, is_admin=True, nome="TESTE", matricula="1", setor="", cargo="", username="t")
    with app.test_request_context("/"):
        html = app.jinja_env.get_template("movements/entrada.html").render(
            current_user=usuario, codigo_prefill="", usuarios=[], itens=[], tojson=json.dumps)
    assert chamados == [], sorted(set(chamados))
    return html


@pytest.mark.parametrize("tela", ["saida", "hub", "fracionada", "ferramentas", "devolucao"])
def test_telas_de_saida_renderizam_sem_frase_explicativa(tela):
    html = {
        "saida": lambda: _render(True),
        "hub": _render_saidas_hub,
        "fracionada": lambda: _mako("movements/saida_fracionada.mako", can_manage=True, operational_activity_options=[]),
        "ferramentas": lambda: _mako("ferramentas/retirar.mako"),
        "devolucao": _entrada,
    }[tela]()
    assert "</html>" in html.lower()
    sobrou = [frase for frase in FRASES if frase in html]
    assert sobrou == [], sobrou
