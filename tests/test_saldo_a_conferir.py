"""Saldo a conferir (08/12/2026): itens que precisam de contagem, no site (aba do modal Itens zerados) e no app.

Pedido do usuário: "pode fazer o 'Saldo a conferir' e coloca ele no apk também. e ele vai mostrar quais itens têm que
ter conferência, e ao clicar vai abrir como se fosse a tela de 'toque para ler'". Aqui: os motivos (devolução repetida,
negativo, cópia de 19/08 depois da contagem), o item que fecha fica fora, e a contagem (mesmo sem mudar o saldo) tira o
item da lista.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import ConferenciaSaldo, Entrada, InventarioEvento, Item, Saida, Usuario
from galint_flask.services import saldo_a_conferir, stock_count_service
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

RAIMUNDO = "6772852951062"
SISTEMA = "0000000000000"
RELOGIO = {"agora": datetime(2026, 12, 8, 14, 0)}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


class _Contador:
    matricula = "9001"
    nome = "ADMINISTRADOR"
    is_admin = 1
    pode_ajustar_estoque = 1


class _SoConsulta(_Contador):
    matricula = "9002"
    is_admin = 0
    pode_ajustar_estoque = 0


def _item(codigo, descricao):
    return Item(codigo_item=codigo, descricao=descricao, unidade="Unidade", categoria="Material Elétrico", setor="ALMOXARIFADO")


@pytest.fixture
def app(monkeypatch):
    RELOGIO["agora"] = datetime(2026, 12, 8, 14, 0)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: RELOGIO["agora"]))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="saldo-a-conferir", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True)
    app.register_blueprint(api_mobile.blueprint)
    usuarios = {"token-ok": _Contador, "token-consulta": _SoConsulta}
    monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: usuarios[token]() if token in usuarios else None)
    monkeypatch.setattr(api_mobile, "_mobile_user_block_info", lambda user: (False, None))
    monkeypatch.setattr(api_mobile, "_validate_mobile_session_token", lambda token, user: (True, None))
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
            # LUMINÁRIA: 1 saiu às 09:14 e voltou duas vezes (09:32 e 11:06), antes da regra nova.
            _item("LUM", "LUMINÁRIA LED 300W"),
            Entrada(codigo_item="LUM", matricula="9001", quantidade=10, data_entrada=datetime(2026, 9, 1, 8, 0)),
            Saida(codigo_item="LUM", matricula=RAIMUNDO, quantidade=3, data_saida=datetime(2026, 10, 23, 10, 51)),
            Saida(codigo_item="LUM", matricula=RAIMUNDO, quantidade=1, data_saida=datetime(2026, 12, 8, 9, 14)),
            InventarioEvento(codigo_item="LUM", matricula=RAIMUNDO, tipo="devolucao_material", quantidade=1,
                             descricao="Devolução de Material: LUMINÁRIA | Devolvido: 1 un | retorno_unit=unidade",
                             data_evento=datetime(2026, 12, 8, 9, 32)),
            InventarioEvento(codigo_item="LUM", matricula=RAIMUNDO, tipo="devolucao_material", quantidade=1,
                             descricao="Devolução de Material: LUMINÁRIA | Devolvido: 1 un | retorno_unit=unidade",
                             data_evento=datetime(2026, 12, 8, 11, 6)),
            # NEGATIVO: saiu mais do que entrou.
            _item("NEG", "ABRAÇADEIRA 4,8X300"),
            Entrada(codigo_item="NEG", matricula="9001", quantidade=2, data_entrada=datetime(2026, 9, 1, 8, 0)),
            Saida(codigo_item="NEG", matricula=RAIMUNDO, quantidade=5, data_saida=datetime(2026, 11, 3, 9, 0)),
            # COPIA: contado 10 em 20/03; a cópia automática de 19/08 subiu para 13.
            _item("COPIA", "FITA CREPE 48X50M"),
            Entrada(codigo_item="COPIA", matricula="9001", quantidade=5, data_entrada=datetime(2026, 3, 1, 8, 0)),
            InventarioEvento(codigo_item="COPIA", matricula="9001", tipo="ajuste_admin_saldo", quantidade=5,
                             descricao="Ajuste administrativo de saldo [Contagem]: exibido 5 -> 10", data_evento=datetime(2026, 3, 20, 10, 0)),
            InventarioEvento(codigo_item="COPIA", matricula=SISTEMA, tipo="ajuste_admin_saldo", quantidade=3,
                             descricao="Ajuste administrativo de saldo [Correção de divergência crítica do ledger para fase 2]: exibido 10 -> 13",
                             data_evento=datetime(2026, 8, 19, 11, 42)),
            # CERTO: contado 4, saiu 1; a tela mostra 3.
            _item("CERTO", "DISJUNTOR 20A"),
            Entrada(codigo_item="CERTO", matricula="9001", quantidade=4, data_entrada=datetime(2026, 3, 1, 8, 0)),
            InventarioEvento(codigo_item="CERTO", matricula="9001", tipo="ajuste_admin_saldo", quantidade=0,
                             descricao="Ajuste administrativo de saldo [Contagem]: exibido 4 -> 4", data_evento=datetime(2026, 3, 20, 10, 0)),
            Saida(codigo_item="CERTO", matricula=RAIMUNDO, quantidade=1, data_saida=datetime(2026, 11, 3, 9, 0)),
        ])
        db.session.commit()
        saldo_a_conferir.esquecer()
        yield app
        saldo_a_conferir.esquecer()
        db.session.remove()


def _motivos():
    return {linha["codigo"]: linha["motivo"] for linha in saldo_a_conferir.analisar()}


def test_lista_os_itens_que_precisam_de_contagem(app):
    with app.app_context():
        linhas = {linha["codigo"]: linha for linha in saldo_a_conferir.analisar()}
    assert {c: l["motivo"] for c, l in linhas.items()} == {"LUM": "devolucao_repetida", "NEG": "negativo", "COPIA": "copia_1908"}
    assert linhas["LUM"]["devolucao_repetida"] == pytest.approx(1.0)
    assert linhas["COPIA"]["tela"] == pytest.approx(13.0) and linhas["COPIA"]["provavel"] == pytest.approx(10.0)
    assert linhas["COPIA"]["tela_texto"] == "13 UN" and linhas["COPIA"]["ultima_contagem_por"] == "ADMINISTRADOR"
    assert [l["prioridade"] for l in sorted(linhas.values(), key=lambda l: l["prioridade"])] == [2, 3, 4]


def test_contagem_que_confirma_o_saldo_tira_o_item_da_lista(app):
    """A contagem igual ao sistema não grava ajuste; a marca em conferencias_saldo tira o item (agora e na próxima conta)."""
    with app.app_context():
        assert "COPIA" in {l["codigo"] for l in saldo_a_conferir.listar()["itens"]}
        RELOGIO["agora"] = datetime(2026, 12, 8, 15, 0)
        stock_count_service.marcar_conferido("COPIA", user_id="9001", source=stock_count_service.SOURCE_MOBILE_APP, alterou=False)
        marca = ConferenciaSaldo.query.filter_by(codigo_item="COPIA").one()
        assert marca.saldo_base == pytest.approx(13.0) and marca.alterou is False
        assert "COPIA" not in _motivos()
        assert "COPIA" not in {l["codigo"] for l in saldo_a_conferir.listar()["itens"]}


def test_app_lista_para_quem_pode_contar(app):
    client = app.test_client()
    resposta = client.get("/api/mobile/saldo-a-conferir", headers={"Authorization": "Bearer token-ok"})
    assert resposta.status_code == 200, resposta.get_json()
    dados = resposta.get_json()
    assert dados["pronto"] is True
    assert [(i["codigo"], i["motivo"]) for i in dados["itens"]] == [
        ("LUM", "DEVOLUÇÃO REPETIDA"), ("NEG", "SALDO NEGATIVO"), ("COPIA", "CÓPIA AUTOMÁTICA DE 19/08"),
    ]
    assert dados["itens"][2]["saldo_display"] == "13 UN"
    assert client.get("/api/mobile/saldo-a-conferir", headers={"Authorization": "Bearer token-consulta"}).status_code == 403
