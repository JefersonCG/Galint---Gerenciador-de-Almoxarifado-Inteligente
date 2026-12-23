"""Cartão padrão da retirada e da devolução, com os valores (22/12/2026, services/cartao_padrao.py).

Pedidos do usuário: "No local: Piscina está sendo usado 300 reais em materiais hoje! ... mesmo com multiplus usuários na
saida e na imagem?"; "não remova as nf e chave de acessos das imagens, ok?"; "os valores coloca em uma cor que fique bem
visivel"; "vamos ter um padrão de imagem unica. e todas as devoluções coloca o calculo da quantidade retirada e
devolvida. tipo: foi retirado 16 arruelas, usada 10 e devolvido 6 ao estoque"; "e os avatares tem que aparecerem nas
imagens, não esqueça"; "em devolução, não tem que aparecer o valor total em estoque e sim o valor retirado. e abaixo
colocar a quantidade devolvida e que sobrará a que foi usada". Banco SQLite em memória (fixture de
test_cartao_movimento): nada toca a produção.
"""
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from flask import current_app
from PIL import Image

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, Saida, StockMovement, Usuario
from galint_flask.services import avatares, cartao_movimento, cartao_padrao, stock_count_service, valor_local
import test_cartao_movimento as cartao_base

app = cartao_base.app  # a fixture do banco de mentira (SQLite) e da foto vermelha do item P1
_textos_desenhados = cartao_base._textos_desenhados
_vermelhos = cartao_base._vermelhos

RAIMUNDO = "6772852951062"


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


def _pedido(grupos, tipo="saida", **extra):
    return {"tipo": tipo, "quando": "16/12/2026 às 15:19", "registrado_por": "JEFERSON", "grupos": grupos, **extra}


def test_quantidade_na_unidade_do_preco():
    rolo = {"embalagem": "rolo", "fator": 100}
    assert cartao_padrao.quantidade_base({"quantidade_base": 2.5, "quantidade": "9 UNIDADES"}) == 2.5
    assert cartao_padrao.quantidade_base({"quantidade": "1 ROLO = 40 METROS"}) == 40
    assert cartao_padrao.quantidade_base({"quantidade": "2 rolos", **rolo}) == 200
    assert cartao_padrao.quantidade_base({"quantidade": "50 cm"}) == 0.5
    assert cartao_padrao.quantidade_base({"quantidade": "0,5 LITRO"}) == 0.5
    assert cartao_padrao.quantidade_base({"quantidade": "3 UNIDADES", **rolo}) == 3
    assert cartao_padrao.quantidade_base({"quantidade": ""}) == 0
    assert cartao_padrao._reais(1234.5) == "R$ 1.234,50" and cartao_padrao._numero(2.0) == "2"
    assert cartao_padrao._numero(0.25) == "0,25" and cartao_padrao._numero(4800) == "4.800"


def test_valores_por_item_por_local_e_o_total_sem_a_ferramenta(precos, monkeypatch):
    textos = _textos_desenhados(monkeypatch, _pedido([
        {"pessoa": "MARCELO", "local": "piscina ", "itens": [
            {"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2 LITROS"},
            {"codigo": "MART", "descricao": "MARTELO", "quantidade": "1 UNIDADE", "custodia": "diária"}]},
        {"pessoa": "LORRAN", "local": "BLOCO 4", "itens": [{"codigo": "FIO", "descricao": "FIO", "quantidade": "1 rolo"}]},
    ]))
    assert "NO LOCAL" in textos and "PISCINA" in textos and "BLOCO 4" in textos
    assert "R$ 100,00" in textos and "EM MATERIAIS HOJE" in textos  # o gasto do dia no local, de valor_local
    assert "R$ 58,00" in textos and "2 × R$ 29,00" in textos  # o valor do item, com a conta
    assert "R$ 33,22" in textos and "FERRAMENTA" in textos and "CUSTÓDIA DIÁRIA" in textos
    assert "1 ROLO = 100 METROS" in textos and "R$ 150,00" in textos and "100 × R$ 1,50" in textos
    assert "TOTAL EM MATERIAIS" in textos and "R$ 208,00" in textos  # 58 + 150: a ferramenta volta, fica de fora
    assert "1 FERRAMENTA · R$ 33,22" in textos and "2 COLABORADORES · 3 ITENS" in textos
    assert "NFS: 28498" in textos  # ordem do usuário: NFs e chave em todo item
    assert any(texto.startswith("CHAVE DE ACESSO: 3325 1207") for texto in textos), textos
    assert not any("SALDO" in texto for texto in textos)  # ordem de 15/12/2026: saída sem saldo
    assert "16/12/2026 ÀS 15:19" in textos and "POR JEFERSON" in textos


def test_gasto_do_dia_e_do_dia_da_saida_e_a_lista_ainda_nao_registrada_entra_na_conta(precos, monkeypatch):
    grupos = [{"pessoa": "MARCELO", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2 LITROS"}]}]
    registrada = _textos_desenhados(monkeypatch, _pedido(grupos))
    pendente = _textos_desenhados(monkeypatch, _pedido(grupos, pendente=True))
    assert precos[0] == (date(2026, 12, 16), ["PISCINA"])
    assert "R$ 100,00" in registrada and "R$ 158,00" in pendente  # antes de registrar: 100 do dia + 58 desta lista


def test_valor_em_etiqueta_amarela_e_um_quadro_por_local(precos):
    um = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([
        {"pessoa": "MARCELO", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2"}]}]))))
    cores = {cor for _, cor in um.convert("RGB").getcolors(1 << 22)}
    assert cartao_padrao.AMARELO in cores  # "os valores coloca em uma cor que fique bem visivel"
    assert um.width == cartao_padrao.LARGURA
    dois_locais = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([
        {"pessoa": "A", "local": "PISCINA", "itens": [{"codigo": "P1", "descricao": "X", "quantidade": "1"}]},
        {"pessoa": "B", "local": "SAUNA", "itens": [{"codigo": "P1", "descricao": "X", "quantidade": "1"}]}]))))
    assert dois_locais.width == cartao_padrao.LARGURA and dois_locais.height > um.height  # um quadro embaixo do outro


def test_so_o_servidor_escolhe_a_foto(precos, tmp_path):
    """Erro achado em 22/12/2026: um "foto" mandado no pedido, com código fora do cadastro, abria qualquer arquivo do
    computador dentro do cartão. Agora a foto só vem do cadastro do item."""
    vermelha = tmp_path / "fora.png"
    Image.new("RGB", (300, 300), (220, 20, 20)).save(vermelha)
    cartao = Image.open(BytesIO(cartao_movimento.desenhar(_pedido([{"pessoa": "A", "local": "PISCINA", "itens": [
        {"codigo": "NAOEXISTE", "descricao": "X", "quantidade": "1", "foto": str(vermelha), "preco": 999}]}])))).convert("RGB")
    assert _vermelhos(cartao, 0, cartao.width, 0, cartao.height) == 0


# ---------------------------------------------------------------- devolução


@pytest.fixture
def devolucao_da_arruela(precos):
    """RAIMUNDO retirou 16 ARRUELAS (pacote de 300) às 09:10 e devolveu 6 às 15:19, como a produção grava."""
    db.session.add_all([
        Usuario(matricula=RAIMUNDO, nome="RAIMUNDO", setor="OFICIAL DE ELÉTRICA"),
        Item(codigo_item="ARR", descricao="ARRUELA 5/16", setor="ALMOX", categoria="Material", unidade="Unidade",
             tipo_embalagem_novo="pacote", unidades_por_embalagem=300, preco_compra_unitario=36.0,
             preco_compra_unitario_base=0.12),
    ])
    saida = Saida(codigo_item="ARR", matricula=RAIMUNDO, quantidade=16, local_servico="BLOCO 5 - POSTE 3",
                  data_saida=datetime(2026, 12, 16, 9, 10))
    db.session.add(saida)
    db.session.flush()
    # O motor grava a saída em unidade base, marcada com a linha de `saidas` (sem a marca, o 16 virava 16 pacotes).
    db.session.add(StockMovement(product_id="ARR", movement_type="saida", quantity_base=-16.0, reference_id=str(saida.id_saida),
                                 metadata_json={"linha_antiga": "saidas"}, created_at=datetime(2026, 12, 16, 9, 10)))
    db.session.add(InventarioEvento(codigo_item="ARR", matricula=RAIMUNDO, tipo="devolucao_material", quantidade=6,
                                    data_evento=datetime(2026, 12, 16, 15, 19),
                                    descricao=f"Devolução de Material: ARRUELA 5/16 | Devolvido: 6 un | retorno_unit=unidade | Retirado por: RAIMUNDO (Mat. {RAIMUNDO})"))
    db.session.commit()


def test_devolucao_mostra_retirado_devolvido_e_usado_e_o_valor_retirado(devolucao_da_arruela, monkeypatch):
    textos = _textos_desenhados(monkeypatch, _pedido([{"pessoa": "RAIMUNDO", "local": "", "itens": [
        {"codigo": "ARR", "descricao": "ARRUELA 5/16", "quantidade": "6 UNIDADES", "saldo": "410 UNIDADES"}]}], tipo="devolucao"))
    assert "DEVOLUÇÃO DE MATERIAIS" in textos
    assert "RETIRADO 16 UNIDADES" in textos  # "foi retirado 16 arruelas, usada 10 e devolvido 6"
    assert "DEVOLVIDO" in textos and "6 UNIDADES" in textos and "USADO" in textos and "10 UNIDADES" in textos
    assert "R$ 1,92" in textos and "16 × R$ 0,12" in textos  # a etiqueta é o valor retirado
    assert "R$ 0,72" in textos and "R$ 1,20" in textos  # devolvido e usado, cada um com o valor
    assert "RETIRADO" in textos and "DEVOLVIDO R$ 0,72" in textos and "USADO R$ 1,20" in textos  # o rodapé
    assert "BLOCO 5 - POSTE 3" in textos  # o local é o da retirada
    assert "OFICIAL DE ELÉTRICA" in textos and "RAIMUNDO" in textos
    assert "NFS: 28498" in textos
    # "em devolução, não tem que aparecer o valor total em estoque e sim o valor retirado"
    assert not any("SALDO" in texto or "VOLTOU AO ESTOQUE" in texto for texto in textos), textos


def test_devolucao_sem_a_retirada_de_origem_diz_so_o_devolvido(precos, monkeypatch):
    textos = _textos_desenhados(monkeypatch, _pedido([{"pessoa": "FULANO", "itens": [
        {"codigo": "P1", "descricao": "ALGICIDA", "quantidade": "2 LITROS"}]}], tipo="devolucao"))
    assert "DEVOLVIDO 2 LITROS" in textos and "R$ 58,00" in textos and "DEVOLVIDO R$ 58,00" in textos


# ---------------------------------------------------------------- avatares


def test_homonimos_desempatados_por_quem_movimentou_o_item(precos):
    """O cartão do JÚLIO CESAR saiu com a inicial: há dois ativos (KLES e LBM) e o app manda só o nome."""
    db.session.add_all([
        Usuario(matricula="9135608892380", nome="JÚLIO CESAR", setor="TERCERIZADOS - KLES"),
        Usuario(matricula="0942491112988", nome="JÚLIO CESAR", setor="TERCERIZADOS - LBM COMUNICAÇÃO"),
        Saida(codigo_item="P1", matricula="9135608892380", quantidade=2, data_saida=datetime(2026, 12, 16, 15, 19)),
    ])
    db.session.commit()
    grupo = {"pessoa": "JÚLIO CESAR", "itens": [{"codigo": "P1"}]}
    assert cartao_movimento._usuario_do_grupo(grupo, date(2026, 12, 16)).matricula == "9135608892380"
    assert cartao_movimento._usuario_do_grupo({"pessoa": "JÚLIO CESAR", "itens": [{"codigo": "MART"}]}) is None


def test_setor_com_a_empresa_depois_do_traco_tem_avatar(app):
    pasta = Path(current_app.root_path) / "static" / "img" / "avatares"
    pasta.mkdir(parents=True)
    Image.new("RGBA", (64, 64), (20, 220, 40, 255)).save(pasta / "TERCEIRIZADOS.png")
    assert avatares.automatico("TERCERIZADOS - KLES") == "img/avatares/TERCEIRIZADOS.png"
    assert avatares.automatico("TERCEIRIZADOS") == "img/avatares/TERCEIRIZADOS.png"
    assert avatares.automatico("SETOR QUE NAO EXISTE - X") is None


def test_preco_de_centavos_na_conta_do_cartao():
    """23/12/2026: a BUCHA 6 (pacote de 1.000 a R$ 33,90) saía "24 × R$ 0,03" ao lado de R$ 0,81."""
    assert cartao_padrao._reais_unitario(0.0339) == "R$ 0,0339"
    assert cartao_padrao._reais_unitario(0.061) == "R$ 0,061"
    assert cartao_padrao._reais_unitario(0.09996) == "R$ 0,10"  # quatro casas: 0,1000 sem os zeros
    assert cartao_padrao._reais_unitario(0.0638) == "R$ 0,0638"
    assert cartao_padrao._reais_unitario(0.1) == "R$ 0,10"
    assert cartao_padrao._reais_unitario(24.99) == "R$ 24,99"
    assert cartao_padrao._reais_unitario(1234.5) == "R$ 1.234,50"
