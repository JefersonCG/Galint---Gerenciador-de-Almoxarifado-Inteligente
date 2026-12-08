"""Devolução repetida pelo app (08/12/2026).

Pedido do usuário: "as devoluções não estão saindo do apk. fiz a mesma devolução de novo sem ter saído novamente. isso
não pode ocorrer. se não saiu, não tem devolução. as devoluções, quando eram realizadas via apk, ficavam opacas e
inselecionáveis... e não fica mais!!!"

Em produção: LUMINÁRIA LED 300W, RAIMUNDO, saída de 1 un às 09:14, devolvida às 09:32 e de novo às 11:06 (o mesmo com o
SENSOR DE PRESENÇA dele em 02/12). O pendente somava a vida inteira; as luminárias de outubro e novembro, instaladas,
seguiam "a devolver". Agora a devolução abate a retirada mais recente e, quando ela volta por inteiro, as retiradas de
dias anteriores contam como usadas.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, InventarioEvento, Item, Saida, Usuario
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

LUMINARIA = "271149426550"
RAIMUNDO = "6772852951062"
FABRICIO = "4047138228568"
GLAUCIA = "1740"
TOKENS = {"admin": "9001", "glaucia": GLAUCIA}
RELOGIO = {"agora": datetime(2026, 12, 8, 9, 32)}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _auth(nome):
    return {"Authorization": f"Bearer {nome}"}


@pytest.fixture
def client(monkeypatch):
    RELOGIO["agora"] = datetime(2026, 12, 8, 9, 32)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: RELOGIO["agora"]))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="devolucao-repetida", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True),
            Usuario(matricula=RAIMUNDO, nome="RAIMUNDO"),
            Usuario(matricula=FABRICIO, nome="FABRÍCIO"),
            Usuario(matricula=GLAUCIA, nome="GLÁUCIA", is_admin=True),
            Item(codigo_item=LUMINARIA, descricao="LUMINÁRIA LED 300W C/FOTOCÉLULA", unidade="Unidade",
                 categoria="Material Elétrico", setor="ALMOXARIFADO"),
            Entrada(codigo_item=LUMINARIA, matricula="9001", quantidade=30, data_entrada=datetime(2026, 9, 1, 8, 0)),
            # Retiradas antigas, instaladas nos postes (nunca voltam).
            Saida(codigo_item=LUMINARIA, matricula=FABRICIO, quantidade=4, data_saida=datetime(2026, 10, 20, 13, 35)),
            Saida(codigo_item=LUMINARIA, matricula=RAIMUNDO, quantidade=3, data_saida=datetime(2026, 10, 23, 10, 51)),
            Saida(codigo_item=LUMINARIA, matricula=RAIMUNDO, quantidade=1, data_saida=datetime(2026, 11, 24, 10, 5)),
            Saida(codigo_item=LUMINARIA, matricula=RAIMUNDO, quantidade=1, data_saida=datetime(2026, 12, 8, 9, 14)),
        ])
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(TOKENS[token]) if token in TOKENS else None)
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event", staticmethod(lambda *a, **k: None))
        yield app.test_client()
        db.session.remove()


def _devolver(client, quem="admin", devolvedor=RAIMUNDO, quantidade=1, quando=None):
    if quando is not None:
        RELOGIO["agora"] = quando
    return client.post("/api/mobile/devolver_material", headers=_auth(quem),
                       json={"codigo": LUMINARIA, "quantidade": quantidade, "matricula_devolvedor": devolvedor})


def _devolucoes():
    return InventarioEvento.query.filter_by(codigo_item=LUMINARIA, tipo="devolucao_material").count()


def test_segunda_devolucao_da_mesma_retirada_e_recusada_com_o_motivo(client):
    primeira = _devolver(client, quando=datetime(2026, 12, 8, 9, 32))
    assert primeira.status_code == 201, primeira.get_json()
    segunda = _devolver(client, quando=datetime(2026, 12, 8, 11, 6))
    assert segunda.status_code == 400
    assert segunda.get_json()["message"] == (
        "Já devolvida: a última retirada (1 unidade, RAIMUNDO, 08/12/2026 09:14) voltou em 08/12/2026 às 09:32, por RAIMUNDO."
    )
    assert _devolucoes() == 1


def test_devolucao_repetida_por_outra_pessoa_nao_cai_na_retirada_antiga_de_outro(client):
    """Quem devolve (GLÁUCIA) nunca retirou: a sobra antiga do FABRÍCIO (20/10) não serve para a devolução repetida."""
    assert _devolver(client, quando=datetime(2026, 12, 8, 9, 32)).status_code == 201
    repetida = _devolver(client, quem="glaucia", devolvedor=GLAUCIA, quando=datetime(2026, 12, 8, 11, 6))
    assert repetida.status_code == 400
    assert repetida.get_json()["message"].startswith("Já devolvida: a última retirada (1 unidade, RAIMUNDO, 08/12/2026 09:14)")
    assert _devolucoes() == 1


def test_linha_de_saiu_hoje_fica_apagada_depois_da_devolucao(client):
    def linha():
        dados = client.get("/api/mobile/saidas/hoje", headers=_auth("admin")).get_json()["data"]
        return next(l for l in dados if l["codigo"] == LUMINARIA)

    antes = linha()
    assert (antes["pendente"], antes["pendente_saida"], antes["pendente_quantidade"], antes["devolvida_as"]) == (True, 1.0, 1.0, None)
    assert _devolver(client, quando=datetime(2026, 12, 8, 9, 32)).status_code == 201
    depois = linha()
    assert (depois["pendente"], depois["pendente_saida"], depois["pendente_quantidade"], depois["devolvida_as"]) == (False, 0.0, 0.0, "09:32")


def test_sobra_devolvida_semanas_depois_continua_valendo(client):
    """FABRÍCIO devolveu em 27/11 uma luminária da retirada de 20/10 (produção): segue aceita."""
    resposta = _devolver(client, quem="admin", devolvedor=FABRICIO, quando=datetime(2026, 11, 27, 9, 0))
    assert resposta.status_code == 201, resposta.get_json()


def test_duas_retiradas_no_mesmo_dia_voltam_as_duas(client):
    db.session.add(Saida(codigo_item=LUMINARIA, matricula=RAIMUNDO, quantidade=1, data_saida=datetime(2026, 12, 8, 10, 0)))
    db.session.commit()
    assert _devolver(client, quando=datetime(2026, 12, 8, 10, 30)).status_code == 201
    assert _devolver(client, quando=datetime(2026, 12, 8, 11, 0)).status_code == 201
    terceira = _devolver(client, quando=datetime(2026, 12, 8, 11, 30))
    assert terceira.status_code == 400
    assert terceira.get_json()["message"].startswith("Já devolvida: a última retirada (1 unidade, RAIMUNDO, 08/12/2026 10:00)")
    assert _devolucoes() == 2


def test_devolucao_de_varios_materiais_tambem_barra_a_repetida(client):
    assert _devolver(client, quando=datetime(2026, 12, 8, 9, 32)).status_code == 201
    RELOGIO["agora"] = datetime(2026, 12, 8, 11, 6)
    resposta = client.post("/api/mobile/devolver_multipla_materiais", headers=_auth("admin"),
                           json={"matricula": RAIMUNDO, "itens": [{"codigo": LUMINARIA, "quantidade": 1}]})
    assert resposta.status_code == 400
    assert resposta.get_json()["resultados"][0]["message"].startswith("Já devolvida: a última retirada (1 unidade, RAIMUNDO")
    assert _devolucoes() == 1
