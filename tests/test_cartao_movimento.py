"""Cartão em imagem da saída/retirada e da devolução para o WhatsApp (02/12/2026).

Pedido do usuário: "o sistema geraria uma imagem igual a essa? tanto para retirada e devolução? ... é gerar uma imagem
e não texto"; "coloca até 4 imagem; acima de 4 imagem deixa só o cartão, fica até mais leve".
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


def _saida(n_itens):
    itens = [{"codigo": "P1" if i == 0 else "", "descricao": f"ITEM {i}", "quantidade": f"{i + 1} unidades"} for i in range(n_itens)]
    return {"tipo": "saida", "registrado_por": "JEFERSON", "quando": "02/12/2026 às 13:51",
            "grupos": [{"pessoa": "NILTON", "local": "CHURRASQUEIRA 2", "itens": itens}]}


def _imagem(dados):
    return Image.open(BytesIO(cartao_movimento.desenhar(dados))).convert("RGB")


def test_up_to_four_items_have_photos_and_more_items_become_a_light_list(app):
    com_foto = _imagem(_saida(1))
    assert com_foto.format is None and com_foto.width == cartao_movimento.LARGURA
    # a foto vermelha do item P1 está dentro do quadro da foto (à esquerda, logo abaixo do colaborador e do local)
    vermelhos = sum(1 for x in range(60, 230, 10) for y in range(300, 520, 10) if com_foto.getpixel((x, y))[0] > 180 and com_foto.getpixel((x, y))[1] < 80)
    assert vermelhos > 10
    quatro, cinco = _imagem(_saida(4)), _imagem(_saida(5))
    assert quatro.height > cinco.height  # acima de 4: sem fotos, mais leve
    assert cartao_movimento.MAX_FOTOS == 4


def test_title_color_by_kind(app):
    devolucao = _imagem({"tipo": "devolucao", "grupos": [{"pessoa": "NILTON", "itens": [{"descricao": "ESCADA", "quantidade": "1", "ferramenta": True}]}]})
    ferramenta = _imagem({"tipo": "saida", "grupos": [{"pessoa": "NILTON", "itens": [{"descricao": "ESCADA", "quantidade": "1", "ferramenta": True}]}]})
    saida = _imagem(_saida(1))
    assert devolucao.getpixel((5, 5)) == cartao_movimento.CORES["devolucao"]
    assert ferramenta.getpixel((5, 5)) == cartao_movimento.CORES["ferramenta"]
    assert saida.getpixel((5, 5)) == cartao_movimento.CORES["saida"]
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
