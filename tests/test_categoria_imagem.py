"""Relatório da categoria em imagem, com as fotos (pedido do usuário em 23/12/2026).

"ao clicar em imagem, quero que esse relatório tenha as fotos dos itens. Estilo a imagem das de retirada sem muito
colorido, algo mais formal e objetivo.. isso para todas as categorias." O botão "Imagem" segue pedindo
relatorio?como=imagem; a rota manda para a página com as páginas em imagem, 20 itens com foto por página.
"""
from io import BytesIO

from PIL import Image

from galint_flask.extensions import db
from galint_flask.models import Item
from galint_flask.services import cartao_categoria
from galint_flask.views import inventory
from tests.test_nf_leitura_flow import client  # noqa: F401 (fixture)

CATEGORIA = "Material Elétrico"


def _mais_itens(quantos):
    for n in range(quantos):
        db.session.add(Item(codigo_item=f"T{n:03d}", descricao=f"ITEM DE TESTE {n:03d}", unidade="Unidade", categoria=CATEGORIA,
                            setor="ALMOXARIFADO", localizacao="None" if n == 0 else f"PRATELEIRA {n}"))
    db.session.commit()
    inventory._ITENS_DA_IMAGEM.clear()


def test_botao_imagem_abre_a_pagina_com_as_fotos(client):
    resposta = client.get(f"/itens/categoria/{CATEGORIA}/relatorio?format=pdf&como=imagem")
    assert resposta.status_code == 302
    assert "/itens/categoria/" in resposta.headers["Location"] and resposta.headers["Location"].endswith("/imagem")


def test_categoria_grande_vira_varias_paginas(client):
    _mais_itens(43)  # + DISJUNTOR e FITA da fixture = 45 itens = 3 páginas
    html = client.get(f"/itens/categoria/{CATEGORIA}/imagem").get_data(as_text=True)
    assert html.count("data-src=") == 3
    assert "COMPARTILHAR WHATSAPP" in html and "BAIXAR" in html
    assert "-1de3.png" in html and "-3de3.png" in html

    pagina = client.get(f"/itens/categoria/{CATEGORIA}/imagem/3.png")
    assert pagina.status_code == 200 and pagina.mimetype == "image/png"
    with Image.open(BytesIO(pagina.data)) as imagem:
        assert imagem.width == cartao_categoria.LARGURA
    primeira = Image.open(BytesIO(client.get(f"/itens/categoria/{CATEGORIA}/imagem/1.png").data))
    ultima = Image.open(BytesIO(pagina.data))
    assert primeira.height > ultima.height  # a última tem só 5 itens


def test_categoria_sem_itens_volta_para_a_lista(client):
    assert client.get("/itens/categoria/NAO EXISTE/imagem").status_code == 302
    assert client.get("/itens/categoria/NAO EXISTE/imagem/1.png").status_code == 404


def test_saldo_no_minimo_e_local_vazio():
    assert cartao_categoria.paginas(0) == 1 and cartao_categoria.paginas(20) == 1 and cartao_categoria.paginas(21) == 2
    assert cartao_categoria._no_minimo({"saldo": -15, "estoque_minimo": 0})
    assert cartao_categoria._no_minimo({"saldo": 1, "estoque_minimo": 1})
    assert not cartao_categoria._no_minimo({"saldo": 0, "estoque_minimo": 0})
    assert not cartao_categoria._no_minimo({"saldo": 20, "estoque_minimo": 1})
    assert cartao_categoria._texto_minimo(0) == "" and cartao_categoria._texto_minimo(None) == ""
    assert cartao_categoria._texto_minimo(16) == "16"
    png = cartao_categoria.desenhar_pagina("TESTE", [{"codigo": "1", "descricao": "X", "saldo": 1, "localizacao": "None"}],
                                           pagina=9, empresa=[], gerado_em="23/12/2026 ÀS 12:00")
    assert Image.open(BytesIO(png)).width == cartao_categoria.LARGURA  # página além da última vira a última
