"""A medida escrita no nome é só referência (23/12/2026).

Ordem do usuário: "quando coloco 18Kg ou 18L é só referencia. não é pra muktiplicar nada por conta da descrição do
produto." Erro que originou: o TECHPLUS TOP 1000 18KG (cadastro em Unidade, sem embalagem) ganhou grandeza 18 pelo nome
ao salvar, e a NF de 5 unidades entrou como 90 kg; no Editar item aparecia 90 em vez de 5.
"""
from types import SimpleNamespace

from galint_flask.services import legacy_stock_normalizer as normalizador
from galint_flask.services.inventory import inventory_service


def _item(**campos):
    base = dict(codigo_item="X", descricao="", unidade="Unidade", categoria="Material Construção", marca=None,
                tipo_embalagem_novo=None, tipo_embalagem=None, grandeza_referencia=None, litros_por_embalagem=None,
                unidades_por_embalagem=None, setor=None, product_units=[], product_unit_conversions=[])
    base.update(campos)
    return SimpleNamespace(**base)


def test_item_sem_embalagem_nao_multiplica_nem_com_grandeza_gravada():
    techplus = _item(descricao="TECHPLUS TOP 1000 18KG", grandeza_referencia=18.0)

    assert normalizador.resolve_packaging_factor(techplus) == 0.0
    assert normalizador.resolve_canonical_unit(techplus) == "un"
    assert normalizador.infer_packaging_measure(techplus) is None
    assert normalizador.resolve_packaging_quantity_and_unit(techplus, 5) is None  # a NF de 5 entra como 5


def test_medida_no_nome_nao_vira_tamanho_da_embalagem():
    massa = _item(descricao="MASSA ADESIVA 400G")
    lata_sem_tamanho = _item(descricao="TINTA ACRÍLICA BRANCA 18L", tipo_embalagem_novo="lata")

    assert normalizador.resolve_packaging_factor(massa) == 0.0
    assert normalizador.resolve_canonical_unit(massa) == "un"
    assert normalizador.resolve_packaging_factor(lata_sem_tamanho) == 0.0


def test_tamanho_escrito_no_campo_da_embalagem_continua_valendo():
    lata = _item(descricao="TINTA ACRÍLICA BRANCA", tipo_embalagem_novo="lata", litros_por_embalagem=18.0, unidade="Litro")
    rolo = _item(descricao="FITA ZEBRADA", tipo_embalagem_novo="rolo", unidades_por_embalagem=200.0, unidade="Metro")
    caixa = _item(descricao="BUCHA 8", tipo_embalagem_novo="caixa", unidades_por_embalagem=100.0)

    assert normalizador.resolve_packaging_factor(lata) == 18.0
    assert normalizador.resolve_packaging_factor(rolo) == 200.0
    assert normalizador.resolve_packaging_factor(caixa) == 100.0
    assert normalizador.resolve_canonical_unit(rolo) == "m"


def test_item_sem_embalagem_em_quilo_continua_em_quilo():
    areia = _item(descricao="AREIA LAVADA", unidade="Quilo")

    assert normalizador.resolve_canonical_unit(areia) == "kg"
    assert normalizador.resolve_packaging_factor(areia) == 0.0


def test_salvar_o_cadastro_nao_tira_tamanho_do_nome():
    payload = inventory_service._hydrate_missing_packaging_metadata({
        "descricao": "TECHPLUS TOP 1000 18KG", "unidade": "Unidade", "categoria": "Material Construção",
    })

    assert payload.get("grandeza_referencia") in (None, "")
    assert payload.get("litros_por_embalagem") in (None, "")
    assert payload.get("tipo_embalagem_novo") in (None, "")
    assert payload.get("unidade") == "Unidade"
