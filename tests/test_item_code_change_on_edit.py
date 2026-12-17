"""Troca do código de barras na edição do item (24/11/2026).

Pedido do usuário: "quero poder reeditar o código de barras, foi errado". A tela de edição ganhou
Editar / Gerar / Aplicar (só administrador) e o POST /itens/<codigo>/editar, quando o código do
formulário muda, chama primeiro a troca auditada (change_item_code_admin, a mesma da página de ajuste
administrativo extinta) e salva o resto já no código novo. O serviço é simulado; a rota é a real.
"""
import pytest
from flask import Flask
from flask_login import LoginManager

from galint_flask.services.inventory import inventory_service
from galint_flask.views import inventory, nf

ANTIGO = "7891040104086"
NOVO = "2000000000015"


class _User:
    is_authenticated = True
    is_active = True
    is_anonymous = False

    def __init__(self, *, admin: bool):
        self.is_admin = admin
        self.id = "9001" if admin else "1002"
        self.nome = "ADMINISTRADOR" if admin else "SUPERVISOR"
        self.is_supervisor = not admin
        self.role = "admin" if admin else "supervisor"

    def get_id(self):
        return self.id


def _make_client(monkeypatch, *, admin=True, change_error=None, update_ok=False, pre_cadastro=False):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="item-code-change", TESTING=True)
    manager = LoginManager(app)
    user = _User(admin=admin)
    manager.request_loader(lambda request: user)
    app.register_blueprint(inventory.blueprint)
    # 17/12/2026: terminar a edição de um pré-cadastrado volta para a aba dos Documentos Fiscais.
    app.register_blueprint(nf.blueprint)
    monkeypatch.setattr(inventory, "_require_admin_or_supervisor", lambda: None)

    calls = {"change": [], "update": [], "finalize": []}
    items = {ANTIGO: {"codigo": ANTIGO, "descricao": "FITA ALTA FUSÃO 10M", "pre_cadastro_pendente": pre_cadastro}}

    def fake_get_item(codigo):
        return items.get(codigo)

    def fake_change(**kwargs):
        calls["change"].append(kwargs)
        if change_error:
            raise ValueError(change_error)
        items[kwargs["novo_codigo"]] = {**items.pop(kwargs["codigo_atual"]), "codigo": kwargs["novo_codigo"]}
        return {"changed": True}

    def fake_update(codigo, payload):
        calls["update"].append(codigo)
        if update_ok:
            return codigo  # salvou: segue para o redirecionamento
        # O resto da edição não interessa aqui: registra o código e para.
        raise ValueError("parou no update")

    def fake_finalize(codigo, usuario_matricula=None):
        calls["finalize"].append(codigo)
        return {}

    monkeypatch.setattr(inventory_service, "get_item", fake_get_item)
    monkeypatch.setattr(inventory_service, "change_item_code_admin", fake_change)
    monkeypatch.setattr(inventory_service, "update_item", fake_update)
    monkeypatch.setattr(inventory.finance_service, "process_pending_document_items_for_item", fake_finalize)
    monkeypatch.setattr(inventory, "_clear_document_runtime_cache", lambda *a, **k: None)
    client = app.test_client()
    client.calls = calls
    return client


def _flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get("_flashes", [])]


def test_admin_changes_code_then_saves_the_rest_on_the_new_code(monkeypatch):
    client = _make_client(monkeypatch)
    response = client.post(f"/itens/{ANTIGO}/editar", data={"codigo": f" {NOVO} ", "descricao": "FITA ALTA FUSÃO 10M"})

    assert len(client.calls["change"]) == 1
    change = client.calls["change"][0]
    assert (change["codigo_atual"], change["novo_codigo"], change["matricula"]) == (ANTIGO, NOVO, "9001")
    assert change["allow_pre_cadastro"] is True
    assert change["audit_context"]["source"] == "inventory.update_item"
    assert client.calls["update"] == [NOVO]
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/itens/{NOVO}/editar")
    assert f"O código já foi trocado de {ANTIGO} para {NOVO}." in _flashes(client)


def test_same_code_does_not_call_the_code_change(monkeypatch):
    client = _make_client(monkeypatch)
    client.post(f"/itens/{ANTIGO}/editar", data={"codigo": ANTIGO, "descricao": "FITA ALTA FUSÃO 10M"})

    assert client.calls["change"] == []
    assert client.calls["update"] == [ANTIGO]


def test_code_already_registered_goes_back_to_the_old_code(monkeypatch):
    client = _make_client(monkeypatch, change_error="Código já cadastrado")
    response = client.post(f"/itens/{ANTIGO}/editar", data={"codigo": NOVO, "descricao": "X"})

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/itens/{ANTIGO}/editar")
    assert client.calls["update"] == []
    assert "Código já cadastrado" in _flashes(client)


def test_aplicar_codigo_mantem_a_edicao_aberta_no_codigo_novo(monkeypatch):
    """14/12/2026: "Aplicar" o código novo de um pré-cadastrado não pode fechar a edição nem finalizar o
    pré-cadastro — volta para a própria edição no código novo, com o contexto de pré-cadastro preservado."""
    client = _make_client(monkeypatch, update_ok=True, pre_cadastro=True)
    response = client.post(
        f"/itens/{ANTIGO}/editar",
        data={
            "codigo": NOVO,
            "descricao": "FITA ALTA FUSÃO 10M",
            "finalizar_pre_cadastro": "1",
            "return_to": "pre_registered",
            "pre_registered_document_number": "187932",
            "aplicar_codigo": "1",
        },
    )

    assert client.calls["update"] == [NOVO]
    assert client.calls["finalize"] == []  # NÃO finalizou o pré-cadastro
    assert response.status_code == 302
    location = response.headers["Location"]
    assert f"/itens/{NOVO}/editar" in location
    assert "return_to=pre_registered" in location
    assert "pre_registered_document_number=187932" in location


def test_salvar_de_pre_cadastro_finaliza_e_volta_para_a_lista(monkeypatch):
    """Sem "Aplicar", o Salvar de um pré-cadastrado finaliza (incorpora) e volta para a lista/modal."""
    client = _make_client(monkeypatch, update_ok=True, pre_cadastro=True)
    response = client.post(
        f"/itens/{ANTIGO}/editar",
        data={
            "codigo": ANTIGO,  # sem troca de código
            "descricao": "FITA ALTA FUSÃO 10M",
            "finalizar_pre_cadastro": "1",
            "return_to": "pre_registered",
            "pre_registered_document_number": "187932",
        },
    )

    assert client.calls["finalize"] == [ANTIGO]  # finalizou o pré-cadastro
    assert response.status_code == 302
    # 17/12/2026: volta para a aba Pré-cadastrados dos Documentos Fiscais, no mesmo documento.
    assert response.headers["Location"].endswith("/nf/pre-cadastrados?numero=187932")


def test_only_admin_changes_the_code(monkeypatch):
    client = _make_client(monkeypatch, admin=False)
    response = client.post(f"/itens/{ANTIGO}/editar", data={"codigo": NOVO, "descricao": "X"})

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/itens/{ANTIGO}/editar")
    assert client.calls["change"] == []
    assert client.calls["update"] == []
    assert "Só administrador troca o código do item." in _flashes(client)
