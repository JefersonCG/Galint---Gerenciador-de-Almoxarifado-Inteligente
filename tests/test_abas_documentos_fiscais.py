"""Projeção, Zerados e Pré-cadastrados viraram abas dos Documentos Fiscais (17/12/2026).

Pedido do usuário, com dois prints: o alto de "Itens cadastrados" (com os botões Projeção, Zerados e
Pré-cadastrados marcados) e a barra de abas dos Documentos Fiscais (Ler NF · Documentos Fiscais · Uploads NFs),
com setas apontando para o espaço vazio ao lado — "remova dos itens cadastrados os botões ... e os coloque em
documentos fiscais. se tornaram abas".

Zerados e Pré-cadastrados eram MODAIS dentro de templates/inventory/list.html (10 mil linhas). Viraram páginas
próprias, com o conteúdo, o estilo e o script em arquivos separados.
"""
from __future__ import annotations

import re
from pathlib import Path

import jinja2
import pytest
from flask import Flask

RAIZ = Path(__file__).resolve().parents[1]
TEMPLATES = RAIZ / "galint_flask" / "templates"
LISTA = TEMPLATES / "inventory" / "list.html"
ABAS = TEMPLATES / "nf" / "_abas.html"


class _Usuario:
    is_authenticated = True
    is_admin = True
    setor = "ALMOXARIFADO"
    cargo = "ADMINISTRADOR"


def _ambiente(usuario=None):
    """Como tests/test_nf_index_template_render.py, mas com os endpoints existindo — senão as abas somem."""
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
    app.config.update(SECRET_KEY="abas", SERVER_NAME="localhost")
    app.jinja_env.undefined = Qualquer
    for nome in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[nome] = lambda valor, *a, **k: str(valor)
    app.jinja_env.globals.update(
        endpoint_exists=lambda *a, **k: True,
        build_sidebar_navigation=lambda *a, **k: [],
        system_image_path=lambda *a, **k: "",
        system_image_url=lambda *a, **k: "",
        csrf_token=lambda *a, **k: "",
        nf_uploads_pendentes=lambda *a, **k: 0,
        gerenciador_uploads_disponivel=lambda *a, **k: False,
        url_for=lambda endpoint, **k: f"/{endpoint}",
        current_user=usuario if usuario is not None else _Usuario(),
    )
    return app, chamados


def _desenhar(template: str, usuario=None, **contexto) -> tuple[str, list[str]]:
    app, chamados = _ambiente(usuario)
    with app.test_request_context("/"):
        html = app.jinja_env.get_template(template).render(**contexto)
    return html, chamados


# ---------------------------------------------------------------- saíram dos Itens cadastrados


def test_os_tres_botoes_sairam_do_alto_dos_itens_cadastrados():
    html, chamados = _desenhar("inventory/list.html", can_manage=True, can_create=True, category_cards=[])
    barra = html[html.index('aria-label="Itens"'):]
    barra = barra[:barra.index("</nav>")]

    assert "Projeção" not in barra
    assert "Zerados" not in barra
    assert "Pré-cadastrados" not in barra
    assert "Categorias" in barra  # o que não foi pedido continua lá
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"


@pytest.mark.parametrize("marca", ["preRegisteredModal", "zeroItemsModal", "pre-registered-results", "zeroItemsList"])
def test_os_dois_modais_nao_moram_mais_na_pagina_de_itens(marca):
    """Eram ~1.200 linhas de HTML, CSS e JavaScript no meio do arquivo maior do sistema."""
    assert marca not in LISTA.read_text(encoding="utf-8")


def test_a_pagina_de_itens_continua_escondendo_os_zerados_da_busca():
    """A regra de 26/11/2026 fica: zerado não aparece na busca nem nas categorias, só no atalho."""
    texto = LISTA.read_text(encoding="utf-8")

    assert "const isZeroItem" in texto and "countZeroMatches" in texto


def test_o_atalho_zerados_da_busca_leva_para_a_aba_ja_filtrada():
    """Antes abria o modal com a busca; como o modal saiu, agora navega com ?busca=."""
    texto = LISTA.read_text(encoding="utf-8")

    assert "window.openZeroItemsModal" not in texto
    assert "ZERADOS_URL + '?busca=' + encodeURIComponent(query)" in texto


# ---------------------------------------------------------------- entraram nos Documentos Fiscais


@pytest.mark.parametrize("pagina", ["nf/index.html", "nf/zerados.html", "nf/pre_cadastrados.html"])
def test_a_barra_de_abas_mostra_as_tres_novas(pagina):
    from datetime import date
    from types import SimpleNamespace

    periodo = SimpleNamespace(filters=SimpleNamespace(
        data_inicio=date(2026, 12, 1), data_fim=date(2026, 12, 31), fornecedor_id=None, tipo_documento="todos"))
    html, chamados = _desenhar(pagina, operational_dashboard={"active_tab": "registro", "grouped": {}},
                               period_dashboard=periodo, nota_busca="")

    for aba in ("Ler NF", "Documentos Fiscais", "Uploads NFs", "Zerados", "Pré-cadastrados", "Projeção"):
        assert aba in html, f"{aba} não aparece em {pagina}"
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"


@pytest.mark.parametrize(
    "pagina, marca",
    [("nf/zerados.html", 'id="zeroItemsPage"'), ("nf/pre_cadastrados.html", 'id="pre-cadastrados"')],
)
def test_cada_aba_desenha_o_seu_quadro(pagina, marca):
    html, _ = _desenhar(pagina)

    assert marca in html
    assert "gf-tabs" in html  # a barra de abas vem junto, senão não há como voltar


@pytest.mark.parametrize(
    "pagina, script",
    [("nf/zerados.html", "js/itens-zerados.js"), ("nf/pre_cadastrados.html", "js/pre-cadastrados.js")],
)
def test_cada_aba_carrega_o_seu_script_e_ele_existe(pagina, script):
    """O `url_for` de faz de conta apaga o nome do arquivo: aqui se olha o template e o static."""
    texto = (TEMPLATES / pagina).read_text(encoding="utf-8")

    assert script in texto and "css/nf-itens.css" in texto
    assert (RAIZ / "galint_flask" / "static" / script).exists()


def test_a_aba_marcada_e_a_da_pagina_aberta():
    html, _ = _desenhar("nf/zerados.html")
    linha_ativa = next(l for l in html.splitlines() if 'class="active"' in l and "Zerados" in l)

    assert "nf.zerados" in linha_ativa


def test_a_projecao_ganhou_a_barra_das_abas():
    """Clicar em Projeção levava para uma página sem caminho de volta às notas."""
    texto = (TEMPLATES / "inventory" / "purchase_projection.html").read_text(encoding="utf-8")

    assert "nf_abas('projecao')" in texto


# ---------------------------------------------------------------- quem vê o quê


def test_quem_nao_e_admin_nem_supervisor_nao_ve_os_pre_cadastrados():
    """Mesma permissão da API que alimenta a página (administrador ou supervisor)."""
    class Zelador:
        is_authenticated = True
        is_admin = False
        setor = "MANUTENÇÃO"
        cargo = "ZELADOR"

    html, _ = _desenhar("nf/zerados.html", usuario=Zelador())

    assert "Pré-cadastrados" not in html
    assert "Zerados" in html  # esta continua para todo mundo


def test_supervisor_ve_os_pre_cadastrados():
    class Supervisor:
        is_authenticated = True
        is_admin = False
        setor = "SUPERVISOR DE MANUTENÇÃO"
        cargo = ""

    html, _ = _desenhar("nf/zerados.html", usuario=Supervisor())

    assert "Pré-cadastrados" in html


def test_a_visita_do_upload_nf_nao_ve_nenhuma_das_tres():
    """Visita de cortesia (09/12/2026) só envia NF e olha; não entra no estoque nem nas compras."""
    class Visita:
        is_authenticated = True
        is_admin = False
        setor = ""
        cargo = ""

    html, _ = _desenhar("nf/uploads.html", usuario=Visita(), visita_de_cortesia=True,
                        leituras=[], pode_conferir=False, pode_enviar=True)

    for aba in ("Zerados", "Pré-cadastrados", "Projeção"):
        assert aba not in html


# ---------------------------------------------------------------- o caminho de volta


def test_quem_termina_a_edicao_de_um_pre_cadastrado_volta_para_a_aba():
    """Antes voltava para os Itens cadastrados com open_pre_registered=1, que abria o modal."""
    texto = (RAIZ / "galint_flask" / "views" / "inventory.py").read_text(encoding="utf-8")

    assert "open_pre_registered" not in texto
    assert 'url_for("nf.pre_cadastrados", **redirect_kwargs)' in texto


def test_quem_lanca_uma_nf_com_itens_novos_cai_na_aba_do_documento():
    texto = (RAIZ / "galint_flask" / "views" / "nf_leitura.py").read_text(encoding="utf-8")

    assert "open_pre_registered" not in texto
    assert 'url_for("nf.pre_cadastrados", numero=launched["numero"])' in texto


# ---------------------------------------------------------------- o estilo que veio junto


# ---------------------------------------------------------------- o script roda de verdade

# Os dois scripts saíram de dentro de um bloco de 10 mil linhas, onde enxergavam funções da página de Itens.
# `node --check` só vê a sintaxe: o `normalize` da busca ficou para trás e a lista aparecia VAZIA, com os
# contadores certos no topo (achado ao olhar a página desenhada, 17/12/2026). Aqui o script roda num DOM de
# mentira, e qualquer nome que tenha ficado na outra página derruba o teste.

ZERADOS = {
    "success": True, "pode_corrigir": True, "pode_projetar": True,
    "zerados": [{"codigo": "FITA001", "descricao": "FITA ISOLANTE 19MM 20M", "categoria": "ELÉTRICA",
                 "saldo": 0, "saldo_display": "0", "foto_path": None, "na_projecao": False, "entradas": []}],
    "dobradas": [{"codigo": "LAMP220", "descricao": "LÂMPADA LED 9W", "categoria": "ILUMINAÇÃO", "saldo": -12,
                  "unidade": "UN", "dobro": {"saldo": -12, "saldo_corrigido": 18, "unidade": "UN", "saidas": []}}],
}
PRE_CADASTRADOS = {
    "success": True, "mode": "all", "found": True, "total_documents": 1, "total_items": 1,
    "documents": [{"numero_documento": "048259", "fornecedor_nome": "ELÉTRICA SANTA CRUZ", "tipo_documento_label": "NF",
                   "data_emissao": "2026-12-15", "data_recebimento": "2026-12-16", "items_count": 1,
                   "items": [{"codigo": "CABO25", "descricao": "CABO FLEXÍVEL 2,5MM", "categoria": "ELÉTRICA",
                              "marca": "SIL", "saldo_display": "0", "quantidade_documento_display": "100 M",
                              "valor_unitario": 4.39, "valor_total": 439.0, "edit_url": "/itens/CABO25/editar"}]}],
}

_HARNESS = """
const RESPOSTAS = __RESPOSTAS__;
const registro = { fetch: [] };

function elemento(nome, atributos) {
  const el = {
    tagName: nome, dataset: Object.assign({}, atributos), type: '', className: '', value: '',
    hidden: false, disabled: false, textContent: '', innerHTML: '', filhos: [], atributos: {}, ouvintes: {},
    classList: { _c: new Set(), add(c) { this._c.add(c); }, remove(c) { this._c.delete(c); },
                 contains(c) { return this._c.has(c); }, toggle(c, v) { if (v === false) { this._c.delete(c); } else if (v === true || !this._c.has(c)) { this._c.add(c); } else { this._c.delete(c); } } },
    addEventListener(n, fn) { (this.ouvintes[n] = this.ouvintes[n] || []).push(fn); },
    setAttribute(n, v) { this.atributos[n] = String(v); },
    getAttribute(n) { return this.atributos[n] ?? null; },
    appendChild(f) { this.filhos.push(f); return f; },
    querySelector() { return elemento('div', {}); },
    querySelectorAll(sel) { return (sel && sel.indexOf('[data-zero-opcao]') >= 0) ? opcoes : []; },
    closest() { return null; },
    focus() {},
    clicar() { (this.ouvintes.click || []).forEach((fn) => fn({ preventDefault() {}, stopPropagation() {}, target: this })); },
    digitar(texto) { this.value = texto; (this.ouvintes.input || []).forEach((fn) => fn({ target: this })); }
  };
  return el;
}

const opcoes = ['corrigir', 'contar', 'editar', 'zerados'].map((o) => elemento('button', { zeroOpcao: o }));
const porId = {};
__IDS__.forEach((id) => { porId[id] = elemento('div', {}); });
__DATASET__

globalThis.document = {
  getElementById(id) { return porId[id] || null; },
  createElement(nome) { return elemento(nome, {}); },
  querySelectorAll() { return []; },
  addEventListener() {}
};
globalThis.window = {
  location: { search: '', href: '' },
  addEventListener() {}
};
globalThis.fetch = function (endereco) {
  const chave = String(endereco).split('?')[0];
  registro.fetch.push(chave);
  return Promise.resolve({ ok: true, json: () => Promise.resolve(RESPOSTAS[chave] || { success: true, itens: [] }) });
};

// ----- script da aba -----
__SCRIPT__
// ----- fim -----

let extra = null;
setTimeout(() => setTimeout(() => {
  __ACOES__
  console.log(JSON.stringify({
    lista: porId['__LISTA__'].innerHTML,
    filhos: porId['__LISTA__'].filhos.length,
    fetch: registro.fetch,
    extra: extra
  }));
  process.exit(0);
}, 0), 0);
"""


def _rodar_script(tmp_path: Path, script: str, ids: list[str], lista: str, respostas: dict, dataset: str = "",
                  acoes: str = "") -> dict:
    import json
    import subprocess

    node = next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)
    if node is None:
        pytest.skip("Node não instalado")
    codigo = (
        _HARNESS.replace("__RESPOSTAS__", json.dumps(respostas, ensure_ascii=False))
        .replace("__IDS__", json.dumps(ids))
        .replace("__DATASET__", dataset)
        .replace("__ACOES__", acoes)
        .replace("__LISTA__", lista)
        .replace("__SCRIPT__", (RAIZ / "galint_flask" / "static" / "js" / script).read_text(encoding="utf-8"))
    )
    arquivo = tmp_path / "aba.mjs"
    arquivo.write_text(codigo, encoding="utf-8")
    saida = subprocess.run([str(node), str(arquivo)], capture_output=True, text=True, encoding="utf-8")
    assert saida.returncode == 0, saida.stderr[:900]
    return json.loads(saida.stdout.strip().splitlines()[-1])


def test_a_aba_zerados_desenha_a_lista_e_nao_so_os_contadores(tmp_path):
    resultado = _rodar_script(
        tmp_path, "itens-zerados.js",
        ["zeroItemsPage", "zeroItemsList", "zeroItemsStatus", "zeroItemsSearch", "zeroEmbFixAll", "zeroItemsBadge"],
        "zeroItemsList", {"/itens/api/zerados": ZERADOS},
        dataset="porId['zeroItemsPage'].dataset.editar = '/itens/__CODIGO__/editar';",
    )

    assert "/itens/api/zerados" in resultado["fetch"]
    assert "FITA ISOLANTE 19MM 20M" in resultado["lista"], "a lista saiu vazia"
    assert "LÂMPADA LED 9W" in resultado["lista"]
    assert "SAÍDA EM DOBRO" in resultado["lista"]


def test_a_aba_pre_cadastrados_desenha_os_documentos(tmp_path):
    resultado = _rodar_script(
        tmp_path, "pre-cadastrados.js",
        ["pre-cadastrados", "pre-registered-nf-number", "pre-registered-search-btn", "pre-registered-status",
         "pre-registered-results", "pre-registered-doc-summary", "pre-registered-finish-btn",
         "pre-registered-save-direct-btn", "pre-registered-count"],
        "pre-registered-results", {"/itens/api/pre-cadastrados": PRE_CADASTRADOS},
        dataset="porId['pre-cadastrados'].dataset.api = '/itens/api/pre-cadastrados';",
    )

    assert "/itens/api/pre-cadastrados" in resultado["fetch"]
    assert resultado["filhos"] == 1, "o documento não foi desenhado"


def test_o_estilo_do_modal_escuro_nao_vazou_para_os_modais_do_site():
    """As regras eram `.pre-registered-modal .modal-content`; sem o prefixo valeriam para TODOS os modais."""
    css = (RAIZ / "galint_flask" / "static" / "css" / "nf-itens.css").read_text(encoding="utf-8")
    seletores = re.findall(r"^([^@/\s][^{]*)\{", css, re.M)

    assert seletores, "o arquivo de estilo está vazio"
    for seletor in seletores:
        assert "pre-registered" in seletor or "zeroItemsPage" in seletor, f"seletor solto: {seletor.strip()}"


# ---------------------------------------------------------------- o clique nas opções precisa responder

# 17/12/2026, print do usuário com setas para os quatro botões do topo: "ao clicar nada ocorrer!". A busca
# estava com "ÔNIBUS" — palavra que não é item nenhum do sistema (conferido no banco: zero itens). A lista
# ficava vazia com um "NENHUM ITEM." mudo, e os cliques nas opções não mudavam nada visível.

_IDS_ZERADOS = ["zeroItemsPage", "zeroItemsList", "zeroItemsStatus", "zeroItemsSearch", "zeroEmbFixAll", "zeroItemsBadge"]
_DATASET_ZERADOS = "porId['zeroItemsPage'].dataset.editar = '/itens/__CODIGO__/editar';"


def test_busca_sem_resultado_diz_o_motivo_e_oferece_limpar(tmp_path):
    resultado = _rodar_script(
        tmp_path, "itens-zerados.js", _IDS_ZERADOS, "zeroItemsList",
        {"/itens/api/zerados": ZERADOS}, dataset=_DATASET_ZERADOS,
        acoes="""
        porId['zeroItemsSearch'].digitar('ÔNIBUS');
        extra = { vazio: porId['zeroItemsList'].innerHTML, status: porId['zeroItemsStatus'].textContent };
        """,
    )

    assert "ÔNIBUS" in resultado["extra"]["vazio"], "o aviso não diz o que foi procurado"
    assert "LIMPAR BUSCA" in resultado["extra"]["vazio"]
    assert resultado["extra"]["status"] == "0 DE 2", "a linha de cima precisa dizer quantos itens estão na tela"


def test_limpar_busca_traz_a_lista_de_volta(tmp_path):
    resultado = _rodar_script(
        tmp_path, "itens-zerados.js", _IDS_ZERADOS, "zeroItemsList",
        {"/itens/api/zerados": ZERADOS}, dataset=_DATASET_ZERADOS,
        acoes="""
        porId['zeroItemsSearch'].digitar('ÔNIBUS');
        const alvo = { dataset: { zeroLimpar: '' }, closest(sel) { return sel === '[data-zero-limpar]' ? alvo : null; } };
        (porId['zeroItemsList'].ouvintes.click || []).forEach((fn) => fn({ target: alvo }));
        extra = { valor: porId['zeroItemsSearch'].value, lista: porId['zeroItemsList'].innerHTML };
        """,
    )

    assert resultado["extra"]["valor"] == ""
    assert "FITA ISOLANTE 19MM 20M" in resultado["extra"]["lista"]


def test_cada_clique_nas_opcoes_muda_a_lista(tmp_path):
    resultado = _rodar_script(
        tmp_path, "itens-zerados.js", _IDS_ZERADOS, "zeroItemsList",
        {"/itens/api/zerados": ZERADOS}, dataset=_DATASET_ZERADOS,
        acoes="""
        const nomes = () => (porId['zeroItemsList'].innerHTML.match(/data-zero-open="([^"]+)"/g) || []).join(',');
        const tudo = nomes();
        opcoes[3].clicar();            // desliga ZERADOS
        const semZerados = nomes();
        opcoes[0].clicar();            // desliga CORRIGIR: sobra nada
        const semNada = porId['zeroItemsList'].innerHTML;
        opcoes[3].clicar();            // liga ZERADOS de novo
        extra = { tudo, semZerados, semNada, voltou: nomes(), status: porId['zeroItemsStatus'].textContent };
        """,
    )

    extra = resultado["extra"]
    assert "FITA001" in extra["tudo"] and "LAMP220" in extra["tudo"]
    assert "FITA001" not in extra["semZerados"], "desligar ZERADOS não tirou o item zerado"
    assert "LAMP220" in extra["semZerados"]
    assert "NENHUM DOS 2 ITENS ESTÁ NAS OPÇÕES LIGADAS" in extra["semNada"], "lista vazia por filtro, sem dizer"
    assert "FITA001" in extra["voltou"], "religar a opção não trouxe o item de volta"
    assert extra["status"] == "1 DE 2"
