"""Relatório em imagem (17/12/2026).

Pedido do usuário: "quero que todos gerem relatórios em imagem tb...", com o print da tela de categoria, em
que só havia "Relatório PDF" e o Salvar como do Chrome. PDF no celular dá trabalho — abre em outro aplicativo
e não entra na conversa; a imagem vai direto.

Em vez de mexer numa a uma nas dezenas de telas que geram PDF, a troca acontece na saída: qualquer página que
devolva PDF aceita `?como=imagem` e entrega o mesmo relatório em PNG. Estes testes provam a conversão, o
gancho e — o mais importante — que o PDF de sempre continua saindo quando ninguém pede imagem ou quando a
conversão falha.
"""
import io

import pytest
from flask import Flask, Response, send_file

from galint_flask import _register_relatorio_em_imagem
from galint_flask.services import relatorio_imagem


def _pdf_de_teste(paginas: int = 2) -> bytes:
    reportlab = pytest.importorskip("reportlab")  # noqa: F841
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    folha = canvas.Canvas(buffer, pagesize=A4)
    for numero in range(paginas):
        folha.setFont("Helvetica-Bold", 18)
        folha.drawString(60, 760, f"MATERIAIS DE LIMPEZA - PAGINA {numero + 1}")
        folha.setFont("Helvetica", 11)
        for linha in range(20):
            folha.drawString(60, 720 - linha * 20, f"SACO LIXO 300 LITROS   112 pacotes   R$ {linha + 1},00")
        folha.showPage()
    folha.save()
    return buffer.getvalue()


def _app() -> Flask:
    app = Flask(__name__)

    @app.get("/relatorio")
    def relatorio():
        return Response(
            _pdf_de_teste(),
            mimetype="application/pdf",
            headers={"Content-Disposition": 'inline; filename="relatorio_categoria.pdf"'},
        )

    @app.get("/relatorio-arquivo")
    def relatorio_arquivo():
        return send_file(io.BytesIO(_pdf_de_teste(1)), mimetype="application/pdf", download_name="custodia.pdf")

    @app.get("/pagina")
    def pagina():
        return "<html>ESTOQUE</html>"

    _register_relatorio_em_imagem(app)
    return app


# ---------------------------------------------------------------- a conversão


def test_pdf_de_duas_paginas_vira_uma_imagem_so():
    from PIL import Image

    png = relatorio_imagem.pdf_para_png(_pdf_de_teste(2))
    imagem = Image.open(io.BytesIO(png))
    uma_pagina = Image.open(io.BytesIO(relatorio_imagem.pdf_para_png(_pdf_de_teste(1))))

    assert imagem.format == "PNG"
    assert imagem.height > uma_pagina.height * 1.8, "a segunda página não entrou na imagem"
    assert imagem.width <= relatorio_imagem.LARGURA_MAXIMA


def test_relatorio_vazio_diz_o_motivo():
    with pytest.raises(ValueError) as erro:
        relatorio_imagem.pdf_para_png(b"")
    assert str(erro.value) == str(erro.value).upper()


def test_o_nome_do_arquivo_vira_png():
    assert relatorio_imagem.nome_da_imagem("relatorio_categoria_Materiais_de_Limpeza.pdf") == \
        "relatorio_categoria_Materiais_de_Limpeza.png"
    assert relatorio_imagem.nome_da_imagem(None) == "relatorio.png"


# ---------------------------------------------------------------- o gancho nas telas


def test_a_mesma_tela_entrega_imagem_quando_pedem():
    cliente = _app().test_client()

    resposta = cliente.get("/relatorio?como=imagem")

    assert resposta.status_code == 200
    assert resposta.mimetype == "image/png"
    assert resposta.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert "relatorio_categoria.png" in resposta.headers["Content-Disposition"]
    assert int(resposta.headers["Content-Length"]) == len(resposta.data)


def test_sem_pedir_continua_vindo_o_pdf_de_sempre():
    cliente = _app().test_client()

    resposta = cliente.get("/relatorio")

    assert resposta.mimetype == "application/pdf"
    assert resposta.data[:4] == b"%PDF"


def test_relatorio_enviado_como_arquivo_tambem_vira_imagem():
    """send_file entrega a resposta em modo de repasse direto; sem desligar isso, a conversão quebrava."""
    cliente = _app().test_client()

    resposta = cliente.get("/relatorio-arquivo?como=imagem")

    assert resposta.mimetype == "image/png"
    assert "custodia.png" in resposta.headers["Content-Disposition"]


def test_pagina_comum_nao_e_tocada():
    cliente = _app().test_client()

    resposta = cliente.get("/pagina?como=imagem")

    assert resposta.mimetype == "text/html"
    assert b"ESTOQUE" in resposta.data


def test_falha_na_conversao_devolve_o_pdf_em_vez_de_quebrar_a_tela(monkeypatch):
    """Imagem é um atalho: se o servidor não puder converter, o relatório tem de sair assim mesmo."""
    def explode(dados):
        raise relatorio_imagem.ImagemIndisponivel("sem pypdfium2")

    monkeypatch.setattr(relatorio_imagem, "pdf_para_png", explode)
    cliente = _app().test_client()

    resposta = cliente.get("/relatorio?como=imagem")

    assert resposta.status_code == 200
    assert resposta.mimetype == "application/pdf"
    assert resposta.data[:4] == b"%PDF"
