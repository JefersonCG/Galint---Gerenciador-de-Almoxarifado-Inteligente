"""Saídas de teste do script manual e devolução por outra pessoa (07/12/2026).

Pedido do usuário (card de custódia do Dashboard: RONALDO com a BOMBA SAPO 400W): "ninguém retirou isso por essa semana".
Erro que originou: `scripts/tests/test_ferramenta.py`, importado pelo pytest, gravava uma Saida "TESTE DE NOTIFICACAO
FERRAMENTA" no banco de produção; e a devolução feita por outra pessoa gravava o evento no devolvedor, então a custódia
do titular seguia aberta e cada clique em "Baixar / devolver" punha +1 no saldo (a bomba chegou a 8).
"""
from datetime import datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, ProductUnit, Saida, StockBalance, StockMovement, Usuario

BOMBA = "0283"
TITULAR = "8993280963450"
ADMIN = "9840737226325"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="registros-de-teste", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=TITULAR, nome="RONALDO", setor="ZELADORIA"),
            Usuario(matricula=ADMIN, nome="JEFERSON DOS SANTOS", setor="ADM", is_admin=1),
            Item(codigo_item=BOMBA, descricao="BOMBA SAPO 400W", unidade="Unidade", categoria="Ferramentas", setor="ALMOX"),
            ProductUnit(product_id=BOMBA, unit_code="unidade", unit_label="Unidade", dimension="unit", is_base=True, active=True),
        ])
        db.session.commit()
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event", staticmethod(lambda *a, **k: None))
        yield app
        db.session.remove()


def _saida(quando, *, teste):
    from galint_flask.services.registros_de_teste import MARCADOR

    saida = Saida(codigo_item=BOMBA, matricula=TITULAR, quantidade=1, data_saida=quando, observacao=MARCADOR if teste else None)
    db.session.add(saida)
    db.session.flush()
    return saida


def _devolucao(quando, *, matricula=TITULAR, descricao="Devolução registrada via dashboard"):
    evento = InventarioEvento(codigo_item=BOMBA, matricula=matricula, tipo="devolucao_ferramenta", quantidade=1,
                              descricao=descricao, data_evento=quando)
    db.session.add(evento)
    db.session.flush()
    db.session.add(StockMovement(product_id=BOMBA, movement_type="devolucao", quantity_base=1, unit_base="un",
                                 reference_type="tool_custody_service", reference_id=str(evento.id_evento),
                                 metadata_json={"source": "inventory_engine"}, created_at=quando))
    return evento


def _como_em_producao():
    """1 bomba real (entrada), uma retirada real devolvida e duas saídas de teste "devolvidas" (saldo 3 em vez de 1)."""
    base = datetime(2026, 11, 1, 8, 0)
    db.session.add(StockMovement(product_id=BOMBA, movement_type="entrada", quantity_base=1, unit_base="un",
                                 reference_type="entrada", reference_id="1", metadata_json={"source": "teste"}, created_at=base))
    real = _saida(base + timedelta(days=1), teste=False)
    db.session.add(StockMovement(product_id=BOMBA, movement_type="saida", quantity_base=-1, unit_base="un",
                                 reference_type="saida", reference_id=str(real.id_saida), metadata_json={}, created_at=real.data_saida))
    devolucao_real = _devolucao(base + timedelta(days=1, hours=8))
    _saida(base + timedelta(days=5), teste=True)
    _devolucao(base + timedelta(days=5, hours=1))  # o próprio titular deu baixa
    _saida(base + timedelta(days=9), teste=True)
    _devolucao(base + timedelta(days=10), matricula=ADMIN,
               descricao="Retirado por: RONALDO | Devolvido por: JEFERSON DOS SANTOS | Devolução registrada via dashboard")
    db.session.add(StockBalance(product_id=BOMBA, quantity_base=3, read_model_ready=True))
    db.session.commit()
    return real, devolucao_real


def _saldo():
    from galint_flask.services.balance_provider import balance_provider

    return float(balance_provider.get_balance(BOMBA).quantity_base)


def test_excluir_apaga_saidas_de_teste_e_as_devolucoes_delas_e_acerta_o_saldo(app):
    from galint_flask.services import registros_de_teste

    real, devolucao_real = _como_em_producao()
    resumo = registros_de_teste.resumo()
    assert (resumo["saidas"], resumo["devolucoes"]) == (2, 2)
    assert resumo["itens"] == [{"codigo": BOMBA, "saidas": 2, "devolucoes": 2, "ajuste": -2.0, "descricao": "BOMBA SAPO 400W"}]

    registros_de_teste.excluir(matricula=ADMIN)

    assert _saldo() == pytest.approx(1)
    assert [s.id_saida for s in Saida.query.all()] == [real.id_saida]
    assert [e.id_evento for e in InventarioEvento.query.all()] == [devolucao_real.id_evento]
    correcoes = StockMovement.query.filter_by(reference_type=registros_de_teste.REFERENCIA).all()
    assert sorted(float(m.quantity_base) for m in correcoes) == [-1, -1]
    with pytest.raises(ValueError, match="Não há saída de teste"):
        registros_de_teste.excluir(matricula=ADMIN)


def test_excluir_solta_as_mensagens_do_telegram_que_apontam_para_o_teste(app):
    """09/12/2026: no PostgreSQL deu ForeignKeyViolation (telegram_outbox_inventario_evento_id_fkey) e nada foi excluído."""
    from galint_flask.models import TelegramNotification, TelegramOutbox
    from galint_flask.services import registros_de_teste

    with db.engine.connect() as conexao:  # sqlite:// em memória é uma conexão só: vale para a sessão
        conexao.exec_driver_sql("PRAGMA foreign_keys=ON")
        assert conexao.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    real, devolucao_real = _como_em_producao()
    teste = Saida.query.filter_by(observacao=registros_de_teste.MARCADOR).order_by(Saida.id_saida).first()
    devolucao_teste = InventarioEvento.query.filter(InventarioEvento.id_evento != devolucao_real.id_evento).first()
    mensagem = dict(chat_id="1", message_type="withdrawal", message_text="x")
    db.session.add_all([
        TelegramOutbox(idempotency_key="k1", status="sent", saida_id=teste.id_saida, **mensagem),
        TelegramOutbox(idempotency_key="k2", status="sent", inventario_evento_id=devolucao_teste.id_evento, **mensagem),
        TelegramOutbox(idempotency_key="k3", status="pending", inventario_evento_id=devolucao_teste.id_evento, **mensagem),
        TelegramOutbox(idempotency_key="k4", status="sent", saida_id=real.id_saida, **mensagem),
        TelegramNotification(status="sent", saida_id=teste.id_saida, **mensagem),
    ])
    db.session.commit()

    registros_de_teste.excluir(matricula=ADMIN)

    assert Saida.query.count() == 1 and InventarioEvento.query.count() == 1
    assert _saldo() == pytest.approx(1)
    fila = TelegramOutbox.query.order_by(TelegramOutbox.id).all()
    assert [(m.status, m.saida_id, m.inventario_evento_id) for m in fila] == [
        ("sent", None, None), ("sent", None, None), ("dead", None, None), ("sent", real.id_saida, None),
    ]
    assert [n.saida_id for n in TelegramNotification.query.all()] == [None]


def test_devolucao_por_outra_pessoa_fecha_a_custodia_do_titular(app, monkeypatch):
    from galint_flask.services import tool_custody_service as modulo

    chamadas = []
    monkeypatch.setattr(modulo.inventory_service, "mirror_legacy_movement", lambda **kw: chamadas.append(kw) or None)
    saida = _saida(datetime(2026, 12, 5, 18, 5), teste=False)
    db.session.commit()

    modulo.tool_custody_service.register_return(saida.id_saida, "Devolução registrada via dashboard", devolvedor_matricula=ADMIN)

    evento = InventarioEvento.query.one()
    assert evento.matricula == TITULAR  # a custódia é de quem retirou
    assert evento.descricao.startswith("Retirado por: RONALDO | Devolvido por: JEFERSON DOS SANTOS")
    assert chamadas[0]["payload"].matricula == ADMIN  # no razão fica quem devolveu
    with pytest.raises(ValueError, match="já foi devolvida"):
        modulo.tool_custody_service.register_return(saida.id_saida, devolvedor_matricula=ADMIN)
    assert InventarioEvento.query.count() == 1

    teste = _saida(datetime(2026, 12, 6, 8, 0), teste=True)
    db.session.commit()
    with pytest.raises(ValueError, match="Saída de teste"):  # "Baixar / devolver" do Dashboard não põe +1 no estoque
        modulo.tool_custody_service.register_return(teste.id_saida, devolvedor_matricula=ADMIN)
    assert InventarioEvento.query.count() == 1 and len(chamadas) == 1


def test_pagina_marca_a_saida_de_teste_e_o_administrador_exclui():
    from test_colaborador_pagina import _ambiente, _employee

    from galint_flask.services.registros_de_teste import MARCADOR

    app, _ = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: True
    employee = _employee()
    employee["active_tools"][0]["observacao"] = MARCADOR
    registros = {"saidas": 9, "devolucoes": 7, "itens": [{"descricao": 'BOMBA SAPO 400W "A"', "ajuste": -7.0}]}

    def _html(pode_gerir):
        with app.test_request_context("/controle-ferramentas/funcionario/8442390562553"):
            return app.jinja_env.get_template("tool_custody/detail.html").render(
                employee=employee, aba="ferramentas", pode_gerir=pode_gerir, excluido_em=None, valor_em_posse=0,
                telegram_ativo=False, marcador_teste=MARCADOR, registros_teste=registros if pode_gerir else None,
            )

    admin = _html(True)
    assert admin.count(">TESTE</span>") == 1
    assert "/tool_custody.excluir_registros_de_teste" in admin
    assert "EXCLUIR 9 SAÍDAS DE TESTE E 7 DEVOLUÇÕES DELAS?" in admin and "BOMBA SAPO 400W &#34;A&#34;: -7" in admin
    assert admin.count('class="form-check-input colab-sel"') == 1  # a linha de teste não entra na devolução em lote
    comum = _html(False)
    assert ">TESTE</span>" in comum and "excluir_registros_de_teste" not in comum
