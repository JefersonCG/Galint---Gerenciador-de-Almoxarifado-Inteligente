"""A página de Documentos Fiscais (templates/nf/index.html) renderiza em todas as abas sem chamar nome inexistente.

Origem (27/11/2026, b247d8ea): o bloco de scripts passou a usar a macro `nf_tab_url`, que só existe dentro do bloco
`content`, e a página /nf/ caiu com "UndefinedError: 'nf_tab_url' is undefined" (HTTP 500 em produção, print do
usuário em 30/11/2026). Os testes de NF não renderizavam a página inteira. Aqui ela é renderizada sem banco, com
variáveis de faz de conta; qualquer nome de topo que não existe e é chamado (macro de outro bloco, função esquecida)
faz o teste falhar.
"""
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import jinja2
import pytest
from flask import Flask

TEMPLATES = Path(__file__).resolve().parents[1] / "galint_flask" / "templates"


def _ambiente():
    chamados: list[str] = []

    class Qualquer(jinja2.ChainableUndefined):
        def __call__(self, *args, **kwargs):
            if self._undefined_obj is jinja2.utils.missing and self._undefined_name:
                chamados.append(self._undefined_name)
            return self

        def __iter__(self):
            return iter(())

        def __len__(self):
            return 0

    app = Flask(__name__, template_folder=str(TEMPLATES))
    app.config.update(SECRET_KEY="x", SERVER_NAME="localhost")
    app.jinja_env.undefined = Qualquer
    for nome in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[nome] = lambda valor, *a, **k: str(valor)
    for nome in ("endpoint_exists", "build_sidebar_navigation", "system_image_path", "system_image_url", "csrf_token"):
        app.jinja_env.globals[nome] = lambda *a, **k: ""
    app.jinja_env.globals["url_for"] = lambda endpoint, **k: f"/{endpoint}"
    return app, chamados


@pytest.mark.parametrize("aba", ["registro", "processaveis", "erros", "historico"])
def test_nf_index_renders_without_calling_undefined_names(aba):
    app, chamados = _ambiente()
    periodo = SimpleNamespace(filters=SimpleNamespace(data_inicio=date(2026, 11, 1), data_fim=date(2026, 11, 30), fornecedor_id=None, tipo_documento="todos"))
    with app.test_request_context("/nf/"):
        html = app.jinja_env.get_template("nf/index.html").render(active_tab=aba, nota_busca="", period_dashboard=periodo)
    assert "nf-registration-form" in html or aba != "registro"
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
