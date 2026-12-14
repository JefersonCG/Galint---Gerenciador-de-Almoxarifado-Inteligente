"""Edição do item dava 500 por linha "unidade" duplicada em product_units (14/12/2026).

Ao salvar a edição de um item cujo código de barras tinha sido trocado para 7898946493399 (que já tinha,
no banco, a linha base "unidade"), `_sync_packaging_conversion_graph` não achava essa linha na coleção em
memória (órfã da troca de código), dava `append` de uma nova "unidade" e o commit violava
uq_product_units_product_unit_code (psycopg2.errors.UniqueViolation) → "Erro do Servidor Interno".

Aqui garantimos que a sincronização reaproveita a linha já gravada no banco em vez de inserir outra:
- cenário órfã: a linha "unidade" existe no banco mas não está na coleção carregada;
- idempotência: salvar duas vezes seguidas não duplica a base nem a embalagem.
"""
import pytest
from flask import Flask
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError, IntegrityError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, ProductUnit

COD = "7898946493399"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="t", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


def _novo_item():
    item = Item(
        codigo_item=COD,
        descricao="PARAFUSO SEXTAVADO",
        unidade="Unidade",
        categoria="Material/Uso geral",
        setor="ALMOXARIFADO",
        tipo_embalagem_novo="caixa",
        unidades_por_embalagem=12,
    )
    db.session.add(item)
    db.session.commit()
    return item


def _quantas(unit_code):
    return ProductUnit.query.filter(
        ProductUnit.product_id == COD, db.func.lower(ProductUnit.unit_code) == unit_code
    ).count()


def test_base_orfa_no_banco_e_reaproveitada_sem_duplicar(app):
    """A linha base "unidade" já gravada (fora da coleção em memória) é reusada, não inserida de novo."""
    from galint_flask.services.inventory import _sync_packaging_conversion_graph

    with app.app_context():
        item = _novo_item()
        # A coleção carrega vazia e fica em cache (como quando o item é lido fresco após a troca de código).
        assert list(item.product_units) == []
        # Linha "unidade" gravada à revelia do ORM, na mesma transação (órfã da troca de código de barras).
        db.session.execute(
            text(
                "INSERT INTO product_units (product_id, unit_code, unit_label, dimension, is_base, active) "
                "VALUES (:p, 'unidade', 'Unidade', 'unit', 1, 1)"
            ),
            {"p": COD},
        )

        _sync_packaging_conversion_graph(item)
        db.session.commit()  # antes da correção: IntegrityError aqui

        assert _quantas("unidade") == 1
        assert _quantas("caixa") == 1


def test_salvar_duas_vezes_nao_duplica(app):
    """Idempotência: sincronizar o grafo de unidades repetidas vezes não cria bases/embalagens duplicadas."""
    from galint_flask.services.inventory import _sync_packaging_conversion_graph

    with app.app_context():
        item = _novo_item()
        _sync_packaging_conversion_graph(item)
        db.session.commit()
        _sync_packaging_conversion_graph(item)
        db.session.commit()

        assert _quantas("unidade") == 1
        assert _quantas("caixa") == 1
