"""Ficha do colaborador em imagem (16/12/2026).

Pedido do usuário, com o print dos cards de Ferramentas em Custódia: "quero que ao clicar em ver ficha, tenha dentro
da página um botão de gerar a imagem do relatório da ficha de todos os materiais que o colaborador está pendente á
devolver. e os que ele perdeu e quebrou sobre posse".

A ficha é uma tabela só, com a miniatura de cada ferramenta: primeiro o que ele tem a devolver (atrasadas na frente),
depois o que perdeu e quebrou, e a coluna SITUAÇÃO separando as duas partes.
"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from galint_flask.services import custodia_ferramentas
from galint_flask.services.custodia_ferramentas import Colaborador, Custodia

AGORA = datetime(2026, 12, 16, 10, 0)

FOTO = 0  # índice das colunas da ficha
FERRAMENTA = 1
CODIGO = 2
QTD = 3
SITUACAO = 4
RETIRADA = 5
DIAS = 6
ONDE = 7


def _custodia(**campos):
    base = dict(
        origem="saida", registro=1, matricula="9833523272125", colaborador="ANTONIO", ex_funcionario=False,
        codigo="7897095032800", descricao="BROCA P/CONCRETO 6X160MM", marca="MTX", foto_path=None, quantidade=1.0,
        tipo="diaria", local="FIXAÇÃO DOS SUPORTE DO CORRIMÃO", retirada_em=AGORA, situacao="posse", agora=AGORA,
    )
    base.update(campos)
    return Custodia(**base)


@pytest.fixture
def static(tmp_path):
    """Pasta static de faz de conta com a foto de uma ferramenta e a do colaborador."""
    (tmp_path / "uploads" / "itens").mkdir(parents=True)
    Image.new("RGB", (40, 40), (200, 30, 30)).save(tmp_path / "uploads" / "itens" / "arco.png")
    Image.new("RGB", (40, 40), (30, 90, 200)).save(tmp_path / "uploads" / "antonio.png")
    return tmp_path


@pytest.fixture
def colaborador():
    return Colaborador(
        matricula="9833523272125", nome="ANTONIO", ex_funcionario=False,
        custodias=[
            _custodia(registro=5625),
            _custodia(
                registro=4312, codigo="7896912707291", descricao="ARCO DE SERRA",
                foto_path="uploads/itens/arco.png", retirada_em=datetime(2026, 9, 22, 11, 44),
            ),
            _custodia(
                registro=5624, codigo="0201", descricao="BATERIA WESCO 18V", tipo="permanente",
                retirada_em=datetime(2026, 12, 15, 8, 0),
            ),
            _custodia(
                registro=900, codigo="0265", descricao="PARAFUSADEIRA WESCO 18V", situacao="perdida",
                retirada_em=datetime(2026, 11, 1, 8, 0), desfecho_em=datetime(2026, 12, 10, 16, 30),
                desfecho_obs="tipo: perdida | motivo: CAIU NO VÃO DO ELEVADOR",
            ),
            _custodia(
                registro=901, codigo="0300", descricao="TALHADEIRA SEXTAVADA", situacao="quebrada",
                retirada_em=datetime(2026, 10, 1, 8, 0), desfecho_em=datetime(2026, 11, 5, 9, 0),
                desfecho_obs="tipo: quebrada | motivo: PONTA LASCOU",
            ),
            _custodia(
                registro=902, codigo="0400", descricao="ENXADA LARGA", situacao="devolvida",
                retirada_em=datetime(2026, 10, 1, 8, 0), desfecho_em=datetime(2026, 10, 2, 9, 0),
            ),
        ],
    )


def _ficha(colaborador, static, **extras):
    return custodia_ferramentas.dados_imagem_ficha(colaborador, raiz_static=Path(static), **extras)


def test_a_ficha_traz_o_que_ele_deve_e_o_que_perdeu_e_quebrou(colaborador, static):
    dados = _ficha(colaborador, static)

    nomes = [linha[FERRAMENTA] for linha in dados["linhas"]]
    assert nomes == [
        "ARCO DE SERRA",                 # atrasada (85 dias) vem na frente
        "BROCA P/CONCRETO 6X160MM",
        "BATERIA WESCO 18V",
        "PARAFUSADEIRA WESCO 18V",       # perdida, a mais recente das duas
        "TALHADEIRA SEXTAVADA",          # quebrada
    ]


def test_a_devolvida_nao_entra_na_ficha(colaborador, static):
    assert "ENXADA LARGA" not in [linha[FERRAMENTA] for linha in _ficha(colaborador, static)["linhas"]]


def test_cada_linha_diz_a_situacao(colaborador, static):
    situacoes = {linha[FERRAMENTA]: linha[SITUACAO] for linha in _ficha(colaborador, static)["linhas"]}

    assert situacoes["ARCO DE SERRA"] == "ATRASADA"
    assert situacoes["BROCA P/CONCRETO 6X160MM"] == "A DEVOLVER"
    assert situacoes["BATERIA WESCO 18V"] == "PERMANENTE"
    assert situacoes["PARAFUSADEIRA WESCO 18V"] == "PERDIDA"
    assert situacoes["TALHADEIRA SEXTAVADA"] == "QUEBRADA"


def test_a_perda_mostra_a_data_e_o_motivo(colaborador, static):
    linha = next(l for l in _ficha(colaborador, static)["linhas"] if l[FERRAMENTA] == "PARAFUSADEIRA WESCO 18V")

    assert linha[ONDE] == "10/12/2026 · CAIU NO VÃO DO ELEVADOR"
    assert linha[RETIRADA] == "01/11/2026"
    assert linha[DIAS] == "39"


def test_perda_sem_motivo_escrito_mostra_o_local(static):
    sem_motivo = Colaborador(
        matricula="1", nome="LORRAN", ex_funcionario=False,
        custodias=[_custodia(situacao="perdida", desfecho_em=datetime(2026, 12, 1, 9, 0), desfecho_obs="")],
    )

    assert _ficha(sem_motivo, static)["linhas"][0][ONDE] == "01/12/2026 · FIXAÇÃO DOS SUPORTE DO CORRIMÃO"


def test_a_pendente_mostra_o_local(colaborador, static):
    linha = next(l for l in _ficha(colaborador, static)["linhas"] if l[FERRAMENTA] == "ARCO DE SERRA")

    assert linha[ONDE] == "FIXAÇÃO DOS SUPORTE DO CORRIMÃO"
    assert linha[CODIGO] == "7896912707291"
    assert linha[QTD] == "1"


def test_as_caixas_contam_pendentes_atrasadas_perdidas_e_quebradas(colaborador, static):
    assert _ficha(colaborador, static)["resumo"] == [
        ("A devolver", "3"), ("Atrasadas", "1"), ("Perdidas", "1"), ("Quebradas", "1"),
    ]


def test_cada_ferramenta_vai_com_a_miniatura(colaborador, static):
    dados = _ficha(colaborador, static)

    assert dados["colunas"][FOTO]["foto"] is True
    arco = next(l for l in dados["linhas"] if l[FERRAMENTA] == "ARCO DE SERRA")
    assert Path(arco[FOTO]).is_file()
    # Ferramenta sem foto cadastrada não quebra a ficha: a célula fica vazia e o desenho põe a caixa cinza.
    assert next(l for l in dados["linhas"] if l[FERRAMENTA] == "BATERIA WESCO 18V")[FOTO] == ""


def test_a_foto_do_colaborador_e_as_etiquetas_entram_no_topo(colaborador, static):
    dados = _ficha(colaborador, static, foto_colaborador="uploads/antonio.png", setor="MANUTENÇÃO", cargo="PEDREIRO")

    assert Path(dados["foto"]).is_file()
    assert dados["assunto"] == "ANTONIO"
    assert dados["etiquetas"] == ["MATRÍCULA 9833523272125", "MANUTENÇÃO", "PEDREIRO"]


def test_foto_fora_da_pasta_static_e_descartada(colaborador, static):
    dados = _ficha(colaborador, static, foto_colaborador="../../fora.png")

    assert dados["foto"] is None


def test_a_ficha_vira_png(colaborador, static):
    from galint_flask.services import relatorio_retiradas

    imagem = relatorio_retiradas.desenhar(_ficha(colaborador, static, empresa=["GALINT"]))

    assert imagem[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(__import__("io").BytesIO(imagem)) as png:
        # A tabela da ficha é mais larga que a do relatório de retiradas (8 colunas) e a linha é alta por causa da foto.
        assert png.width == custodia_ferramentas.LARGURA_FICHA + 2 * 44
        assert png.height > relatorio_retiradas.ALTURA_LINHA_FOTO * 6


def test_a_linha_fica_mais_alta_quando_a_lista_tem_foto():
    from galint_flask.services import relatorio_retiradas

    com_foto = {"colunas": [{"titulo": "", "foto": True}, {"titulo": "Item"}]}
    sem_foto = {"colunas": [{"titulo": "Item"}, {"titulo": "Qtd"}]}

    assert relatorio_retiradas.altura_da_linha(com_foto) == relatorio_retiradas.ALTURA_LINHA_FOTO
    assert relatorio_retiradas.altura_da_linha(sem_foto) == relatorio_retiradas.ALTURA_LINHA


def test_o_botao_da_pagina_aponta_para_uma_rota_que_existe():
    """O botão fica na ficha (templates/tool_custody/detail.html) e tem de achar a rota pelo nome."""
    from flask import Flask

    from galint_flask.views import tool_custody

    app = Flask(__name__)
    app.config.update(SECRET_KEY="ficha", SERVER_NAME="galint.test")
    app.register_blueprint(tool_custody.bp)
    with app.test_request_context():
        from flask import url_for

        endereco = url_for("tool_custody.employee_ficha_imagem", matricula="9833523272125")

    assert endereco.endswith("/controle-ferramentas/funcionario/9833523272125/ficha.imagem")
    detalhe = Path(__file__).resolve().parents[1] / "galint_flask" / "templates" / "tool_custody" / "detail.html"
    assert "tool_custody.employee_ficha_imagem" in detalhe.read_text(encoding="utf-8")


def test_a_pagina_do_colaborador_renderiza_com_o_botao():
    """Regra do projeto: template renderizado antes de publicar (a macro de outro bloco já derrubou /nf/)."""
    from test_nf_index_template_render import _ambiente

    app, chamados = _ambiente()
    vazio = SimpleNamespace(
        nome="ANTONIO", matricula="9833523272125", cargo="PEDREIRO", setor="MANUTENÇÃO", photo_path=None,
        initials="A", total_active=0, active_tools=[], kpis=SimpleNamespace(
            permanent_count=0, temporary_count=0, overdue_count=0, longest_open_days=0, return_actions=0,
            damage_actions=0, repair_actions=0, performance_tone="success", performance_score=100,
        ),
    )
    with app.test_request_context("/controle-ferramentas/funcionario/9833523272125"):
        html = app.jinja_env.get_template("tool_custody/detail.html").render(
            employee=vazio, aba="ferramentas", pode_gerir=True, excluido_em=None, valor_em_posse=0,
        )

    assert "Imagem da ficha" in html
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
