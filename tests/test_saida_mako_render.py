"""A tela de Saída (templates_mako/movements/saida.mako) renderiza para administrador e para os demais.

30/11/2026, pedidos do usuário:
- "nas saídas, a quantidade em estoque fique exposta e clicável para edição direta em um modal; essa opção de edição
  só será disponível para administradores": PODE_EDITAR_ESTOQUE sai true só para administrador;
- "ao fazermos uma saída de material, ter a opção de compartilhar as saídas via WhatsApp; ter aquele símbolo de
  compartilhamento": ícone no cabeçalho "Itens para Saída" e janela "Saídas registradas" com o compartilhar.
Renderiza sem banco (lição de 30/11/2026: template publicado vale na hora; erro de template derruba a página).
"""
import json
import re
from types import SimpleNamespace

import pytest
from flask import Flask

from galint_flask.mako_renderer import _lookup


def _render(admin: bool, nome: str = "JEFERSON DOS SANTOS") -> str:
    app = Flask(__name__)
    app.config.update(SECRET_KEY="x", SERVER_NAME="localhost")
    usuario = SimpleNamespace(is_authenticated=True, is_admin=1 if admin else 0, nome=nome, matricula="1", setor="", cargo="", username="teste")
    contexto = dict(
        url_for=lambda endpoint, **k: "/" + endpoint,
        current_user=usuario,
        get_flashed_messages=lambda **k: [],
        request=SimpleNamespace(path="/movimentos/saida", endpoint="movements.saida", args={}, url_rule=None, full_path="/movimentos/saida"),
        system_name="GALINT",
        tojson=lambda valor: json.dumps(valor),
        endpoint_exists=lambda nome: True,
        usuarios=[],
        build_sidebar_navigation=lambda: {"entries": [], "footer_user_label": "TESTE"},
    )
    with app.test_request_context("/movimentos/saida"):
        return _lookup.get_template("movements/saida.mako").render(**contexto)


def _render_saidas_hub() -> str:
    app = Flask(__name__)
    app.config.update(SECRET_KEY="x", SERVER_NAME="localhost")
    usuario = SimpleNamespace(is_authenticated=True, is_admin=True, nome="TESTE", matricula="1", setor="", cargo="", username="teste")
    contexto = dict(
        url_for=lambda endpoint, **k: "/" + endpoint,
        current_user=usuario,
        get_flashed_messages=lambda **k: [],
        request=SimpleNamespace(path="/movimentos/registro-de-saidas", endpoint="movements.saidas_hub", args={}, url_rule=None, full_path="/movimentos/registro-de-saidas"),
        system_name="GALINT",
        tojson=lambda valor: json.dumps(valor),
        endpoint_exists=lambda nome: True,
        build_sidebar_navigation=lambda: {"entries": [], "footer_user_label": "TESTE"},
    )
    with app.test_request_context("/movimentos/registro-de-saidas"):
        return _lookup.get_template("movements/saidas_hub.mako").render(**contexto)


@pytest.mark.parametrize("admin, esperado", [(True, "true"), (False, "false")])
def test_stock_edit_only_for_admins(admin, esperado):
    html = _render(admin)
    assert f"const PODE_EDITAR_ESTOQUE = {esperado};" in html
    assert 'id="stockCountModal"' in html  # o modal da contagem física (base.mako) está na página
    assert "buildQueuedItemStockLineHtml(item)" in html


def test_whatsapp_share_icon_and_registered_window():
    html = _render(True, nome='JOSÉ "ZÉ" D\'ÁVILA')
    assert 'id="btn-compartilhar-saida"' in html and "bi-share" in html
    assert 'id="saidaRegistradaModal"' in html and 'id="btn-saida-registrada-whatsapp"' in html
    # O nome de quem registra entra como texto JSON válido no script (aspas não quebram o JavaScript).
    linha = re.search(r"const REGISTRADO_POR = (.*);", html).group(1)
    assert json.loads(linha) == 'JOSÉ "ZÉ" D\'ÁVILA'
    assert "mostrarSaidaRegistrada(gruposRegistrados);" in html
    assert "alert('✓ Saídas registradas com sucesso.');" not in html


def test_modal_keeps_the_embedded_form_space_reserved():
    html = _render_saidas_hub()
    assert "const panelHeight = panel.getBoundingClientRect().height;" in html
    assert "panel.style.height = panelHeight + 'px';" in html
    assert "panel.style.height = previousStyles.panelHeight;" in html


def test_whatsapp_message_format_and_photos():
    """01/12/2026, pedido do usuário: mensagem organizada com colaborador, local e material em negrito ("com rótulos",
    igual ao app) e "a mesma mesclagem das imagens dos itens que saiu" (fotos juntas na janela e no compartilhar)."""
    html = _render(True)
    for trecho in ("'📤 *SAÍDA DE MATERIAL*'", "'👤 Colaborador: ' + negritoWhatsApp(grupo.usuario)",
                   "'📍 Local: ' + negritoWhatsApp(grupo.local)", "'📦 ' + negritoWhatsApp(", "'✍️ Registrado por: '"):
        assert trecho in html, trecho
    assert "'Retirado por: '" not in html
    assert 'id="saida-registrada-colagem"' in html
    assert "navigator.share({ files: arquivos, text: texto })" in html
    assert "function montarColagem(fotos)" in html


def test_whatsapp_on_computer_opens_the_app_directly():
    """02/12/2026, print do usuário: pelo site, a mensagem chegou com os emojis trocados por "�" e o texto duas vezes.
    No computador o WhatsApp abre pelo whatsapp:// (sem a página do wa.me, que estragava os emojis); o wa.me fica só
    para o celular. O texto fica copiado antes de abrir/compartilhar."""
    html = _render(True)
    assert "link.href = 'whatsapp://send?text=' + parametro;" in html
    assert re.search(r"if \(!NO_COMPUTADOR\) \{\s+window\.open\('https://wa\.me/\?text=' \+ parametro", html)
    inicio = html.index("async function compartilharSaida(")
    assert html.index("copiarTexto(texto);", inicio) < html.index("navigator.share({ files: arquivos, text: texto })", inicio)


def test_whatsapp_sends_the_image_card():
    """02/12/2026: "gerar uma imagem ... e compartilhar ela para o whatsapp ... e não texto". A Saída pede o cartão ao
    GALINT (POST /movimentos/cartao) e manda só a imagem; sem o cartão, o texto com as fotos de antes."""
    html = _render(True)
    assert 'const URL_CARTAO = "/movements.cartao_saida";' in html
    assert "navigator.share({ files: [cartao] })" in html
    assert "return compartilharComTexto(listaGrupos);" in html
    assert "cartaoDaSaida(gruposRegistrados)" in html  # a prévia da janela Saídas registradas é o cartão


def test_saida_que_passou_de_um_dia_para_o_outro_mostra_a_data():
    """08/12/2026, pedido do usuário com o print da lista: "quero que coloque datas nas saídas que ficaram aqui de um dia
    para o outro". Cada item guarda a hora em que entrou na lista; o de outro dia leva a data ao cabeçalho e ao
    colaborador (o comportamento foi simulado no Node com itens de hoje, de ontem e de três dias antes)."""
    html = _render(True)
    assert '<span class="saida-dia-anterior" id="saida-dia-anterior" hidden></span>' in html
    assert "item.adicionado_em = new Date().toISOString();" in html
    assert "item.adicionado_em = String(draft.savedAt);" in html  # lista salva antes da mudança
    assert "'SAÍDA DO DIA ANTERIOR: '" in html and "'SAÍDA PENDENTE DESDE: '" in html
    assert "buildDataDaListaHtml(dataDoGrupo, 'group-row-data')" in html
    assert "atualizarAvisoDiaAnterior();" in html
