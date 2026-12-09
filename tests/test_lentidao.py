"""Registro das requisições lentas (09/12/2026): "o galint está muito lento para acessar as paginas mesmo sendo o
localhost. verifica o que está ocorrendo com os carregamentos das paginas"."""
import json
import time

from flask import Flask

from galint_flask.services import lentidao


def _app(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path))

    @app.get("/lenta")
    def lenta():
        time.sleep(0.05)
        return "ok"

    @app.get("/rapida")
    def rapida():
        return "ok"

    lentidao.registrar(app)
    return app


def test_so_a_requisicao_lenta_vai_para_o_registro(tmp_path, monkeypatch):
    monkeypatch.setattr(lentidao, "LIMITE_SEGUNDOS", 0.04)
    client = _app(tmp_path).test_client()
    assert client.get("/rapida").status_code == 200
    assert client.get("/lenta?busca=segredo").status_code == 200
    linhas = (tmp_path / "logs" / "lentas.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1
    linha = json.loads(linhas[0])
    assert linha["caminho"] == "/lenta" and linha["metodo"] == "GET" and linha["status"] == "200"
    assert linha["segundos"] >= 0.04 and linha["juntas"] == 1 and linha["threads"] >= 1
    assert "segredo" not in linhas[0]  # a query (o que foi buscado) não vai


def test_registro_grande_vira_ponto_1_e_erro_ao_gravar_nao_derruba(tmp_path, monkeypatch):
    monkeypatch.setattr(lentidao, "LIMITE_SEGUNDOS", 0)
    monkeypatch.setattr(lentidao, "MAXIMO_BYTES", 10)
    client = _app(tmp_path).test_client()
    client.get("/rapida")
    client.get("/rapida")
    assert (tmp_path / "logs" / "lentas.jsonl.1").is_file()
    assert len((tmp_path / "logs" / "lentas.jsonl").read_text(encoding="utf-8").splitlines()) == 1

    (tmp_path / "logs" / "lentas.jsonl").unlink()
    (tmp_path / "logs" / "lentas.jsonl").mkdir()  # gravar falha: a página continua
    assert client.get("/rapida").status_code == 200
