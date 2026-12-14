"""Registrar sem item no formulário conclui a NF que já recebeu itens pelo "+ ADICIONAR" (14/12/2026).

Erro que originou: depois de adicionar os 12 itens da NF 1173642 pelo "+ ADICIONAR", o formulário fica vazio
e o botão "Registrar" dizia "Selecione um item existente ou informe o código do novo item" — tentava lançar
mais um item em vez de fechar a nota. Agora, sem item para lançar e com a nota já tendo itens, "Registrar"
conclui a NF.
"""
import pytest
from flask import Flask, get_flashed_messages
from flask_login import LoginManager

from galint_flask.extensions import db
from galint_flask.models import (
    DocumentoEntradaEstoque,
    DocumentoEntradaEstoqueItem,
    FinanceSupplier,
    Item,
)
from galint_flask.views.nf import blueprint
from galint_flask.services.inventory import inventory_service
from galint_flask.services.category_catalog import category_catalog_service


class _AdminUser:
    is_authenticated = True
    is_active = True
    is_anonymous = False
    is_admin = True
    id = "admin"
    nome = "Administrador de teste"

    def get_id(self):
        return "admin"


@pytest.fixture
def nf_client():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        FEATURE_NOTAS_ENABLED=True,
    )
    manager = LoginManager()
    manager.init_app(app)

    @manager.user_loader
    def load_user(user_id):
        return _AdminUser() if user_id == "admin" else None

    app.register_blueprint(blueprint)
    with app.app_context():
        db.init_app(app)
        db.metadata.create_all(
            bind=db.engine,
            tables=[
                Item.__table__,
                DocumentoEntradaEstoque.__table__,
                DocumentoEntradaEstoqueItem.__table__,
                FinanceSupplier.__table__,
            ],
        )
        yield app.test_client()
        db.session.remove()


def _login(client):
    with client.session_transaction() as session:
        session["_user_id"] = "admin"
        session["_fresh"] = True


def test_registrar_sem_item_conclui_nf_com_itens(nf_client, monkeypatch):
    _login(nf_client)
    monkeypatch.setattr(category_catalog_service, "resolve_name", lambda *a, **k: "Material Elétrico")
    # A NF 1173642 já tem itens (adicionados pelo "+ ADICIONAR").
    monkeypatch.setattr(
        inventory_service,
        "get_nota_fiscal",
        lambda numero: {"numero_documento": numero, "itens": [{"codigo": "X"}, {"codigo": "Y"}]},
    )

    response = nf_client.post(
        "/nf/",
        data={"doc_mode": "nf", "nota_fiscal": "1173642", "quantidade": "1"},
    )

    assert response.status_code == 302  # concluiu e redirecionou, sem erro de validação
    with nf_client.session_transaction() as session:
        flashes = session.get("_flashes") or []
    assert any("concluída com 2 itens" in msg for _, msg in flashes)


def test_registrar_sem_item_em_nf_vazia_ainda_pede_item(nf_client, monkeypatch):
    """NF ainda sem itens: o "Registrar" vazio continua pedindo um item (não conclui à toa)."""
    _login(nf_client)
    monkeypatch.setattr(category_catalog_service, "resolve_name", lambda *a, **k: "Material Elétrico")
    monkeypatch.setattr(inventory_service, "get_nota_fiscal", lambda numero: None)

    response = nf_client.post(
        "/nf/",
        data={"doc_mode": "nf", "nota_fiscal": "999999", "quantidade": "1"},
    )

    assert response.status_code == 302
    with nf_client.session_transaction() as session:
        flashes = session.get("_flashes") or []
    # Não concluiu à toa: a NF vazia cai nas validações normais (erro), não no caminho de conclusão.
    assert not any("concluída" in msg for _, msg in flashes)
    assert any(cat == "danger" for cat, _ in flashes)
