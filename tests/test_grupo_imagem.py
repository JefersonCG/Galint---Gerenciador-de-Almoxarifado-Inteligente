"""Imagem (logo) por setor no cabeçalho do grupo da Equipe (13/12/2026).

Pedido do usuário: "no grupo de terceirizados da KLES quero colocar uma imagem da empresa direto da internet, igual ao
que temos para itens". Sem nada novo no banco: a imagem é um arquivo por setor em static/uploads/grupos. Aqui cobrimos o
slug, salvar por arquivo, resolver o caminho, remover, o download por URL (com requests fingido) e o bloqueio de host
privado (SSRF), sem rede de verdade e sem banco.
"""
from io import BytesIO

import pytest
from flask import Flask
from PIL import Image
from werkzeug.datastructures import FileStorage

from galint_flask.services import grupo_imagem


def _png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (120, 80), (10, 120, 220)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__, root_path=str(tmp_path))
    with app.app_context():
        yield app


def test_slug():
    assert grupo_imagem._slug("TERCERIZADOS - KLES") == "tercerizados-kles"
    assert grupo_imagem._slug("SERVIÇOS GERAIS") == "servicos-gerais"
    assert grupo_imagem._slug("   ") == ""


def test_salvar_de_arquivo_resolver_e_remover(app):
    assert grupo_imagem.caminho_relativo("TERCERIZADOS - KLES") is None
    arquivo = FileStorage(stream=BytesIO(_png()), filename="kles.png")
    rel = grupo_imagem.salvar_de_arquivo("TERCERIZADOS - KLES", arquivo)
    assert rel == "uploads/grupos/tercerizados-kles.webp"
    salvo = grupo_imagem.caminho_relativo("TERCERIZADOS - KLES")
    assert salvo == rel
    assert (grupo_imagem._pasta() / "tercerizados-kles.webp").is_file()
    assert grupo_imagem.remover("TERCERIZADOS - KLES") is True
    assert grupo_imagem.caminho_relativo("TERCERIZADOS - KLES") is None


def test_salvar_de_url_ok(app, monkeypatch):
    class FakeResp:
        status_code = 200
        headers = {"Content-Type": "image/png"}

        def iter_content(self, chunk_size=8192):
            yield _png()

    monkeypatch.setattr(grupo_imagem.ItemFotoService, "_ensure_url_safe", staticmethod(lambda url: None))
    monkeypatch.setattr(grupo_imagem.requests, "get", lambda *a, **k: FakeResp())
    rel = grupo_imagem.salvar_de_url("ZELADOR", "https://exemplo.com/logo.png")
    assert rel == "uploads/grupos/zelador.webp"
    assert grupo_imagem.caminho_relativo("ZELADOR") == rel


def test_url_de_host_privado_bloqueada(app):
    with pytest.raises(ValueError):
        grupo_imagem.salvar_de_url("ZELADOR", "http://127.0.0.1/logo.png")


def test_setor_vazio_nao_salva(app):
    assert grupo_imagem.caminho_relativo("") is None
    assert grupo_imagem.remover("") is False
    with pytest.raises(ValueError):
        grupo_imagem.salvar_de_arquivo("", FileStorage(stream=BytesIO(_png()), filename="x.png"))
