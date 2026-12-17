"""Retirada em kg/L pelo app (2.11.3, 17/12/2026).

Pedido do usuário: "preciso que o apk me dê a opção de retirar quantos kg precisar de itens que são em kg...
se preciso retirar 1/2 balde de cloro eu digito 5 que é 5kg pois o balde é de 10kg" — e, logo depois, "com
litros tb".

Antes disto a fila do app recusava na própria tela ("dê esta saída no site") e, se a quantidade chegasse mesmo
assim, o servidor recusava com "Materiais em kg/L no fluxo comum só podem sair por embalagem completa", porque
a rota do app só sabia marcar cm/m como fracionado. Estes testes provam:

- a unidade pedida pelo app é reconhecida (kg, quilo, litro, L) e a quantidade aceita decimal;
- 5 kg de um balde de 10 kg passa pela política quando vai marcado como fracionado;
- a mesma saída SEM a marca continua recusada (contraprova da regra de embalagem completa);
- o razão grava 5 kg na unidade base, não 5 baldes;
- quem manda kg num item que não é de peso/volume recebe recusa com motivo.

SQLite em memória, sem rota e sem create_app (o .env do workspace aponta para a produção).
"""
import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, ProductUnit, ProductUnitConversion
from galint_flask.services.inventory import MovimentoPayload, inventory_service
from galint_flask.views.api_mobile import (
    _fracao_direta_payload,
    _nota_fracao_direta,
    _normalize_saida_unit_request,
    _parse_saida_quantity_value,
)

TABLES = [Item.__table__, ProductUnit.__table__, ProductUnitConversion.__table__]
MOBILE_QUEUE = {"reference_type": "api_mobile_retirar_multipla"}

BALDE_CLORO = "789100000001"   # balde de 10 kg, unidade base Quilo
LATA_TINTA = "789100000002"    # lata de 3,6 L, unidade base Litro
PARAFUSO = "789100000003"      # item em unidade, sem peso nem volume


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        db.metadata.create_all(bind=db.engine, tables=TABLES)
        db.session.add_all([
            Item(codigo_item=BALDE_CLORO, descricao="CLORO GRANULADO", categoria="Materiais de Limpeza",
                 unidade="Quilo", setor="Estoque", tipo_embalagem_novo="balde", unidades_por_embalagem=10,
                 grandeza_referencia=10),
            ProductUnit(product_id=BALDE_CLORO, unit_code="kg", unit_label="Quilo", dimension="mass",
                        is_base=True, active=True),
            Item(codigo_item=LATA_TINTA, descricao="TINTA ACRILICA BRANCA", categoria="Pintura",
                 unidade="Litro", setor="Estoque", tipo_embalagem_novo="lata", unidades_por_embalagem=1,
                 litros_por_embalagem=3.6),
            ProductUnit(product_id=LATA_TINTA, unit_code="litro", unit_label="Litro", dimension="volume",
                        is_base=True, active=True),
            Item(codigo_item=PARAFUSO, descricao="PARAFUSO 3/8", categoria="Ferragens",
                 unidade="Unidade", setor="Estoque"),
        ])
        db.session.commit()
        yield app
        db.session.remove()
        db.metadata.drop_all(bind=db.engine, tables=TABLES)


def _payload_fracionado(codigo, quantidade, unidade):
    fracao = _fracao_direta_payload(unidade, quantidade)
    return MovimentoPayload(
        codigo=codigo,
        quantidade=float(quantidade),
        quantidade_retirada_em_quilos=fracao.get("quantidade_retirada_em_quilos"),
        quantidade_retirada_em_litros=fracao.get("quantidade_retirada_em_litros"),
        em_embalagens=False,
        modo_fracionado=True,
        canal_saida="fracionado",
    )


# ---------- o que o app manda ----------

@pytest.mark.parametrize("enviado,esperado", [
    ("kg", "kg"),
    ("KG", "kg"),
    ("quilo", "kg"),
    ("Quilos", "kg"),
    ("litro", "litro"),
    ("L", "litro"),
    ("Litros", "litro"),
    ("m", "m"),
    ("cm", "cm"),
    ("unidade", ""),
    ("", ""),
    (None, ""),
])
def test_unidade_pedida_pelo_app(enviado, esperado):
    assert _normalize_saida_unit_request(enviado) == esperado


def test_meio_balde_aceita_cinco_quilos(app):
    item = db.session.get(Item, BALDE_CLORO)
    assert _parse_saida_quantity_value(item, 5, requested_unit="kg") == (5.0, "kg")


def test_quilo_aceita_decimal(app):
    item = db.session.get(Item, BALDE_CLORO)
    assert _parse_saida_quantity_value(item, "2.5", requested_unit="kg") == (2.5, "kg")


def test_litro_aceita_decimal(app):
    item = db.session.get(Item, LATA_TINTA)
    assert _parse_saida_quantity_value(item, 1.8, requested_unit="litro") == (1.8, "litro")


def test_quantidade_zerada_ou_negativa_em_kg_e_recusada(app):
    item = db.session.get(Item, BALDE_CLORO)
    for valor in (0, -1, "abc", None):
        with pytest.raises(ValueError):
            _parse_saida_quantity_value(item, valor, requested_unit="kg")


def test_marca_do_fracionado_separa_quilo_de_litro():
    assert _fracao_direta_payload("kg", 5) == {
        "usou_fracao": True, "quantidade_retirada_em_quilos": 5.0, "quantidade_retirada_em_litros": None,
    }
    assert _fracao_direta_payload("litro", 1.8) == {
        "usou_fracao": True, "quantidade_retirada_em_quilos": None, "quantidade_retirada_em_litros": 1.8,
    }
    assert _fracao_direta_payload("m", 2) == {}


def test_observacao_diz_o_que_saiu():
    assert _nota_fracao_direta(None, quantidade=5, unidade="kg") == "RETIRADA FRACIONADA: 5 KG"
    assert _nota_fracao_direta("PISCINA", quantidade=1.8, unidade="litro") == "PISCINA | RETIRADA FRACIONADA: 1.8 L"


# ---------- o que o servidor faz com isso ----------

def test_cinco_quilos_do_balde_de_dez_passam_na_politica(app):
    item = db.session.get(Item, BALDE_CLORO)
    inventory_service.validate_exit_payload_policy(item, _payload_fracionado(BALDE_CLORO, 5, "kg"))


def test_mesmos_cinco_quilos_sem_a_marca_continuam_recusados(app):
    """Contraprova: é por isso que a marca precisa ir junto."""
    item = db.session.get(Item, BALDE_CLORO)
    payload = MovimentoPayload(codigo=BALDE_CLORO, quantidade=5.0, em_embalagens=None, canal_saida="materiais")
    with pytest.raises(ValueError, match="embalagem completa"):
        inventory_service.validate_exit_payload_policy(item, payload)


def test_um_litro_e_oitocentos_da_lata_passam_na_politica(app):
    item = db.session.get(Item, LATA_TINTA)
    inventory_service.validate_exit_payload_policy(item, _payload_fracionado(LATA_TINTA, 1.8, "litro"))


def test_cinco_quilos_entram_no_razao_como_quilos(app):
    item = db.session.get(Item, BALDE_CLORO)
    quantidade, unidade = inventory_service._resolve_ledger_input_for_mirror(
        item, _payload_fracionado(BALDE_CLORO, 5, "kg"), metadata=MOBILE_QUEUE,
    )
    assert (quantidade, unidade) == (5.0, "kg")


def test_item_em_unidade_recusa_saida_em_kg_dizendo_o_motivo(app):
    item = db.session.get(Item, PARAFUSO)
    with pytest.raises(ValueError, match="régua de fracionado"):
        inventory_service.validate_exit_payload_policy(item, _payload_fracionado(PARAFUSO, 5, "kg"))
