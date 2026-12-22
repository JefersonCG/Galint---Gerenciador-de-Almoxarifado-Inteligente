"""Cartão em imagem da saída/retirada e da devolução para o WhatsApp (02/12/2026).

Pedido do usuário: "o sistema geraria uma imagem igual a essa? tanto para retirada e devolução? ... é gerar uma imagem
e não texto"; "coloca até 4 imagem; acima de 4 imagem deixa só o cartão, fica até mais leve". Desde 07/12/2026 todo
item vai com a foto e o nome do colaborador sai sem a matrícula.
"""
from io import BytesIO

import pytest
from flask import Flask
from flask_login import LoginManager
from PIL import Image
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, Usuario
from galint_flask.services import cartao_movimento
from galint_flask.views import api_mobile, movements


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = Flask(__name__, instance_path=str(tmp_path / "instance"), root_path=str(tmp_path))
    app.config.update(SECRET_KEY="cartao", TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    app.register_blueprint(movements.blueprint)
    foto = tmp_path / "static" / "uploads" / "itens" / "p1.jpg"
    foto.parent.mkdir(parents=True)
    Image.new("RGB", (300, 200), (200, 30, 30)).save(foto, "JPEG")
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True),
            Item(codigo_item="P1", descricao="PAPEL TOALHA INTERFOLHAS", setor="ALMOX", categoria="Limpeza", unidade="Unidade",
                 marca="NOBRE", foto_path="uploads/itens/p1.jpg"),
        ])
        db.session.commit()
        manager = LoginManager(app)
        manager.request_loader(lambda request: db.session.get(Usuario, "9001"))
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: db.session.get(Usuario, "9001") if token == "admin" else None)
        yield app
        db.session.remove()


def _saida(n_itens, tipo="saida"):
    itens = [{"codigo": "P1" if i == 0 else "", "descricao": f"ITEM {i}", "quantidade": f"{i + 1} unidades"} for i in range(n_itens)]
    return {"tipo": tipo, "registrado_por": "JEFERSON", "quando": "02/12/2026 às 13:51",
            "grupos": [{"pessoa": "NILTON", "local": "CHURRASQUEIRA 2", "itens": itens}]}


def _imagem(dados):
    return Image.open(BytesIO(cartao_movimento.desenhar(dados))).convert("RGB")


def _vermelhos(imagem, x0, x1, y0, y1):
    return sum(1 for x in range(x0, x1, 6) for y in range(y0, min(y1, imagem.height), 6)
               if imagem.getpixel((x, y))[0] > 180 and imagem.getpixel((x, y))[1] < 80)


def test_every_item_has_its_photo_and_the_big_photo_goes_up_to_four(app):
    """07/12/2026: "coloca as imagens de todos os itens, nessa imagem de retirada e devoluções". A devolução segue o
    desenho de antes; a saída (desenho de 22/12/2026) põe a foto no card do item, em grade."""
    com_foto = _imagem(_saida(1, "devolucao"))
    assert com_foto.format is None and com_foto.width == cartao_movimento.LARGURA
    # a foto vermelha do item P1 está dentro do quadro da foto (à esquerda, logo abaixo do colaborador e do local)
    assert _vermelhos(com_foto, 60, 230, 300, 520) > 10
    saida = _imagem(_saida(1))
    assert _vermelhos(saida, 0, saida.width, 0, saida.height) > 10
    seis = _imagem(_saida(6, "devolucao"))
    assert _vermelhos(seis, 50, 50 + cartao_movimento.FOTO_LISTA, 300, 480) > 10  # 6 itens: a foto continua, menor
    assert cartao_movimento.MAX_FOTOS == 4 and cartao_movimento.FOTO_LISTA < cartao_movimento.FOTO


def test_collaborator_name_never_carries_the_registration_number():
    """07/12/2026: "quando vai mais de 5 itens ela está acrescentando a matrícula na frente do nome do colaborador"."""
    assert cartao_movimento._so_o_nome("LORRAN — 8865734284155") == "LORRAN"
    assert cartao_movimento._so_o_nome('NALDO "KLES" - 0036162537665') == 'NALDO "KLES"'
    assert cartao_movimento._so_o_nome("VICTOR CAUAN (2119407736820)") == "VICTOR CAUAN"
    assert cartao_movimento._so_o_nome("BLOCO 3 - 1003") == "BLOCO 3 - 1003"  # número curto (apartamento) fica


def test_title_color_by_kind(app):
    from galint_flask.services import cartao_saida

    devolucao = _imagem({"tipo": "devolucao", "grupos": [{"pessoa": "NILTON", "itens": [{"descricao": "ESCADA", "quantidade": "1", "ferramenta": True}]}]})
    ferramenta = _imagem({"tipo": "saida", "grupos": [{"pessoa": "NILTON", "itens": [{"descricao": "ESCADA", "quantidade": "1", "ferramenta": True}]}]})
    saida = _imagem(_saida(1))
    assert devolucao.getpixel((5, 5)) == cartao_movimento.CORES["devolucao"]
    # Saída (22/12/2026): cabeçalho branco com o título colorido (verde na saída, âmbar só com ferramentas).
    titulo = (0, 0, saida.width, cartao_saida.px(90))
    assert saida.getpixel((5, 5)) == cartao_saida.BRANCO and ferramenta.getpixel((5, 5)) == cartao_saida.BRANCO
    assert saida.crop(titulo).getcolors(1 << 20) and any(cor == cartao_saida.TEAL for _, cor in saida.crop(titulo).getcolors(1 << 20))
    assert any(cor == cartao_saida.AMBAR for _, cor in ferramenta.crop(titulo).getcolors(1 << 20))
    with pytest.raises(ValueError):
        cartao_movimento.desenhar({"tipo": "saida", "grupos": []})


def test_app_gets_a_link_to_the_png_and_the_site_gets_the_png(app):
    client = app.test_client()
    resposta = client.post("/api/mobile/cartao", json=_saida(2), headers={"Authorization": "Bearer admin"})
    assert resposta.status_code == 200, resposta.get_json()
    url = resposta.get_json()["url"]
    assert url.startswith("/api/mobile/cartao/") and url.endswith(".png")
    imagem = client.get(url)  # sem token: o módulo nativo baixa direto
    assert imagem.status_code == 200 and imagem.mimetype == "image/png" and imagem.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get("/api/mobile/cartao/naoexiste.png").status_code == 404
    assert client.post("/api/mobile/cartao", json={}, headers={"Authorization": "Bearer admin"}).status_code == 400
    assert client.post("/api/mobile/cartao", json=_saida(1)).status_code == 401

    site = client.post("/movimentos/cartao", json=_saida(1))
    assert site.status_code == 200 and site.mimetype == "image/png"


def _verdes(imagem, x0, x1, y0, y1):
    return sum(1 for x in range(x0, x1, 4) for y in range(y0, min(y1, imagem.height), 4)
               if imagem.getpixel((x, y))[1] > 180 and imagem.getpixel((x, y))[0] < 80)


def test_setor_do_colaborador_aparece_no_lugar_do_rotulo(app):
    """09/12/2026: "nas imagens colocar o setor de atuação do colaborador, em letras bem destacadas e negrito ...
    ELETRICISTA RAIMUNDO". O setor vem do cadastro, em maiúsculas; sem cadastro, fica "COLABORADOR"."""
    db.session.add(Usuario(matricula="4050821808442", nome="RAIMUNDO", setor="eletricista"))
    db.session.commit()
    _, setor = cartao_movimento._dados_pessoa({"pessoa": "RAIMUNDO", "matricula": "4050821808442"})
    assert setor == "ELETRICISTA"
    _, setor_sem = cartao_movimento._dados_pessoa({"pessoa": "FULANO DESCONHECIDO"})
    assert setor_sem == ""
    card = _imagem({"tipo": "devolucao", "grupos": [{"pessoa": "RAIMUNDO", "matricula": "4050821808442",
                   "itens": [{"codigo": "P1", "descricao": "CONECTOR WAGO 413", "quantidade": "10 UNIDADES"}]}]})
    assert card.width == cartao_movimento.LARGURA and card.getpixel((5, 5)) == cartao_movimento.CORES["devolucao"]


def test_lista_de_custodia_em_imagem(app):
    """09/12/2026: "criar um botão na aba custódia diária para gerar uma lista em imagem". Título próprio, cor da
    saída, item com a foto e a linha "detalhe" (DIÁRIA/PERMANENTE · N DIAS)."""
    dados = {"tipo": "lista", "titulo": "FERRAMENTAS EM POSSE", "registrado_por": "JEFERSON",
             "grupos": [{"matricula": "9001", "pessoa": "ADMINISTRADOR",
                         "itens": [{"codigo": "P1", "descricao": "PAPEL TOALHA", "quantidade": "", "ferramenta": True,
                                    "detalhe": "DIÁRIA · 5 DIAS"}]}]}
    imagem = _imagem(dados)
    assert imagem.width == cartao_movimento.LARGURA and imagem.getpixel((5, 5)) == cartao_movimento.CORES["saida"]
    assert _vermelhos(imagem, 60, 230, 200, 560) > 10  # a foto do item aparece na lista


def test_colaborador_vai_com_o_avatar_ao_lado_do_nome(app):
    """09/12/2026: "coloca os avatares juntamente com o nome deles nas imagens das saídas e devoluções de materiais"."""
    from pathlib import Path

    from flask import current_app

    padrao = Path(current_app.root_path) / "static" / "img" / "avatares"
    padrao.mkdir(parents=True)
    Image.new("RGBA", (256, 256), (20, 220, 40, 255)).save(padrao / "ZELADOR.png")  # avatar verde
    db.session.add(Usuario(matricula="8865734284155", nome="NILTON", setor="ZELADOR"))
    db.session.commit()
    sem = _imagem({"tipo": "saida", "grupos": [{"pessoa": "FULANO", "itens": [{"descricao": "ESCADA", "quantidade": "1"}]}]})
    assert _verdes(sem, 40, 150, 140, 260) == 0  # pessoa que não está no cadastro: como antes, sem círculo
    for pessoa in ("NILTON", "nilton", "NILTON — 8865734284155"):
        cartao = _imagem({"tipo": "devolucao", "grupos": [{"pessoa": pessoa, "itens": [{"descricao": "ESCADA", "quantidade": "1"}]}]})
        assert _verdes(cartao, 50, 50 + cartao_movimento.AVATAR, 146, 146 + cartao_movimento.AVATAR) > 20, pessoa
    assert cartao_movimento._usuario_do_grupo({"pessoa": "X", "matricula": "8865734284155"}).nome == "NILTON"
    assert _vermelhos(_imagem(_saida(1)), 60, 230, 300, 560) > 10  # a foto do item continua lá


def _textos_desenhados(monkeypatch, dados) -> list[str]:
    """Todo texto que o cartão escreveu, para conferir o que aparece (e o que não aparece mais)."""
    from PIL import ImageDraw as PILImageDraw

    vistos: list[str] = []
    original = PILImageDraw.ImageDraw.text

    def espiao(self, xy, text, *args, **kwargs):
        vistos.append(str(text))
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(PILImageDraw.ImageDraw, "text", espiao)
    cartao_movimento.desenhar(dados)
    return vistos


def test_saida_nao_mostra_o_saldo_do_estoque(app, monkeypatch):
    """15/12/2026: "nas imagens de saída de material não coloca o saldo do estoque. remove, ninguém precisa saber".

    O cartão vai para o WhatsApp de quem recebeu o material. Antes saía "SALDO ATUAL: 38 METROS" embaixo de cada
    item. Na devolução o saldo continua. O saldo que chegar no pedido também é descartado na saída.
    """
    from galint_flask.services.balance_provider import BalanceProvider

    consultas: list[list[str]] = []
    monkeypatch.setattr(BalanceProvider, "get_balances",
                        staticmethod(lambda codigos, **kwargs: consultas.append(list(codigos)) or {}))

    def card(tipo):
        return {"tipo": tipo, "quando": "15/12/2026 às 08:10", "grupos": [{"pessoa": "NILTON", "itens": [
            {"codigo": "P1", "descricao": "FITA ISOLANTE", "quantidade": "1 ROLO", "saldo": "38 METROS"}]}]}

    saida = _textos_desenhados(monkeypatch, card("saida"))
    assert not any("SALDO" in texto for texto in saida), saida
    assert any("FITA ISOLANTE" in texto for texto in saida)  # o resto do cartão continua igual
    assert any("1 ROLO" in texto for texto in saida)
    assert consultas == []  # nem consulta o saldo: uma consulta a menos por item

    devolucao = _textos_desenhados(monkeypatch, card("devolucao"))
    assert any("SALDO" in texto for texto in devolucao), devolucao
    assert consultas == [["P1"]]


def test_imagem_mostra_as_nfs_e_a_chave_de_acesso_do_item(app, monkeypatch):
    """15/12/2026, print da imagem marcada: "quero isso em todas as imagens" (NFs e chave de acesso).

    De qual nota veio o material que saiu, na própria imagem que vai para o WhatsApp. A lista é a mesma da
    conferência (stock_count_service.ultimas_entradas), para não haver duas contas do mesmo dado.
    """
    from galint_flask.services import stock_count_service

    chave = "76063496587659897369285918457238759487"  # dígitos a mais ou a menos não mudam o desenho
    monkeypatch.setattr(stock_count_service, "ultimas_entradas", lambda codigo, **kwargs: [
        {"numero": "127986", "chave_acesso": chave, "quantidade_display": "1 UNIDADE", "fornecedor": "INTELBRAS"},
        {"numero": "621600", "chave_acesso": None},
    ])

    for tipo in ("saida", "devolucao"):
        textos = _textos_desenhados(monkeypatch, {"tipo": tipo, "quando": "15/12/2026 às 16:18", "grupos": [
            {"pessoa": "JÚLIO CESAR", "local": "ELEVADOR BLOCO 9",
             "itens": [{"codigo": "P1", "descricao": "INTERFONE TDMI 300", "quantidade": "1 UNIDADE"}]}]})
        if tipo == "saida":
            # 22/12/2026, cartão com os valores: "não remova as nf e chave de acessos das imagens, ok?". No card do
            # item a NF vai numa linha e a chave embaixo do rótulo, em grupos de 4.
            assert "NF 127986, 621600" in textos, textos
            assert "CHAVE DE ACESSO" in textos and any(texto.startswith("7606 3496") for texto in textos), textos
            continue
        assert any("NFS: 127986, 621600" in texto for texto in textos), (tipo, textos)
        # a chave vai em grupos de 4, como no DANFE: corrida ela passava da largura da coluna
        assert any(texto.startswith("CHAVE DE ACESSO: 7606 3496") for texto in textos), (tipo, textos)

    assert cartao_movimento._chave_legivel("7606.3496/5876") == "7606 3496 5876"
    assert cartao_movimento._chave_legivel(None) == ""


def test_item_sem_nf_continua_saindo_igual(app, monkeypatch):
    """Item cadastrado à mão (sem documento de entrada): nenhuma linha de NF, e o cartão sai como antes."""
    from galint_flask.services import stock_count_service

    monkeypatch.setattr(stock_count_service, "ultimas_entradas", lambda codigo, **kwargs: [])
    textos = _textos_desenhados(monkeypatch, _saida(1))
    assert not any("NFS:" in texto or "CHAVE DE ACESSO" in texto for texto in textos)
    assert any("ITEM 0" in texto for texto in textos)


def test_muitos_colaboradores_viram_duas_colunas(app):
    """14/12/2026: "quando tem mais de 4 colaboradores e muitos itens, a imagem perde muita qualidade". Muitos
    colaboradores passam a 2 colunas: a imagem fica mais larga (não uma coluna só) e bem mais baixa, para o WhatsApp
    não precisar espremer. Com 1 colaborador segue em 1 coluna, igual a antes."""
    def card(nc, ni):  # a devolução segue com este desenho (a saída tem o seu desde 22/12/2026)
        return {"tipo": "devolucao", "quando": "14/12/2026", "grupos": [
            {"pessoa": f"PESSOA {c}", "itens": [{"descricao": f"ITEM {i}", "quantidade": f"{i + 1}"} for i in range(ni)]}
            for c in range(nc)]}

    poucos = Image.open(BytesIO(cartao_movimento.desenhar(card(1, 3)))).convert("RGB")
    muitos = Image.open(BytesIO(cartao_movimento.desenhar(card(6, 3)))).convert("RGB")
    assert poucos.width == cartao_movimento.LARGURA  # 1 colaborador: 1 coluna, como antes
    assert muitos.width > cartao_movimento.LARGURA   # muitos colaboradores: 2 colunas (mais largo)
    assert muitos.height < poucos.height * 4         # 2 colunas deixam o cartão bem mais baixo que empilhar tudo
    # o cabeçalho (faixa colorida) ocupa a largura toda das duas colunas
    assert muitos.getpixel((5, 5)) == cartao_movimento.CORES["devolucao"]
    assert muitos.getpixel((muitos.width - 5, 5)) == cartao_movimento.CORES["devolucao"]

