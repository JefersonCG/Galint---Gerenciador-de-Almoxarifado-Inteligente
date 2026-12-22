"""Devolução pela quantidade real da saída e a lista "Saíram hoje" com o usado (22/12/2026).

Pedido do usuário, com os prints da Devolução do SAMUEL (ARRUELA 1/4 com "5904" e "de 59…" depois de ter retirado 16, e
o PARAFUSO AUTO-BROCANTE ainda "de 4" depois de voltarem 12 de 16): "na pagina de seleção dos materiais que posso
devolver a quantidade que foi usada após a devolução... Como está hoje, causa duvidas e duvidas gera erros"; e "esses
calculos tem que ser corrigidos. em todo o sistema".

Erro que originou: a linha de `saidas` guarda só o número digitado. A conta da devolução lia o número de um item com
embalagem como pacotes (16 → 16 pacotes de 370 = 5920). O motor grava a quantidade certa e marca o movimento com a
linha de origem desde 07/12/2026; agora a conta usa a do motor (legacy_stock_normalizer.quantidades_base_das_saidas).
Banco SQLite em memória: nada toca a produção.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, InventarioEvento, Item, Saida, StockMovement, Usuario
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

ARRUELA = "7892183702900"
PARAFUSO = "7890203320561"
FITA = "FITA20"
SAMUEL = "3855159884110"
TOKENS = {"admin": "9001"}
RELOGIO = {"agora": datetime(2026, 12, 22, 9, 45)}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _auth(nome):
    return {"Authorization": f"Bearer {nome}"}


def _saida(codigo, quantidade_digitada, quantidade_base, quando, local="INSTALAÇÃO DOS POSTES"):
    """Saída como a produção grava desde 07/12: o número digitado na linha e a quantidade base no motor, com a marca."""
    linha = Saida(codigo_item=codigo, matricula=SAMUEL, quantidade=quantidade_digitada, local_servico=local, data_saida=quando)
    db.session.add(linha)
    db.session.flush()
    db.session.add(StockMovement(product_id=codigo, movement_type="saida", quantity_base=-float(quantidade_base),
                                 reference_id=str(linha.id_saida), metadata_json={"linha_antiga": "saidas"}, created_at=quando))
    return linha


@pytest.fixture
def client(monkeypatch):
    RELOGIO["agora"] = datetime(2026, 12, 22, 9, 45)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: RELOGIO["agora"]))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="devolucao-real", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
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
            Usuario(matricula=SAMUEL, nome="SAMUEL"),
            Item(codigo_item=ARRUELA, descricao="ARRUELA 1/4", unidade="Unidade", categoria="Material/Uso geral",
                 setor="ALMOXARIFADO", tipo_embalagem_novo="pacote", unidades_por_embalagem=370,
                 preco_compra_unitario=54.9, preco_compra_unitario_base=54.9 / 370),
            Item(codigo_item=PARAFUSO, descricao="PARAFUSO AUTO-BROCANTE 4.2X32MM", unidade="Unidade",
                 categoria="Material/Uso geral", setor="ALMOXARIFADO", preco_compra_unitario_base=0.25),
            Item(codigo_item=FITA, descricao="FITA ISOLANTE SCOTCH 20M", unidade="Metro", categoria="Material Elétrico",
                 setor="ALMOXARIFADO", tipo_embalagem_novo="rolo", unidades_por_embalagem=20, preco_compra_unitario_base=1.0),
            Entrada(codigo_item=ARRUELA, matricula="9001", quantidade=3700, data_entrada=datetime(2026, 12, 1, 8, 0)),
            Entrada(codigo_item=PARAFUSO, matricula="9001", quantidade=500, data_entrada=datetime(2026, 12, 1, 8, 0)),
        ])
        db.session.flush()
        _saida(PARAFUSO, 16, 16, datetime(2026, 12, 22, 9, 45, 35))
        _saida(ARRUELA, 16, 16, datetime(2026, 12, 22, 9, 45, 35))
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(TOKENS[token]) if token in TOKENS else None)
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event", staticmethod(lambda *a, **k: None))
        yield app.test_client()
        db.session.remove()


def _devolver(client, codigo, quantidade, quando):
    RELOGIO["agora"] = quando
    return client.post("/api/mobile/devolver_material", headers=_auth("admin"),
                       json={"codigo": codigo, "quantidade": quantidade, "matricula_devolvedor": SAMUEL})


def _linha(client, codigo):
    dados = client.get("/api/mobile/saidas/hoje", headers=_auth("admin")).get_json()["data"]
    return next(linha for linha in dados if linha["codigo"] == codigo)


def test_arruela_de_pacote_retirada_em_unidades_nao_vira_5904(client):
    antes = _linha(client, ARRUELA)
    assert (antes["pendente"], antes["pendente_saida"], antes["pendente_quantidade"]) == (True, 16.0, 16.0)
    resposta = _devolver(client, ARRUELA, 16, datetime(2026, 12, 22, 13, 46))
    assert resposta.status_code == 201, resposta.get_json()
    depois = _linha(client, ARRUELA)
    # Voltou tudo: a linha fecha como antes, com a hora ("16 unidades  ✓ devolvido 13:46").
    assert (depois["pendente"], depois["pendente_saida"], depois["devolvida_as"]) == (False, 0.0, "13:46")
    assert depois["conta"] == {"retirado": 16.0, "devolvido": 16.0, "usado": 0.0, "unidade": "", "hora": "13:46"}
    repetida = _devolver(client, ARRUELA, 1, datetime(2026, 12, 22, 13, 50))
    assert repetida.status_code == 400 and repetida.get_json()["message"].startswith("Já devolvida")


def test_devolucao_parcial_fecha_a_linha_com_o_usado(client):
    assert _devolver(client, PARAFUSO, 12, datetime(2026, 12, 22, 13, 46)).status_code == 201
    linha = _linha(client, PARAFUSO)
    assert (linha["pendente"], linha["pendente_saida"], linha["pendente_quantidade"]) == (False, 0.0, 0.0)
    # O app que já está nos celulares mostra "usado 4 de 16  ✓ devolvido 12"; o 2.11.6 usa `conta`.
    assert (linha["quantidade_texto"], linha["devolvida_as"]) == ("usado 4 de 16", "12")
    assert linha["conta"] == {"retirado": 16.0, "devolvido": 12.0, "usado": 4.0, "unidade": "", "hora": "13:46"}


def test_conta_do_cartao_da_devolucao(client):
    from galint_flask.services.inventory import inventory_service

    assert _devolver(client, ARRUELA, 6, datetime(2026, 12, 22, 13, 29)).status_code == 201
    evento = InventarioEvento.query.filter_by(codigo_item=ARRUELA, tipo="devolucao_material").one()
    conta = inventory_service.conta_da_devolucao(evento=evento)
    # "foi retirado 16 arruelas, usada 10 e devolvido 6 ao estoque"
    assert (conta["retirado"], conta["devolvido"], conta["usado"], conta["agora"]) == (16.0, 6.0, 10.0, 6.0)
    assert conta["local"] == "INSTALAÇÃO DOS POSTES"


def test_rolo_digitado_como_1_vale_20_metros_no_valor(client):
    from galint_flask.services.legacy_stock_normalizer import quantidades_base_das_saidas
    from galint_flask.services.valor_local import valores_do_dia

    fita = _saida(FITA, 1, 20, datetime(2026, 12, 22, 10, 0), local="BLOCO 4")
    antiga = Saida(codigo_item=FITA, matricula=SAMUEL, quantidade=3, local_servico="BLOCO 4", data_saida=datetime(2026, 12, 22, 10, 5))
    db.session.add(antiga)
    db.session.commit()
    # Com a marca do motor, 20 m; sem ela (linha antiga), o número da linha, como sempre foi.
    assert quantidades_base_das_saidas([fita, antiga]) == {fita.id_saida: 20.0, antiga.id_saida: 3.0}
    assert valores_do_dia(datetime(2026, 12, 22).date(), locais=["BLOCO 4"]) == {"BLOCO 4": 23.0}
