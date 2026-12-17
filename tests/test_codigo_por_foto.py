"""Ler os NÚMEROS da foto quando o código de barras não sai (17/12/2026).

Pedido do usuário, com dois prints do app: "Nenhum código lido" numa NF com o código de barras cortado e a
chave de acesso legível logo abaixo — "se estivesse ligado e reconhecido os números e feito a pesquisa para
identificar por OCR não teríamos tantos problemas".

O ponto delicado não é ler: é NÃO INVENTAR. O dígito verificador da chave deixa passar cerca de uma em cada
onze sequências de 44 dígitos, e uma foto de DANFE rende dezenas delas. Numa NF real a emenda de pedaços de
linhas diferentes produziu uma chave válida e ERRADA (apontava para outra nota). Daí as regras testadas aqui.
"""
from __future__ import annotations

from io import BytesIO

import pytest
from flask import Flask

from galint_flask.services import codigo_por_foto, nf_ocr
from galint_flask.views import api_mobile

# Chave do print do usuário (NF-e de 15/12/2026).
CHAVE = "33261205953543000147550000011748571960843959"
EAN = "7891040044221"


class _Linha:
    """O bastante do nf_ocr.Line para a conta das chaves."""

    def __init__(self, texto: str):
        self.words = [nf_ocr.Word(text=p, x0=0, y0=0, x1=1, y1=1) for p in texto.split()]
        self.page = 0

    @property
    def text(self) -> str:
        return " ".join(p.text for p in self.words)


def _por_linha(*textos: str) -> list[list[str]]:
    return codigo_por_foto._digitos_por_linha([_Linha(t) for t in textos])


# ---------------------------------------------------------------- a chave só sai quando é a chave


def test_a_chave_em_grupos_de_quatro_e_lida():
    grupos = " ".join(CHAVE[i:i + 4] for i in range(0, 44, 4))

    assert codigo_por_foto._chave_das_linhas(_por_linha("CHAVE DE ACESSO", grupos)) == CHAVE


def test_a_chave_sai_mesmo_com_numeros_de_outra_coluna_na_linha():
    """A linha da chave quase sempre traz o vizinho junto ("204,214  3326 1205 ...")."""
    grupos = " ".join(CHAVE[i:i + 4] for i in range(0, 44, 4))

    assert codigo_por_foto._chave_das_linhas(_por_linha(f"204 214 {grupos}")) == CHAVE


def test_pedacos_de_linhas_diferentes_nao_viram_chave():
    """O erro real de 17/12/2026: a NF 1926b91b saía com 42 dígitos numa linha; emendada com a linha de baixo
    virava uma chave de 44 que passava no dígito verificador e apontava para outra nota."""
    assert codigo_por_foto._chave_das_linhas(_por_linha(CHAVE[:42], "10010501")) is None


def test_amontoado_de_numeros_nao_vira_chave():
    """Um DANFE tem dezenas de números; sem o limite de 48 dígitos, um deles acaba passando no verificador."""
    amontoado = CHAVE + "123456789012345678"

    assert codigo_por_foto._chave_das_linhas(_por_linha(amontoado)) is None


def test_chave_com_um_digito_trocado_nao_passa():
    trocada = CHAVE[:20] + ("6" if CHAVE[20] != "6" else "5") + CHAVE[21:]

    assert codigo_por_foto._chave_das_linhas(_por_linha(trocada)) is None


def test_codigo_do_item_sai_e_numero_de_verificador_errado_nao():
    achados = codigo_por_foto._codigos_de_item([EAN, EAN[:-1] + ("2" if EAN[-1] != "2" else "3")])

    assert achados == [EAN]


def test_numero_comprido_nao_vira_codigo_de_item_por_dentro():
    """Dentro de "123456789012" existe um "34567890" que passa no verificador e não é item nenhum."""
    achados = codigo_por_foto._codigos_de_item(["23326062967123815122026203551"])

    assert achados == []


# ---------------------------------------------------------------- a foto


def test_foto_vazia_e_arquivo_que_nao_e_foto_dizem_o_motivo():
    with pytest.raises(ValueError) as vazia:
        codigo_por_foto.ler_codigos(b"")
    assert "VAZIA" in str(vazia.value)

    if nf_ocr.find_tesseract() is None:
        pytest.skip("Tesseract não instalado")
    with pytest.raises(ValueError) as texto:
        codigo_por_foto.ler_codigos(b"isto aqui e um texto, nao uma foto")
    assert str(texto.value) == str(texto.value).upper()


def _danfe(torto: float = 0.0, largura: int = 1400):
    """Um pedaço de DANFE: barras do código de barras e a chave em 11 grupos de 4, como no print."""
    from PIL import Image, ImageDraw, ImageFont

    imagem = Image.new("RGB", (largura, int(largura * 0.30)), (240, 238, 232))
    desenho = ImageDraw.Draw(imagem)
    try:
        fonte = ImageFont.truetype("arialbd.ttf", int(largura / 52))
        miuda = ImageFont.truetype("arial.ttf", int(largura / 80))
    except Exception:  # pragma: no cover
        fonte = miuda = ImageFont.load_default()
    for x in range(40, largura - 60, 7):
        desenho.rectangle([x, 30, x + (3 if x % 3 else 2), 120], fill=(10, 10, 10))
    desenho.text((40, 135), "CHAVE DE ACESSO", font=miuda, fill=(20, 20, 20))
    desenho.text((40, 160), " ".join(CHAVE[i:i + 4] for i in range(0, 44, 4)), font=fonte, fill=(10, 10, 10))
    desenho.text((40, 300), "PROTOCOLO 23326062967123B 15/12/2026 20:35:51", font=miuda, fill=(40, 40, 40))
    if torto:
        imagem = imagem.rotate(torto, expand=True, fillcolor=(240, 238, 232))
    buffer = BytesIO()
    imagem.save(buffer, format="JPEG", quality=72)
    return buffer.getvalue()


@pytest.mark.parametrize("torto", [0.0, 4.0, -6.0])
def test_a_chave_sai_da_foto_mesmo_torta(torto):
    if nf_ocr.find_tesseract() is None:
        pytest.skip("Tesseract não instalado")

    lido = codigo_por_foto.ler_codigos(_danfe(torto=torto), alvo="chave")

    assert lido["chave"] == CHAVE, f"leu {lido['chave']!r} de uma foto a {torto} graus"


# ---------------------------------------------------------------- a rota do app


class _Usuario:
    matricula = "adm-1"
    nome = "Administrador"
    is_admin = 1


@pytest.fixture
def app(monkeypatch, tmp_path):
    from galint_flask.extensions import db
    from galint_flask.models import Item, StockBalance

    flask_app = Flask(__name__, instance_path=str(tmp_path / "instance"))
    flask_app.config.update(
        SECRET_KEY="codigo-foto",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        GALINT_DISABLE_BACKGROUND_SERVICES=True,
    )
    flask_app.register_blueprint(api_mobile.blueprint)
    monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: _Usuario() if token == "t" else None)
    monkeypatch.setattr(api_mobile, "_mobile_user_block_info", lambda user: (False, None))
    monkeypatch.setattr(api_mobile, "_validate_mobile_session_token", lambda token, user: (True, None))
    tabelas = [Item.__table__, StockBalance.__table__]
    with flask_app.app_context():
        db.init_app(flask_app)
        db.metadata.create_all(bind=db.engine, tables=tabelas)
        db.session.add(Item(codigo_item=EAN, descricao="CAPA DE CHUVA AMARELA GG", setor="Estoque"))
        db.session.commit()
        yield flask_app
        db.session.remove()
        db.metadata.drop_all(bind=db.engine, tables=tabelas)


def _enviar(app, monkeypatch, resposta, alvo="tudo"):
    monkeypatch.setattr(codigo_por_foto, "ler_codigos", lambda dados, alvo="tudo": resposta)
    return app.test_client().post(
        "/api/mobile/codigo/foto",
        data={"foto": (BytesIO(b"foto"), "foto.jpg"), "alvo": alvo},
        content_type="multipart/form-data",
        headers={"Authorization": "Bearer t"},
    )


def test_a_rota_devolve_a_chave_lida(app, monkeypatch):
    resposta = _enviar(app, monkeypatch, {"chave": CHAVE, "codigos": [], "texto": ""})

    assert resposta.status_code == 200
    assert resposta.get_json()["data"]["chave"] == CHAVE


def test_a_rota_devolve_o_item_quando_o_codigo_existe(app, monkeypatch):
    resposta = _enviar(app, monkeypatch, {"chave": None, "codigos": [EAN], "texto": ""})

    dados = resposta.get_json()["data"]
    assert dados["codigo"] == EAN
    assert dados["descricao"] == "CAPA DE CHUVA AMARELA GG"


def test_numero_lido_que_nao_e_item_nem_nf_diz_o_motivo(app, monkeypatch):
    resposta = _enviar(app, monkeypatch, {"chave": None, "codigos": ["7899999999994"], "texto": ""})

    assert resposta.status_code == 404
    mensagem = resposta.get_json()["message"]
    assert mensagem == mensagem.upper()
    assert "NF" in mensagem


def test_sem_nada_lido_pede_para_aproximar(app, monkeypatch):
    resposta = _enviar(app, monkeypatch, {"chave": None, "codigos": [], "texto": ""})

    assert resposta.status_code == 404
    assert "APROXIME" in resposta.get_json()["message"]


def test_sem_foto_a_rota_recusa(app):
    resposta = app.test_client().post(
        "/api/mobile/codigo/foto", data={}, content_type="multipart/form-data",
        headers={"Authorization": "Bearer t"},
    )

    assert resposta.status_code == 400


def test_servidor_sem_tesseract_avisa_sem_quebrar(app, monkeypatch):
    def sem_ocr(dados, alvo="tudo"):
        raise nf_ocr.OcrUnavailableError("LEITURA DE NÚMEROS INDISPONÍVEL NESTE SERVIDOR.")

    monkeypatch.setattr(codigo_por_foto, "ler_codigos", sem_ocr)
    resposta = app.test_client().post(
        "/api/mobile/codigo/foto",
        data={"foto": (BytesIO(b"foto"), "foto.jpg")},
        content_type="multipart/form-data",
        headers={"Authorization": "Bearer t"},
    )

    assert resposta.status_code == 503
    assert "INDISPONÍVEL" in resposta.get_json()["message"]
