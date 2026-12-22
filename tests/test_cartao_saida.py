"""Cartão da saída com os valores em reais (22/12/2026, services/cartao_saida.py).

Pedido do usuário: "No local: Piscina está sendo usado 300 reais em materiais hoje! ... mesmo com multiplus usuários na
saida e na imagem?"; regra do valor: "ferramentas e materiais que retornam o valor retorna ... matriais não serão usados
novamente"; "não remova as nf e chave de acessos das imagens, ok?"; "os valores coloca em uma cor que fique bem
visivel". Banco SQLite em memória (fixture de test_cartao_movimento): nada toca a produção.
"""
from io import BytesIO

import pytest
from PIL import Image

from galint_flask.extensions import db
from galint_flask.models import Item
from galint_flask.services import cartao_movimento, cartao_saida, stock_count_service, valor_local
import test_cartao_movimento as cartao_base

app = cartao_base.app  # a fixture do banco de mentira (SQLite) e da foto vermelha do item P1
_textos_desenhados = cartao_base._textos_desenhados
_vermelhos = cartao_base._vermelhos


@pytest.fixture
def precos(app, monkeypatch):
    db.session.get(Item, "P1").preco_compra_unitario = 29.0
    db.session.add_all([
        Item(codigo_item="MART", descricao="MARTELO", setor="ALMOX", categoria="Ferramentas", unidade="Unidade",
             preco_compra_unitario=33.22),
        Item(codigo_item="FIO", descricao="FIO 2,5MM", setor="ALMOX", categoria="Elétrica", unidade="Metro",
             tipo_embalagem_novo="rolo", unidades_por_embalagem=100, preco_compra_unitario=1.5),
    ])
    db.session.commit()
    monkeypatch.setattr(stock_count_service, "ultimas_entradas", lambda codigo, **k: [
        {"numero": "28498", "chave_acesso": "33251207463954000104550010000284981123456789"}])
    dias = []
    monkeypatch.setattr(valor_local, "valores_do_dia",
                        lambda dia=None, locais=None: dias.append((dia, sorted(locais))) or {"PISCINA": 100.0})
    return dias


def _pedido(grupos, **extra):
    return {"tipo": "saida", "quando": "16/12/2026 às 15:19", "registrado_por": "JEFERSON", "grupos": grupos, **extra}


def test_quantidade_na_unidade_do_preco():
    rolo = {"embalagem": "rolo", "fator": 100}
    assert cartao_saida.quantidade_base({"quantidade_base": 2.5, "quantidade": "9 UNIDADES"}) == 2.5
    assert cartao_saida.quantidade_base({"quantidade": "1 ROLO = 40 METROS"}) == 40
    assert cartao_saida.quantidade_base({"quantidade": "2 rolos", **rolo}) == 200
    assert cartao_saida.quantidade_base({"quantidade": "50 cm"}) == 0.5
    assert cartao_saida.quantidade_base({"quantidade": "0,5 LITRO"}) == 0.5
    assert cartao_saida.quantidade_base({"quantidade": "3 UNIDADES", **rolo}) == 3
    assert cartao_saida.quantidade_base({"quantidade": ""}) == 0
    assert cartao_saida._reais(1234.5) == "R$ 1.234,50" and cartao_saida._numero(2.0) == "2" and cartao_saida._numero(0.25) == "0,25"


def test_valores_por_item_por_local_e_o_total_sem_a_ferramenta(precos, monkeypatch):
    textos = _textos_desenhados(monkeypatch, _pedido([
        {"pessoa": "MARCELO", "local": "piscina ", "itens": [
            {"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2 LITROS"},
            {"codigo": "MART", "descricao": "MARTELO", "quantidade": "1 UNIDADE", "custodia": "diária"}]},
        {"pessoa": "LORRAN", "local": "BLOCO 4", "itens": [{"codigo": "FIO", "descricao": "FIO", "quantidade": "1 rolo"}]},
    ]))
    assert "NO LOCAL" in textos and "PISCINA" in textos and "BLOCO 4" in textos
    assert "R$ 100,00" in textos and "EM MATERIAIS HOJE" in textos  # o gasto do dia no local, de valor_local
    assert "R$ 58,00" in textos and "2 × R$ 29,00" in textos  # o valor do item escrito na foto, com a conta
    assert "R$ 33,22" in textos and "FERRAMENTA" in textos and "CUSTÓDIA DIÁRIA" in textos
    assert "1 ROLO = 100 METROS" in textos and "R$ 150,00" in textos and "100 × R$ 1,50" in textos
    assert "TOTAL EM MATERIAIS" in textos and "R$ 208,00" in textos  # 58 + 150: a ferramenta volta, fica de fora
    assert "1 FERRAMENTA · R$ 33,22" in textos and "2 COLABORADORES · 3 ITENS" in textos
    assert "NF 28498" in textos and "CHAVE DE ACESSO" in textos  # ordem do usuário: NFs e chave em todo item
    assert not any("SALDO" in texto for texto in textos)  # ordem de 15/12/2026: saída sem saldo
    assert "16/12/2026 ÀS 15:19" in textos and "POR JEFERSON" in textos


def test_gasto_do_dia_e_do_dia_da_saida_e_a_lista_ainda_nao_registrada_entra_na_conta(precos, monkeypatch):
    from datetime import date

    grupos = [{"pessoa": "MARCELO", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2 LITROS"}]}]
    registrada = _textos_desenhados(monkeypatch, _pedido(grupos))
    pendente = _textos_desenhados(monkeypatch, _pedido(grupos, pendente=True))
    assert precos[0] == (date(2026, 12, 16), ["PISCINA"])
    assert "R$ 100,00" in registrada and "R$ 158,00" in pendente  # antes de registrar: 100 do dia + 58 desta lista


def test_valor_em_etiqueta_amarela_e_retirada_rapida_em_cartao_estreito(precos):
    um = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([
        {"pessoa": "MARCELO", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2"}]}]))))
    cores = {cor for _, cor in um.convert("RGB").getcolors(1 << 22)}
    assert cartao_saida.AMARELO in cores  # "os valores coloca em uma cor que fique bem visivel"
    assert um.width == cartao_saida.LARGURA_MEIA + 2 * cartao_saida.MARGEM
    dois_locais = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([
        {"pessoa": "A", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "X", "quantidade": "1"}]},
        {"pessoa": "B", "local": "SAUNA", "itens": [{"codigo": "P1", "descricao": "X", "quantidade": "1"}]}]))))
    assert dois_locais.width == cartao_saida.LARGURA and dois_locais.height < 1.3 * um.height  # lado a lado


def test_so_o_servidor_escolhe_a_foto(precos, tmp_path):
    """Erro achado em 22/12/2026: um "foto" mandado no pedido, com código fora do cadastro, abria qualquer arquivo do
    computador dentro do cartão. Agora a foto só vem do cadastro do item."""
    vermelha = tmp_path / "fora.png"
    Image.new("RGB", (300, 300), (220, 20, 20)).save(vermelha)
    cartao = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([{"pessoa": "A", "local": "PISCINA", "itens": [
        {"codigo": "NAOEXISTE", "descricao": "X", "quantidade": "1", "foto": str(vermelha), "preco": 999}]}])))).convert("RGB")
    assert _vermelhos(cartao, 0, cartao.width, 0, cartao.height) == 0
