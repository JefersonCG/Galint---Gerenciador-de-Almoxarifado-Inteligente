"""Relatório da categoria em imagem, com as fotos (pedido do usuário em 23/12/2026).

"ao clicar em imagem, quero que esse relatório tenha as fotos dos itens. Estilo a imagem das de retirada sem muito
colorido, algo mais formal e objetivo.. isso para todas as categorias." O botão "Imagem" segue pedindo
relatorio?como=imagem; a rota manda para a página com as páginas em imagem, 20 itens com foto por página.
"""
from io import BytesIO

from PIL import Image

from datetime import date

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem, Item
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


CHAVE = "33261236223972000192550010001879321011876472"


def test_cada_item_leva_as_nfs_e_a_chave_de_acesso(client):
    """23/12/2026, com o print da primeira versão: "coloque numero das NF e chave de acesso!!!" (como nos cartões de
    retirada). A chave é a da NF mais nova que tem chave; NF repetida aparece uma vez só."""
    for numero, dia, chave in (("187932", date(2026, 12, 10), CHAVE), ("NOTA INTERNA", date(2026, 12, 17), None),
                               ("187932", date(2026, 12, 11), CHAVE)):
        documento = DocumentoEntradaEstoque(tipo_documento="nf", numero_documento=numero, data_emissao=dia,
                                            data_recebimento=dia, chave_acesso=chave)
        db.session.add(documento)
        db.session.flush()
        db.session.add(DocumentoEntradaEstoqueItem(documento_id=documento.id_documento, codigo_item="FITA001",
                                                   quantidade=1, unidade_quantidade="Unidade"))
    db.session.commit()
    inventory._ITENS_DA_IMAGEM.clear()

    itens = {item["codigo"]: item for item in inventory._itens_da_categoria_para_imagem(CATEGORIA)}

    assert itens["FITA001"]["nfs"] == ["NOTA INTERNA", "187932"]
    assert itens["FITA001"]["chave_acesso"] == CHAVE
    assert itens["7891234567895"]["nfs"] == [] and itens["7891234567895"]["chave_acesso"] is None
    assert client.get(f"/itens/categoria/{CATEGORIA}/imagem/1.png").status_code == 200


def test_item_com_nf_fica_mais_alto_e_sem_nf_nao_muda():
    sem = cartao_categoria._desenhar_item({"codigo": "1", "descricao": "X", "saldo": 1}, 486)
    com = cartao_categoria._desenhar_item({"codigo": "1", "descricao": "X", "saldo": 1, "nfs": ["187932"],
                                           "chave_acesso": CHAVE}, 486)
    assert com.height > sem.height
    assert sem.height == cartao_categoria.ALTURA_ITEM - 2 * cartao_categoria.RESPIRO
    assert cartao_categoria._texto_nfs({"nfs": ["187932"]}) == "NF: 187932"
    assert cartao_categoria._texto_nfs({"nfs": ["NOTA INTERNA", "187932"]}) == "NFS: NOTA INTERNA, 187932"
    assert cartao_categoria._texto_nfs({"nfs": []}) == ""
