"""Pacote na descrição da NF em item sem embalagem (pedido urgente do usuário em 23/12/2026).

A NF 115725 da OBRAMAX trouxe "BUCHA ... 250PC", 2 UN a R$ 24,99. O Ler NF lançou 2 buchas a R$ 24,99 cada, e o
preço do pacote virou o preço de cada bucha: 604 buchas valiam R$ 15.093,96 no estoque, e toda saída e devolução
saía inflada (a retirada do FABRÍCIO, 24 buchas, dava R$ 813,60). Agora a linha entra como 500 buchas a R$ 0,09996.
"""
import json
from datetime import datetime

import pytest

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoqueItem, Entrada, Item, NFLeitura, StockMovement
from galint_flask.services import nf_leitura_service as service
from galint_flask.services.embalagem_na_nf import por_embalagem_na_descricao
from tests.danfe_sample import ACCESS_KEY, SUPPLIER_CNPJ
from tests.test_nf_leitura_flow import client  # noqa: F401 (fixture)

BUCHA = "231905071424"
FLY = "FLY050"
DESCRICAO_NF = "BUCHA NYLON S10 C/ANEL 250PC"


@pytest.mark.parametrize(
    "descricao, esperado",
    [
        ("BUCHA NYLON S8 C/ANEL 500PC", 500),
        (DESCRICAO_NF, 250),
        ("BUCHA NYLON S6 1000PC", 1000),
        ("PARAFUSO PHILIPS 25PCS", 25),
        ("ABRACADEIRA NYLON 1000UN", 1000),
        ("LUVA LATEX 24 UNIDADES", 24),
        ("COPO DESCARTAVEL 200ML C/100", 100),
        ("SACO DE LIXO PCT 50", 50),
        ("SACO DE LIXO 100L C/ 100", 100),
        ("CONTROLADORA CT300", None),
        ("CAMERA HZ-A31PC", None),
        ("MANGUEIRA TRANCADA METRO", None),
        ("FITA C/100M", None),
        ("CAIXA D'AGUA 1000 L", None),
        ("CAIXA 4X2", None),
        ("JOGO DE CHAVES 12PCS", None),
        ("FILTRO C/2", None),
        ("CABO 20M", None),
        ("CIMENTO 1KG", None),
        (None, None),
    ],
)
def test_le_o_tamanho_do_pacote_na_descricao(descricao, esperado):
    assert por_embalagem_na_descricao(descricao) == esperado


def _leitura(descricao=DESCRICAO_NF, codigo=BUCHA):
    db.session.add(Item(codigo_item=BUCHA, descricao="BUCHA 10 SFOR", unidade="Unidade", categoria="Material Elétrico", setor="ALMOXARIFADO"))
    db.session.add(Item(codigo_item=FLY, descricao="FLY TESTE", unidade="Unidade", categoria="Material Elétrico", setor="ALMOXARIFADO",
                        tipo_embalagem_novo="pacote", unidades_por_embalagem=50))
    itens = [{"n": 1, "acao": codigo, "codigo": "231905", "descricao": descricao, "unidade": "UN", "quantidade": 2, "valor_unitario": 24.99}]
    reading = NFLeitura(arquivo_nome="nf 115725.pdf", arquivo_path="nf_leituras/x.pdf", status="lida",
                        resultado_json=json.dumps({"cabecalho": {"numero": "115725", "chave": ACCESS_KEY, "cnpj_emitente": SUPPLIER_CNPJ}, "itens": itens}))
    db.session.add(reading)
    db.session.commit()
    return reading


def _form(reading, **extra):
    form = {"numero": "115725", "chave": ACCESS_KEY, "cnpj": SUPPLIER_CNPJ, "fornecedor": "OBRAMAX", "data_emissao": "2026-02-25",
            "data_recebimento": "2026-12-18", "incluir_1": "1", "acao_1": json.loads(reading.resultado_json)["itens"][0]["acao"],
            "unidade_1": "UN", "quantidade_1": "2", "valor_unitario_1": "24,99"}
    form.update(extra)
    return form


def _linha_lancada(codigo=BUCHA):
    return DocumentoEntradaEstoqueItem.query.filter_by(codigo_item=codigo).one()


def _saldo(codigo):
    return sum(m.quantity_base for m in StockMovement.query.filter_by(product_id=codigo).all())


def _lancar_pelo_app(reading, **linha):
    """O app manda as linhas sem "por_embalagem": vale o tamanho lido na descrição da NF."""
    header = {"numero": "115725", "chave": ACCESS_KEY, "cnpj": SUPPLIER_CNPJ, "fornecedor": "OBRAMAX",
              "data_emissao": datetime(2026, 2, 25).date(), "data_recebimento": datetime(2026, 12, 18).date()}
    item = json.loads(reading.resultado_json)["itens"][0]
    line = {"n": 1, "incluir": True, "acao": "existente", "codigo_item": item["acao"], "descricao": item["descricao"],
            "descricao_nf": item["descricao"], "unidade_nf": "UN", "quantidade": 2, "valor_unitario": 24.99, "codigo_fornecedor": item["codigo"]}
    line.update(linha)
    return service.lancar_leitura(reading, header, [line], usuario="9001", usuario_nome="ADMINISTRADOR")


def test_pacote_na_descricao_entra_em_unidades_pelo_app(client):
    reading = _leitura()
    _lancar_pelo_app(reading)

    linha = _linha_lancada()
    assert float(linha.quantidade_base) == pytest.approx(500)
    assert float(linha.valor_unitario_base) == pytest.approx(0.09996)
    assert "NF: 2 × 250 UN A R$ 24,99." in (linha.observacao or "")
    assert _saldo(BUCHA) == pytest.approx(500)
    bucha = db.session.get(Item, BUCHA)
    assert float(bucha.preco_compra_unitario) == pytest.approx(0.09996)
    # 500 buchas valem o que a NF cobrou (R$ 49,98), não 500 × R$ 24,99.
    assert float(linha.quantidade_base) * float(linha.valor_unitario_base) == pytest.approx(49.98)


def test_conferencia_do_site_manda_o_numero_da_linha(client):
    reading = _leitura()
    response = client.post(f"/nf/leitura/{reading.id}/lancar", data=_form(reading, por_embalagem_1="100"))
    assert response.status_code == 302
    assert float(_linha_lancada().quantidade_base) == pytest.approx(200)
    assert _saldo(BUCHA) == pytest.approx(200)


def test_campo_vazio_na_conferencia_nao_converte(client):
    reading = _leitura()
    client.post(f"/nf/leitura/{reading.id}/lancar", data=_form(reading, por_embalagem_1=""))
    linha = _linha_lancada()
    assert float(linha.quantidade_base) == pytest.approx(2)
    assert "NF:" not in (linha.observacao or "")


def test_item_com_embalagem_cadastrada_fica_como_estava(client):
    reading = _leitura(descricao="FLY TESTE 50PC", codigo=FLY)
    _lancar_pelo_app(reading)
    linha = _linha_lancada(FLY)
    # Item em pacote de 50 já lê a NF em pacotes: 2 pacotes = 100 unidades, sem a conversão nova por cima.
    assert float(linha.quantidade_base) == pytest.approx(100)
    assert "NF:" not in (linha.observacao or "")


def test_ja_estava_no_estoque_com_pacote_so_documenta(client):
    reading = _leitura()
    entrada = Entrada(codigo_item=BUCHA, quantidade=500, data_entrada=datetime(2026, 7, 28, 10, 0))
    db.session.add(entrada)
    db.session.flush()
    antigo = StockMovement(product_id=BUCHA, movement_type="entrada", quantity_base=500, reference_type="entrada",
                           reference_id=str(entrada.id_entrada), created_at=datetime(2026, 7, 28, 10, 0))
    db.session.add(antigo)
    db.session.commit()

    _lancar_pelo_app(reading, movimento_existente=antigo.id)

    linha = _linha_lancada()
    assert linha.stock_movement_id == antigo.id
    assert float(linha.valor_unitario_base) == pytest.approx(0.09996)
    assert "NF: 2 × 250 UN A R$ 24,99." in linha.observacao and "Já estava no estoque: entrada de 28/07/2026." in linha.observacao
    assert _saldo(BUCHA) == pytest.approx(500)  # não somou de novo
