"""Pedido de compra (Projeção) salvo no computador ou mandado pelo WhatsApp (03/12/2026).

Pedido do usuário: "preciso que ao clicar me dê 2 opções: salvar no computador e mandar direto para WhatsApp. Outra
coisa, quero que o nome do arquivo fique assim em maiúsculo: MATERIAIS COMPRA-dd.mm.aa". O navegador não anexa .xlsx no
WhatsApp; vai o link da planilha pelo endereço publicado, que abre sem login e some em 7 dias.
"""
import os
import time
from datetime import datetime
from io import BytesIO

import pytest
from flask import Flask
from flask_login import LoginManager

from galint_flask.services import planilha_compartilhada
from galint_flask.views import inventory

CONTEUDO = b"PK\x03\x04planilha-de-teste"


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(SECRET_KEY="planilha", LOGIN_DISABLED=True)
    acesso = LoginManager()  # só deste teste (o do sistema fica como está)
    acesso.init_app(app)
    acesso.user_loader(lambda matricula: None)
    app.register_blueprint(inventory.blueprint)
    monkeypatch.setattr(inventory, "_require_admin", lambda: None)
    monkeypatch.setattr(inventory.purchase_projection_service, "build_workbook", lambda report, requested_by=None: BytesIO(CONTEUDO))
    return app


def _carrinho(monkeypatch, quantos: int):
    relatorio = {"cart": {"selected_count": quantos, "requested_value_total": 19642.21}}
    monkeypatch.setattr(inventory, "_sync_purchase_projection_report", lambda filtros, form, flash_feedback=False: (relatorio, None))


def test_file_name_is_uppercase_with_short_date():
    assert planilha_compartilhada.nome_da_compra(datetime(2026, 12, 3, 11, 28)) == "MATERIAIS COMPRA-03.12.26"


def test_save_on_the_computer_downloads_with_the_new_name(app, monkeypatch):
    _carrinho(monkeypatch, 23)
    resposta = app.test_client().post("/itens/projecao-compras/export.xlsx", data={"status": "all"})
    assert resposta.status_code == 200 and resposta.data == CONTEUDO
    assert 'filename="MATERIAIS COMPRA-' in resposta.headers["Content-Disposition"]
    assert resposta.headers["Content-Disposition"].endswith('.xlsx"')


def test_whatsapp_returns_the_public_link_and_the_link_downloads_without_login(app, monkeypatch):
    monkeypatch.setenv("GALINT_PUBLIC_URL", "https://galint-almoxarifado.com.br")
    _carrinho(monkeypatch, 23)
    cliente = app.test_client()
    resposta = cliente.post("/itens/projecao-compras/export.xlsx", data={"status": "all", "destino": "whatsapp"})
    assert resposta.status_code == 200, resposta.data
    dados = resposta.get_json()
    assert dados["success"] and dados["itens"] == 23 and dados["total"] == pytest.approx(19642.21)
    assert dados["nome"].startswith("MATERIAIS COMPRA-")
    assert dados["url"].startswith("https://galint-almoxarifado.com.br/itens/compra/") and dados["url"].endswith(".xlsx")

    caminho = dados["url"].removeprefix("https://galint-almoxarifado.com.br")
    baixado = cliente.get(caminho)
    assert baixado.status_code == 200 and baixado.data == CONTEUDO
    assert f'filename="{dados["nome"]}.xlsx"' in baixado.headers["Content-Disposition"]
    assert baixado.headers["X-Robots-Tag"] == "noindex, nofollow"


def test_whatsapp_with_empty_cart_explains_in_json(app, monkeypatch):
    _carrinho(monkeypatch, 0)
    resposta = app.test_client().post("/itens/projecao-compras/export.xlsx", data={"destino": "whatsapp"})
    assert resposta.status_code == 400 and not resposta.get_json()["success"]


def test_unknown_malformed_or_expired_link_is_404(app):
    cliente = app.test_client()
    assert cliente.get("/itens/compra/" + "0" * 32 + ".xlsx").status_code == 404
    assert cliente.get("/itens/compra/..%2F..%2Fsegredo.xlsx").status_code == 404
    with app.app_context():
        token = planilha_compartilhada.guardar(CONTEUDO, "MATERIAIS COMPRA-01.12.26")
        arquivo = planilha_compartilhada.abrir(token)[0]
        oito_dias = time.time() - 8 * 24 * 3600
        os.utime(arquivo, (oito_dias, oito_dias))
        assert planilha_compartilhada.abrir(token) is None
        planilha_compartilhada.guardar(CONTEUDO, "MATERIAIS COMPRA-03.12.26")  # a limpeza apaga a vencida
        assert not arquivo.exists()
    assert cliente.get(f"/itens/compra/{token}.xlsx").status_code == 404


def test_link_without_public_address_uses_the_address_of_the_request(app, monkeypatch):
    monkeypatch.delenv("GALINT_PUBLIC_URL", raising=False)
    with app.test_request_context("/", base_url="http://10.0.0.245:5000"):
        assert planilha_compartilhada.endereco("/itens/compra/x.xlsx") == "http://10.0.0.245:5000/itens/compra/x.xlsx"
