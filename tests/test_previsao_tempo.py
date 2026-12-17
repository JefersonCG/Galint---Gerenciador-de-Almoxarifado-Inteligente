"""Tempo da Zona Oeste no cartão do relógio (17/12/2026, pedido do usuário).

O print do painel mostrava o espaço entre o relógio e o calendário vazio, com o pedido escrito ali dentro:
previsão do tempo da região do almoxarifado — Rio de Janeiro, Zona Oeste: Recreio, Campo Grande, Barra da
Tijuca e as Vargens. São quatro lugares com tempo diferente no mesmo dia, por isso o cartão mostra os quatro.

O JavaScript do cartão é executado de verdade no Node, com um DOM de mentira.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from galint_flask.services import previsao_tempo


# Resposta de verdade do Open-Meteo em 17/12/2026, 08:45 (manhã de pancadas na Zona Oeste), encurtada.
RESPOSTA = [
    {
        "current": {"time": "2026-12-17T08:45", "temperature_2m": 23.6, "apparent_temperature": 27.3,
                    "is_day": 1, "weather_code": 80, "wind_speed_10m": 12.8, "relative_humidity_2m": 97},
        "daily": {"temperature_2m_max": [24.8], "temperature_2m_min": [22.4], "precipitation_probability_max": [100]},
    },
    {
        "current": {"time": "2026-12-17T08:45", "temperature_2m": 23.7, "apparent_temperature": 27.8,
                    "is_day": 1, "weather_code": 80, "wind_speed_10m": 9.8, "relative_humidity_2m": 96},
        "daily": {"temperature_2m_max": [24.8], "temperature_2m_min": [21.9], "precipitation_probability_max": [100]},
    },
    {
        "current": {"time": "2026-12-17T08:45", "temperature_2m": 23.8, "apparent_temperature": 28.3,
                    "is_day": 1, "weather_code": 55, "wind_speed_10m": 7.5, "relative_humidity_2m": 96},
        "daily": {"temperature_2m_max": [25.6], "temperature_2m_min": [22.1], "precipitation_probability_max": [100]},
    },
    {
        "current": {"time": "2026-12-17T08:45", "temperature_2m": 23.6, "apparent_temperature": 28.0,
                    "is_day": 1, "weather_code": 80, "wind_speed_10m": 9.2, "relative_humidity_2m": 99},
        "daily": {"temperature_2m_max": [24.6], "temperature_2m_min": [22.0], "precipitation_probability_max": [100]},
    },
]


@pytest.fixture(autouse=True)
def _sem_nada_guardado():
    previsao_tempo.esquecer()
    yield
    previsao_tempo.esquecer()


# ---------------------------------------------------------------- a região


def test_a_regiao_e_a_zona_oeste_do_rio():
    """A previsão é da região onde o almoxarifado trabalha, não de um "Rio de Janeiro" genérico."""
    nomes = [local.nome for local in previsao_tempo.LOCAIS]

    assert nomes == ["RECREIO", "BARRA DA TIJUCA", "CAMPO GRANDE", "VARGENS"]
    for local in previsao_tempo.LOCAIS:  # todas na Zona Oeste: nada de coordenada trocada de sinal ou de estado
        assert -23.1 < local.latitude < -22.8, local.nome
        assert -43.7 < local.longitude < -43.2, local.nome


def test_campo_grande_e_o_bairro_do_rio_e_nao_a_cidade_de_mato_grosso_do_sul():
    """Campo Grande (MS) fica a 900 km daqui: se a coordenada escorregar para lá, este teste acusa."""
    campo_grande = next(local for local in previsao_tempo.LOCAIS if local.nome == "CAMPO GRANDE")

    assert round(campo_grande.latitude, 1) == -22.9 and round(campo_grande.longitude, 1) == -43.6


# ---------------------------------------------------------------- a leitura


def test_montar_traz_os_quatro_bairros_com_o_que_o_cartao_mostra():
    dados = previsao_tempo.montar(RESPOSTA)

    assert [local["nome"] for local in dados["locais"]] == ["RECREIO", "BARRA DA TIJUCA", "CAMPO GRANDE", "VARGENS"]
    assert dados["hora"] == "08:45"
    assert dados["credito"] == "Open-Meteo"
    recreio = dados["locais"][0]
    assert recreio["temperatura"] == 24 and recreio["maxima"] == 25 and recreio["minima"] == 22
    assert recreio["chuva"] == 100 and recreio["vento"] == 13 and recreio["condicao"] == "PANCADAS"


def test_campo_grande_aparece_mais_quente_que_a_beira_do_mar():
    """O motivo de mostrar os quatro: no mesmo dia a máxima de Campo Grande é outra."""
    locais = {local["nome"]: local for local in previsao_tempo.montar(RESPOSTA)["locais"]}

    assert locais["CAMPO GRANDE"]["maxima"] > locais["RECREIO"]["maxima"]


def test_bairro_sem_leitura_fica_de_fora_em_vez_de_mostrar_tracinho():
    resposta = [RESPOSTA[0], {"current": {}, "daily": {}}, RESPOSTA[2], RESPOSTA[3]]

    nomes = [local["nome"] for local in previsao_tempo.montar(resposta)["locais"]]

    assert nomes == ["RECREIO", "CAMPO GRANDE", "VARGENS"]


def test_sem_nenhuma_leitura_nao_ha_o_que_mostrar():
    assert previsao_tempo.montar([{"current": {}, "daily": {}}]) == {}


@pytest.mark.parametrize(
    "codigo, de_dia, texto, icone",
    [
        (0, True, "CÉU LIMPO", "☀️"),
        (0, False, "CÉU LIMPO", "🌙"),      # de noite o mesmo código não é sol
        (80, True, "PANCADAS", "🌦️"),
        (95, True, "TEMPESTADE", "⛈️"),
        (None, True, "", "🌡️"),            # código estranho não inventa condição
        (7777, True, "", "🌡️"),
    ],
)
def test_o_codigo_do_tempo_vira_palavra_e_desenho(codigo, de_dia, texto, icone):
    assert previsao_tempo.descrever(codigo, de_dia=de_dia) == (texto, icone)


# ---------------------------------------------------------------- o serviço guardado


def test_o_servico_e_consultado_uma_vez_e_nao_a_cada_tela_aberta(monkeypatch):
    """O painel fica aberto o dia inteiro em várias telas: uma consulta por tela entupiria tudo."""
    consultas = []
    monkeypatch.setattr(previsao_tempo, "_consultar_open_meteo",
                        lambda: consultas.append(1) or previsao_tempo.montar(RESPOSTA))

    primeira = previsao_tempo.previsao()
    segunda = previsao_tempo.previsao()

    assert len(consultas) == 1 and primeira == segunda
    assert previsao_tempo.previsao(forcar=True) and len(consultas) == 2


def test_sem_internet_o_cartao_fica_vazio_em_vez_de_derrubar_o_painel(monkeypatch):
    def _cai():
        raise OSError("sem rede")

    monkeypatch.setattr(previsao_tempo, "_consultar_open_meteo", _cai)

    assert previsao_tempo.previsao() == {}


def test_servico_fora_do_ar_mantem_a_ultima_leitura(monkeypatch):
    """Tempo de vinte minutos atrás é melhor que um espaço vazio no painel."""
    monkeypatch.setattr(previsao_tempo, "_consultar_open_meteo", lambda: previsao_tempo.montar(RESPOSTA))
    previsao_tempo.previsao()

    def _cai():
        raise OSError("sem rede")

    monkeypatch.setattr(previsao_tempo, "_consultar_open_meteo", _cai)
    guardado = previsao_tempo.previsao(forcar=True)

    assert guardado["locais"][0]["nome"] == "RECREIO"


# ---------------------------------------------------------------- o cartão na tela


def _node() -> Path | None:
    return next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)


_HARNESS = """
const resposta = __RESPOSTA__;
const registro = { fetch: [] };

function elemento(nome) {
  return {
    tagName: nome, dataset: {}, type: '', className: '', hidden: true, textContent: '',
    filhos: [], atributos: {}, ouvintes: {},
    addEventListener(n, fn) { (this.ouvintes[n] = this.ouvintes[n] || []).push(fn); },
    setAttribute(n, v) { this.atributos[n] = v; },
    getAttribute(n) { return this.atributos[n]; },
    appendChild(f) { this.filhos.push(f); },
    querySelectorAll() { return this.filhos; },
    clicar() { (this.ouvintes['click'] || []).forEach((fn) => fn()); }
  };
}

const ids = ['dashboard-clima', 'clima-icone', 'clima-temp', 'clima-local', 'clima-condicao',
             'clima-maxima', 'clima-minima', 'clima-chuva', 'clima-vento', 'clima-locais'];
const porId = {};
ids.forEach((id) => { porId[id] = elemento('div'); });
porId['dashboard-clima'].dataset.endereco = '/clima';

globalThis.document = {
  getElementById(id) { return porId[id] || null; },
  createElement(nome) { return elemento(nome); },
  addEventListener() {}
};
globalThis.fetch = function (endereco, opcoes) {
  registro.fetch.push({ endereco: endereco, aceita: ((opcoes || {}).headers || {}).Accept });
  return Promise.resolve({ ok: true, json: () => Promise.resolve(resposta) });
};

// ----- script do cartão -----
__SCRIPT__
// ----- fim -----

function retrato() {
  return {
    escondido: porId['dashboard-clima'].hidden,
    temperatura: porId['clima-temp'].textContent,
    local: porId['clima-local'].textContent,
    condicao: porId['clima-condicao'].textContent,
    maxima: porId['clima-maxima'].textContent,
    minima: porId['clima-minima'].textContent,
    chuva: porId['clima-chuva'].textContent,
    vento: porId['clima-vento'].textContent,
    icone: porId['clima-icone'].textContent,
    bairros: porId['clima-locais'].filhos.map((b) => b.textContent),
    selecionado: porId['clima-locais'].filhos
        .filter((b) => b.getAttribute('aria-selected') === 'true').map((b) => b.dataset.nome),
    fetch: registro.fetch
  };
}

setTimeout(() => setTimeout(() => {
  const antes = retrato();
  const campoGrande = porId['clima-locais'].filhos.find((b) => b.dataset.nome === 'CAMPO GRANDE');
  if (campoGrande) campoGrande.clicar();
  console.log(JSON.stringify({ antes: antes, depoisDoClique: retrato() }));
  process.exit(0);
}, 0), 0);
"""


def _rodar(tmp_path: Path, resposta: dict) -> dict:
    node = _node()
    if node is None:
        pytest.skip("Node não instalado")
    script = Path("galint_flask/static/js/dashboard-clima.js").read_text(encoding="utf-8")
    codigo = _HARNESS.replace("__RESPOSTA__", json.dumps(resposta)).replace("__SCRIPT__", script)
    arquivo = tmp_path / "clima.mjs"
    arquivo.write_text(codigo, encoding="utf-8")
    saida = subprocess.run([str(node), str(arquivo)], capture_output=True, text=True, encoding="utf-8")
    assert saida.returncode == 0, saida.stderr[:800]
    return json.loads(saida.stdout.strip().splitlines()[-1])


def test_cartao_mostra_a_leitura_e_troca_de_bairro_ao_toque(tmp_path):
    resultado = _rodar(tmp_path, previsao_tempo.montar(RESPOSTA))
    antes = resultado["antes"]

    assert antes["escondido"] is False
    assert antes["temperatura"] == "24°" and antes["local"] == "RECREIO" and antes["condicao"] == "PANCADAS"
    assert antes["maxima"] == "25°" and antes["minima"] == "22°"
    assert antes["chuva"] == "100%" and antes["vento"] == "13 KM/H"
    assert antes["selecionado"] == ["RECREIO"]
    assert antes["bairros"] == ["🌦️ RECREIO 24°", "🌦️ BARRA DA TIJUCA 24°",
                                "🌧️ CAMPO GRANDE 24°", "🌦️ VARGENS 24°"]
    # Pedir resposta em dados, e não a tela de entrada (lição do HTTP 405 de hoje de manhã).
    assert antes["fetch"] == [{"endereco": "/clima", "aceita": "application/json"}]

    depois = resultado["depoisDoClique"]
    assert depois["local"] == "CAMPO GRANDE" and depois["selecionado"] == ["CAMPO GRANDE"]
    assert depois["condicao"] == "GAROA FORTE"


def test_sem_resposta_do_servico_o_cartao_continua_escondido(tmp_path):
    """Sem internet o painel fica exatamente como era — nada de aviso técnico na tela."""
    resultado = _rodar(tmp_path, {"locais": []})

    assert resultado["antes"]["escondido"] is True
    assert resultado["antes"]["bairros"] == []


# ---------------------------------------------------------------- a rota e a página


@pytest.fixture
def cliente(monkeypatch):
    from flask import Flask
    from sqlalchemy.dialects.postgresql import INET, JSONB
    from sqlalchemy.exc import CompileError
    from sqlalchemy.ext.compiler import compiles

    from galint_flask.extensions import db
    from galint_flask.views import dashboard

    compiles(JSONB, "sqlite")(lambda *a, **k: "JSON")
    compiles(INET, "sqlite")(lambda *a, **k: "TEXT")

    app = Flask(__name__)
    app.config.update(SECRET_KEY="clima", SQLALCHEMY_DATABASE_URI="sqlite://",
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, LOGIN_DISABLED=True)
    app.register_blueprint(dashboard.blueprint)
    monkeypatch.setattr(previsao_tempo, "_consultar_open_meteo", lambda: previsao_tempo.montar(RESPOSTA))
    with app.app_context():
        db.init_app(app)
        for tabela in db.metadata.sorted_tables:
            try:
                tabela.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app.test_client()
        db.session.remove()


def test_a_pagina_pergunta_o_tempo_e_recebe_os_bairros(cliente):
    resposta = cliente.get("/clima", headers={"Sec-Fetch-Dest": "empty", "Accept": "application/json"})

    assert resposta.status_code == 200 and resposta.is_json
    assert [local["nome"] for local in resposta.get_json()["locais"]][0] == "RECREIO"


def test_quem_abre_o_endereco_numa_aba_vai_para_o_painel(cliente):
    """A trava de 16/12 vale para esta rota nova também: rota de dados não é tela."""
    resposta = cliente.get("/clima", headers={"Sec-Fetch-Dest": "document", "Accept": "text/html"})

    assert resposta.status_code == 302
    assert "json" not in resposta.headers.get("Content-Type", "").lower()


def test_o_painel_desenha_o_cartao_sem_chamar_nome_inexistente():
    """Regra de 30/11/2026: renderizar a página antes de publicar (uma macro fora de lugar já derrubou /nf/)."""
    from test_nf_index_template_render import _ambiente

    app, chamados = _ambiente()
    with app.test_request_context("/"):
        html = app.jinja_env.get_template("dashboard/index.html").render(
            dashboard_month_theme={"abbr": "DEZ", "icon": "🎄", "note": "Natal", "color": "#16a34a"},
            destaques={}, shared_view=False,
        )

    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    assert 'id="dashboard-clima"' in html and 'id="clima-locais"' in html
    assert "Open-Meteo" in html  # o crédito que a licença dos dados pede


def test_a_pagina_carrega_o_script_do_cartao():
    """O `url_for` de faz de conta do render apaga o nome do arquivo, então aqui se olha o template e o static."""
    template = Path("galint_flask/templates/dashboard/index.html").read_text(encoding="utf-8")

    assert "js/dashboard-clima.js" in template
    assert Path("galint_flask/static/js/dashboard-clima.js").exists()
