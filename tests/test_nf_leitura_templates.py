"""Páginas "Ler NF" e "Conferir NF" (24/11/2026) montadas com dados reais do leitor.

O base.html do site depende do app inteiro (menu, tema, PostgreSQL); aqui ele é trocado por um esqueleto
com os mesmos blocos, e as páginas novas são as reais. Confere que montam e mostram o que importa.
"""
import json
from datetime import date
from types import SimpleNamespace

import jinja2
import pytest

from galint_flask.services import nf_ocr
from tests.danfe_sample import build_danfe_pdf

TEMPLATES = "galint_flask/templates"
BASE = "<html>{% block title %}{% endblock %}{% block extra_css %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}</html>"


@pytest.fixture(scope="module")
def env():
    environment = jinja2.Environment(
        loader=jinja2.ChoiceLoader([jinja2.DictLoader({"base.html": BASE}), jinja2.FileSystemLoader(TEMPLATES)]),
        autoescape=True,
    )
    environment.filters["currency_br"] = lambda value, default="R$ 0,00": f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if value else default
    environment.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}/" + "/".join(str(value) for value in kwargs.values())
    environment.globals["endpoint_exists"] = lambda endpoint: True
    return environment


@pytest.fixture(scope="module")
def result():
    parsed = nf_ocr.read_and_parse(build_danfe_pdf(), "nf.pdf")
    for item in parsed["itens"]:
        item["sugestoes"] = [{"codigo": "FITA001", "descricao": "FITA ISOLANTE 19MM 20M", "marca": "3M", "unidade": "Metro", "score": 0.81, "motivo": "nome parecido",
                              "fator_embalagem": 20.0, "unidade_documental": "rolo", "converte_embalagem": True}] if item["n"] == 4 else []
        item["acao"] = "FITA001" if item["n"] == 4 else "novo"
    return parsed


def test_review_page_renders_compact_form(env, result):
    reading = SimpleNamespace(id=7, arquivo_nome="nf.pdf")
    html = env.get_template("nf/leitura_conferir.html").render(
        reading=reading, result=result, header=result["cabecalho"], items=result["itens"], launched=set(), today=date(2026, 11, 24).isoformat()
    )
    assert 'name="numero" value="12345"' in html
    assert 'name="data_emissao" type="date" value="2026-11-18"' in html
    assert 'value="CABO FLEXIVEL 2,5MM AZUL ROLO 100M"' in html
    assert 'name="quantidade_1" inputmode="decimal" value="2"' in html
    assert 'name="valor_unitario_1" inputmode="decimal" value="289,90"' in html
    assert 'name="valor_unitario_6" inputmode="decimal" value="0,35"' in html
    assert '<option value="FITA001" data-fator="20.0" data-unidade-doc="rolo" data-unidade-base="Metro" data-converte="true" selected>FITA ISOLANTE 19MM 20M · 3M · Metro (81%)</option>' in html
    assert 'js/nf-prova-real.js' in html and 'css/nf-prova-real.css' in html and 'data-role="prova"' in html
    tabela = html.split('<template id="nfLinhaManual">')[0]  # a linha modelo do "+ ITEM" (23/12/2026) fica de fora
    assert tabela.count("Item novo (pré-cadastro)") == 6
    # Estoque (26/11/2026): saldo e "Já entrou …" por linha, preenchidos pela rota nf_leitura.estoque_do_item.
    assert tabela.count('name="estoque_') == 6 and 'name="estoque_4"' in html
    assert "/nf_leitura.estoque_do_item/__CODIGO__" in html


def test_review_page_without_the_stock_route_before_the_restart(env, result):
    reading = SimpleNamespace(id=7, arquivo_nome="nf.pdf")
    env.globals["endpoint_exists"] = lambda endpoint: endpoint != "nf_leitura.estoque_do_item"
    try:
        html = env.get_template("nf/leitura_conferir.html").render(
            reading=reading, result=result, header=result["cabecalho"], items=result["itens"], launched=set(), today="2026-11-26"
        )
    finally:
        env.globals["endpoint_exists"] = lambda endpoint: True
    assert 'name="estoque_' not in html and "const stockUrl = '';" in html


def test_list_page_renders_statuses(env, result):
    readings = [
        SimpleNamespace(id=1, status="lida", numero_documento="12345", fornecedor_nome="FERRAGENS SAO JOSE LTDA", valor_total=1501.9, arquivo_nome="a.pdf", mensagem=None),
        SimpleNamespace(id=2, status="lendo", numero_documento=None, fornecedor_nome=None, valor_total=None, arquivo_nome="b.jpg", mensagem=None),
        SimpleNamespace(id=3, status="erro", numero_documento=None, fornecedor_nome=None, valor_total=None, arquivo_nome="c.png", mensagem="Tesseract não encontrado neste servidor."),
        SimpleNamespace(id=4, status="lendo", numero_documento=None, fornecedor_nome=None, valor_total=None, arquivo_nome="d.pdf", mensagem=None),
        SimpleNamespace(id=5, status="arquivada", numero_documento="3891", fornecedor_nome="ACQUA ILHA", valor_total=11925.0, arquivo_nome="e.pdf", mensagem=None),
    ]
    html = env.get_template("nf/leitura.html").render(
        readings=readings,
        results={1: json.loads(json.dumps(result)), 2: {}, 3: {}, 4: {}, 5: {}},
        fila_pos={2: 1, 4: 2},
        status_labels={"lendo": "Lendo…", "lida": "Pronta para conferir", "erro": "Erro", "lancada": "Lançada", "arquivada": "Já no GALINT · arquivo guardado"},
        ocr={"ok": True, "pdf": True, "message": ""},
        accept=".jpg,.pdf",
    )
    assert "Pronta para conferir" in html and "R$ 1.501,90" in html
    assert 'data-status="lendo"' in html and "Tesseract não encontrado" in html
    assert "/nf_leitura.conferir/1" in html
    # Fila (25/11/2026): a 2ª espera a vez; NF já no GALINT fica guardada, com Imprimir.
    assert html.count("Lendo…") == 1 and "Na fila · 2º" in html
    assert "Já no GALINT · arquivo guardado" in html
    assert "/nf_leitura.imprimir/5" in html
    # 09/12/2026: a miniatura abre a NF ("coloca essas miniaturas em Lêr NF também"); Ver NF e o botão do PDF saíram.
    assert html.count('class="nf-mini"') == 5 and 'data-src="/nf_leitura.miniatura/5"' in html
    # Lentidão de 09/12/2026: uma pergunta só pelas que faltam, a cada 2 s; nada de HEAD + GET por imagem.
    assert '"/nf_leitura.miniaturas_situacao/"' in html and "setTimeout(perguntar, 2000)" in html and "'HEAD'" not in html
    assert "/nf.nf_index/3891" not in html and "Ver NF" not in html and 'title="Ver o arquivo"' not in html
    assert "/nf_leitura.conferir/5" not in html
    # Ler NF e Documentos Fiscais numa página só, em abas (25/11/2026).
    assert '<a class="active" href="/nf_leitura.index/">' in html and 'href="/nf.nf_index/">' in html


def test_list_page_works_before_the_server_restart(env):
    """O template vale na hora; a view nova só depois de religar. Sem fila_pos, nada quebra."""
    readings = [SimpleNamespace(id=2, status="lendo", numero_documento=None, fornecedor_nome=None, valor_total=None, arquivo_nome="b.jpg", mensagem=None)]
    html = env.get_template("nf/leitura.html").render(
        readings=readings, results={2: {}}, status_labels={"lendo": "Lendo…"}, ocr={"ok": True, "pdf": True, "message": ""}, accept=".pdf"
    )
    assert "Lendo…" in html and "Na fila" not in html


@pytest.mark.parametrize(("is_pdf", "expected"), [(True, '<iframe id="nf" src="/arquivo"'), (False, '<img id="nf" src="/arquivo"')])
def test_print_page(env, is_pdf, expected):
    html = env.get_template("nf/leitura_imprimir.html").render(reading=SimpleNamespace(numero_documento="3891"), is_pdf=is_pdf, file_url="/arquivo")
    assert expected in html and "print()" in html and "<title>NF 3891</title>" in html


def test_review_page_shows_model_and_same_purchase(env, result):
    """25/11/2026: o rótulo do número diz o modelo (NF-e/NFC-e) e a compra parecida tem o botão de juntar."""
    html = env.get_template("nf/leitura_conferir.html").render(
        reading=SimpleNamespace(id=7, arquivo_nome="nf.pdf"), result=result, header=result["cabecalho"], items=result["itens"], launched=set(),
        today="2026-11-25", parecidas=[{"id": 9, "tipo": "cupom", "numero": "555", "data": "2026-11-19", "total": 1501.9}],
    )
    assert '<label class="form-label small mb-0" for="nfNumero">NF-e</label>' in html
    assert "Pode ser <strong>CUPOM 555</strong> · 19/11/2026 · R$ 1.501,90, já lançado." in html
    assert 'action="/nf_leitura.unir/7"' in html and 'name="documento_id" value="9"' in html


def test_review_page_has_the_units_per_package_field(env, result):
    """23/12/2026: "BUCHA ... 250PC" em item sem embalagem; o campo vem com o número lido na descrição da NF."""
    reading = SimpleNamespace(id=7, arquivo_nome="nf.pdf")
    items = [dict(item, por_embalagem=250 if item["n"] == 1 else None) for item in result["itens"]]
    html = env.get_template("nf/leitura_conferir.html").render(
        reading=reading, result=result, header=result["cabecalho"], items=items, launched=set(), today="2026-12-23"
    )
    assert html.count('name="por_embalagem_') == len(items)
    assert 'name="por_embalagem_1" value="250" data-detected="250"' in html
    assert 'name="por_embalagem_2" value="" data-detected=""' in html


def test_review_page_has_the_typed_item_row(env, result):
    """23/12/2026: "Mesmo que os itens não sejam lidos ..., o sistema tem que deixar a nf entrar. então edito os itens
    manualmente". O "+ ITEM" acrescenta a linha modelo (manual_N, descrição na NF, item novo ou outro); a NF sem nenhum
    item lido já abre com uma linha."""
    reading = SimpleNamespace(id=7, arquivo_nome="NF digitalizada.pdf")
    html = env.get_template("nf/leitura_conferir.html").render(
        reading=reading, result={"cabecalho": result["cabecalho"], "itens": [], "avisos": []}, header=result["cabecalho"], items=[],
        launched=set(), today="2026-12-23",
    )
    assert 'id="nfMaisItem"' in html and '<template id="nfLinhaManual">' in html
    modelo = html.split('<template id="nfLinhaManual">')[1].split("</template>")[0]
    for campo in ('name="manual___N__"', 'name="incluir___N__"', 'name="descricao_nf___N__"', 'name="quantidade___N__"',
                  'name="valor_unitario___N__"', 'name="acao___N__"', 'name="outro___N__"', 'name="descricao___N__"'):
        assert campo in modelo, campo
    assert "if (!form.querySelector('tr[data-line]')) maisItem(false);" in html


def test_upload_list_offers_the_access_key_field_on_error(env):
    """23/12/2026: a NF cuja chave nenhuma leitura achou fica com o campo para digitar a chave."""
    erro = SimpleNamespace(id=98, status="erro", numero_documento=None, fornecedor_nome=None, valor_total=None, arquivo_nome="NF digitalizada.pdf",
                           mensagem="CHAVE DE ACESSO NÃO LIDA.", criado_em=None)
    lida = SimpleNamespace(id=97, status="lida", numero_documento="624172", fornecedor_nome="CITYLAR", valor_total=3519.0, arquivo_nome="NF digitalizada.pdf",
                           mensagem=None, criado_em=None)
    contexto = dict(readings=[erro, lida], results={98: {}, 97: {}}, fila_pos={}, enviado_por={}, miniaturas_prontas=set(),
                    status_labels={"erro": "Erro", "lida": "Pronta para conferir"}, pode_conferir=True, pode_enviar=False)
    html = env.get_template("nf/uploads.html").render(**contexto)
    assert 'action="/nf_leitura.usar_chave/98"' in html and 'placeholder="CHAVE DE ACESSO"' in html
    assert "/nf_leitura.usar_chave/97" not in html
    env.globals["endpoint_exists"] = lambda endpoint: endpoint != "nf_leitura.usar_chave"
    try:
        antes_de_religar = env.get_template("nf/uploads.html").render(**contexto)
    finally:
        env.globals["endpoint_exists"] = lambda endpoint: True
    assert "usar_chave" not in antes_de_religar and "CHAVE DE ACESSO NÃO LIDA." in antes_de_religar
