"""Embalagens a conferir e a base "unidade" que ficou velha (07/12/2026).

Pedido do usuário: "verifica porque a tinta está dando como rolo de um lado e litro do outro! Aproveita e veja se, há
mais desses erros de embalagens, por gentileza preciso que resolva." Erros que originaram: a TINTA PISO BRANCO (lata de
18 L) ficou com a base configurada "unidade" e mostrava 36 UNIDADES para 2 latas; a CAÇAMBA P/ TINTA 10L (ferramenta em
Unidade) virava 10 litros por caçamba.
"""
from types import SimpleNamespace

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, ProductUnit, ProductUnitConversion, StockBalance, StockMovement
from galint_flask.services.legacy_stock_normalizer import (
    infer_packaging_measure,
    resolve_canonical_unit,
    resolve_packaging_factor,
    stale_generic_base_unit,
)

TINTA = "7891323079421"


def _unidade(code, base=False):
    return SimpleNamespace(unit_code=code, is_base=base, active=True)


def _item(**kw):
    base = {"descricao": "", "categoria": "Material de Pintura", "marca": None, "unidade": "Litro", "tipo_embalagem_novo": None,
            "tipo_embalagem": None, "unidades_por_embalagem": None, "litros_por_embalagem": None, "grandeza_referencia": None,
            "product_units": [], "product_unit_conversions": []}
    base.update(kw)
    return SimpleNamespace(**base)


def test_base_unidade_velha_em_item_de_litro_tem_que_virar_litro():
    tinta = _item(descricao="TINTA PISO BRANCO", tipo_embalagem_novo="lata", unidades_por_embalagem=18, litros_por_embalagem=18,
                  product_units=[_unidade("unidade", True), _unidade("lata")])
    assert resolve_canonical_unit(tinta) == "un"  # o que as telas mostravam
    assert stale_generic_base_unit(tinta) == "l"
    mangueira = _item(descricao="MANGUEIRA LED 220V BR MORNO ROLO C/100M", unidade="Unidade", tipo_embalagem_novo="rolo",
                      unidades_por_embalagem=100, product_units=[_unidade("unidade", True), _unidade("rolo")])
    assert stale_generic_base_unit(mangueira) == "m"


def test_sem_prova_no_cadastro_a_base_fica():
    saco_de_lixo = _item(descricao="SACO DE LIXO ROLO C/ 50 UN", unidade="Unidade", tipo_embalagem_novo="rolo",
                         unidades_por_embalagem=50, product_units=[_unidade("unidade", True), _unidade("rolo")])
    assert stale_generic_base_unit(saco_de_lixo) is None
    ja_em_litro = _item(descricao="VEDALIT", tipo_embalagem_novo="balde", litros_por_embalagem=18,
                        product_units=[_unidade("litro", True), _unidade("balde")])
    assert stale_generic_base_unit(ja_em_litro) is None


def test_ferramenta_sem_embalagem_nao_tem_conteudo_no_nome():
    cacamba = _item(descricao="CAÇABMBA P/ TINTA 10L", categoria="Ferramentas", unidade="Unidade")
    assert infer_packaging_measure(cacamba) is None
    assert resolve_canonical_unit(cacamba) == "un" and resolve_packaging_factor(cacamba) == 0
    massa = _item(descricao="MASSA ADESIVA 400G", categoria="Material Construção", unidade="Unidade")
    # Até 23/12/2026 o material sem embalagem baixava em fração pelo nome (0,4 kg). Ordem do usuário nesse dia: "quando
    # coloco 18Kg ou 18L é só referencia. não é pra multiplicar nada por conta da descrição do produto".
    assert infer_packaging_measure(massa) is None
    assert resolve_canonical_unit(massa) == "un" and resolve_packaging_factor(massa) == 0


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="embalagens", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Item(codigo_item=TINTA, descricao="TINTA PISO BRANCO", unidade="Litro", categoria="Material de Pintura", setor="ALMOX",
                 tipo_embalagem_novo="lata", unidades_por_embalagem=18, litros_por_embalagem=18),
            ProductUnit(product_id=TINTA, unit_code="unidade", unit_label="Unidade", dimension="unit", is_base=True, active=True),
            ProductUnit(product_id=TINTA, unit_code="lata", unit_label="Lata", dimension="unit", is_base=False, active=True),
            ProductUnitConversion(product_id=TINTA, from_unit="lata", to_unit="unidade", factor=18, active=True),
            StockMovement(product_id=TINTA, movement_type="entrada", quantity_base=36, unit_base="un", reference_type="entrada",
                          reference_id="1", metadata_json={}),
            StockBalance(product_id=TINTA, quantity_base=36, read_model_ready=True),
            Item(codigo_item="0284", descricao="CAÇABMBA P/ TINTA 10L", unidade="Unidade", categoria="Ferramentas", setor="ALMOX"),
            StockMovement(product_id="0284", movement_type="devolucao", quantity_base=10, unit_base="l",
                          reference_type="tool_custody_service", metadata_json={}),
            Item(codigo_item="REJ", descricao="REJUNTE ACRÍLICO AREIA 1KG", unidade="Quilo", categoria="Material Construção",
                 setor="ALMOX", tipo_embalagem_novo="rolo", unidades_por_embalagem=100),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_lista_e_correcao_da_base(app):
    from galint_flask.services import embalagens_conferir
    from galint_flask.services.unit_conversion_engine import UnitConversionEngine

    linhas = {linha["codigo"]: linha for linha in embalagens_conferir.levantar()}
    assert set(linhas) == {TINTA, "0284", "REJ"}
    assert linhas[TINTA]["acao"] == "corrigir" and linhas[TINTA]["unidade"] == "LITRO" and linhas[TINTA]["saldo"] == 36
    assert linhas[TINTA]["fator"] == 18 and linhas[TINTA]["embalagem"] == "LATA"
    assert linhas["0284"]["acao"] == "contar" and linhas["REJ"]["acao"] == "editar"
    assert linhas["REJ"]["motivos"][0]["texto"] == "ROLO EM ITEM DE QUILO"

    resultado = embalagens_conferir.corrigir_base(TINTA, por="JEFERSON DOS SANTOS")
    assert resultado["unidade"] == "LITRO"
    tinta = db.session.get(Item, TINTA)
    bases = [u for u in tinta.product_units if u.is_base and u.active]
    assert [(u.unit_code, u.unit_label, u.dimension) for u in bases] == [("litro", "Litro", "volume")]
    assert resolve_canonical_unit(tinta) == "l" and tinta.ultima_edicao_por == "JEFERSON DOS SANTOS"
    assert UnitConversionEngine().convert_item_to_base(tinta, 1, "lata").quantity_base == pytest.approx(18)
    assert float(db.session.get(StockBalance, TINTA).quantity_base) == 36  # o saldo não muda: já era litro
    assert TINTA not in {linha["codigo"] for linha in embalagens_conferir.levantar()}
    with pytest.raises(ValueError, match="já está de acordo"):
        embalagens_conferir.corrigir_base(TINTA, por="JEFERSON DOS SANTOS")


def test_unidade_mostrada_e_a_do_saldo_no_app_e_no_site():
    """"se é ROLO o outro tem que ser Metro e não Unidade" (print da Retirada do app, 07/12/2026)."""
    from galint_flask.services.inventory import resolve_item_display_unit_label

    fita = _item(descricao="FITA ISOLANTE SCOTCH 20M", unidade="Rolo", tipo_embalagem_novo="rolo", unidades_por_embalagem=20,
                 product_units=[_unidade("metro", True), _unidade("rolo")])
    assert resolve_item_display_unit_label(fita) == "Metro"
    mangueira = _item(descricao="MANGUEIRA LED 220V BR MORNO ROLO C/100M", unidade="Unidade", tipo_embalagem_novo="rolo",
                      unidades_por_embalagem=100, product_units=[_unidade("unidade", True), _unidade("rolo")])
    assert resolve_item_display_unit_label(mangueira) == "Metro"  # a base velha ainda não corrigida
    cimento = _item(descricao="CIMENTO CPII 50KG", unidade="Saco", tipo_embalagem_novo="saco", unidades_por_embalagem=50,
                    grandeza_referencia=50)
    assert resolve_item_display_unit_label(cimento) == "Quilo"
    alicate = _item(descricao="ALICATE UNIVERSAL 8''", categoria="Ferramentas", unidade="Peça")
    assert resolve_item_display_unit_label(alicate) == "Peça"  # peça continua peça


def test_app_recebe_a_unidade_do_saldo_e_ferramenta_fica_em_unidade(app):
    from galint_flask.services.inventory import inventory_service
    from galint_flask.views import api_mobile

    tinta = db.session.get(Item, TINTA)
    dados = api_mobile._serialize_mobile_stock_item(tinta)
    assert (dados["unidade"], dados["unidade_cadastro"]) == ("Litro", "Litro")
    assert tinta.get_unidade_interna_display() == "L"  # "Total: 36L", não "36un", antes do CORRIGIR
    rejunte = api_mobile._serialize_mobile_stock_item(db.session.get(Item, "REJ"))
    assert rejunte["unidade_cadastro"] == "Quilo"
    cacamba = db.session.get(Item, "0284")
    assert inventory_service.get_material_return_unit_options(item=cacamba)[0]["unit_code"] == "unidade"  # não "litro"
    assert api_mobile._decode_stock_cursor(api_mobile._encode_stock_cursor({"ver": 1, "n": 3})) is None  # celular baixa tudo


def test_corrigir_todos(app):
    from galint_flask.services import embalagens_conferir

    corrigidos = embalagens_conferir.corrigir_todos(por="JEFERSON DOS SANTOS")
    assert [(c["codigo"], c["unidade"]) for c in corrigidos] == [(TINTA, "LITRO")]
    assert float(db.session.get(StockBalance, TINTA).quantity_base) == 36
    with pytest.raises(ValueError, match="Não há unidade"):
        embalagens_conferir.corrigir_todos(por="JEFERSON DOS SANTOS")
