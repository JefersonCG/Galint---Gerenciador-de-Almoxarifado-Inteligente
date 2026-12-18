"""Atribuir ferramenta pelo modal da lista de itens (18/12/2026).

O usuário tentou atribuir o ESTILETE PROFISSIONAL 18MM BESTFER (3 em estoque) a dois funcionários, custódia permanente,
e recebeu só "Nenhuma atribuição foi concluída." — perguntou "que atribuição é essa?".

Causa: as rotas desse modal (/itens/<codigo>/saida e /itens/<codigo>/saida-lote) registravam a saída direto em
inventory_service.registrar_saida, sem canal. A política de saída recusa ferramenta fora do canal de
Ferramentas/Custódia, então TODA ferramenta era recusada ali. E a tela jogava fora o motivo que o servidor mandava.

Agora ferramenta vai pelo serviço de custódia (canal "ferramentas"; na custódia diária, a retirada que aparece na
Custódia e na devolução) e a recusa traz o nome e o motivo.
"""
from datetime import datetime

import pytest
from flask import Flask
from flask_login import LoginManager
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, Item, RetiradaFerramenta, Saida, StockBalance, StockMovement, Usuario
from galint_flask.services import notification_router
from galint_flask.services.inventory import MovimentoPayload, inventory_service
from galint_flask.services.telegram_service import TelegramService
from galint_flask.views.inventory import blueprint

ESTILETE = "7899206171705"
FITA = "7891040004416"
ADMIN, VICTOR, LORRAN = "9840737226325", "2119407736820", "8865734284155"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


class _Admin:
    is_authenticated = True
    is_active = True
    is_anonymous = False
    is_admin = True
    pode_ajustar_estoque = 1
    id = ADMIN
    matricula = ADMIN
    nome = "JEFERSON DOS SANTOS"

    def get_id(self):
        return self.id


@pytest.fixture
def cliente(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="estilete", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False,
                      GALINT_DISABLE_BACKGROUND_SERVICES=True)
    manager = LoginManager()
    manager.init_app(app)
    manager.user_loader(lambda user_id: _Admin() if user_id == ADMIN else None)
    app.register_blueprint(blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=ADMIN, nome="JEFERSON DOS SANTOS", is_admin=True),
            Usuario(matricula=VICTOR, nome="VICTOR CAUAN", setor="OFICIAL DE MANUTENÇÃO"),
            Usuario(matricula=LORRAN, nome="LORRAN", setor="OFICIAL DE MANUTENÇÃO"),
            Item(codigo_item=ESTILETE, descricao="ESTILETE PROFISSIONAL 18MM", marca="BESTFER", unidade="Unidade",
                 categoria="Ferramentas", setor="ALMOXARIFADO"),
            Item(codigo_item=FITA, descricao="FITA ISOLANTE", unidade="Unidade", categoria="Material/Uso geral",
                 setor="ALMOXARIFADO"),
        ])
        for codigo in (ESTILETE, FITA):
            db.session.add(Entrada(codigo_item=codigo, matricula=ADMIN, quantidade=3.0, data_entrada=datetime(2026, 12, 10, 16, 17)))
            db.session.add(StockMovement(product_id=codigo, movement_type="entrada", quantity_base=3.0, unit_base="un",
                                         reference_type="entrada", reference_id="1", metadata_json={"source": "teste"},
                                         created_at=datetime(2026, 12, 10, 16, 17)))
            db.session.add(StockBalance(product_id=codigo, quantity_base=3.0, read_model_ready=True))
        db.session.commit()
        for nome in ("route_withdrawal", "route_inventory_event", "route_permanent_custody"):
            if hasattr(notification_router.NotificationRouterService, nome):
                monkeypatch.setattr(notification_router.NotificationRouterService, nome, staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(TelegramService, "notify_multiple_permanent_custody", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(TelegramService, "notify_withdrawal", staticmethod(lambda *a, **k: None))
        client = app.test_client()
        with client.session_transaction() as sessao:
            sessao["_user_id"] = ADMIN
            sessao["_fresh"] = True
        yield app, client
        db.session.remove()


def _lote(client, codigo, matriculas, tipo="permanente"):
    return client.post(f"/itens/{codigo}/saida-lote", json={"matriculas": matriculas, "quantidade": 1, "tipo_custodia": tipo},
                       headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})


def _saldo(codigo):
    return float(db.session.get(StockBalance, codigo).quantity_base)


def test_o_caminho_antigo_era_recusado_pela_politica():
    """Contraprova do defeito: sem o canal de ferramentas, a política recusa toda ferramenta."""
    item = Item(codigo_item=ESTILETE, descricao="ESTILETE", categoria="Ferramentas")
    with pytest.raises(ValueError, match="Ferramentas só podem sair pelo fluxo de Ferramentas/Custódia"):
        inventory_service.validate_exit_payload_policy(item, MovimentoPayload(codigo=ESTILETE, quantidade=1, matricula=VICTOR))


def test_lote_permanente_atribui_o_estilete_a_cada_um(cliente):
    app, client = cliente
    with app.app_context():
        resposta = _lote(client, ESTILETE, [VICTOR, LORRAN])
        assert resposta.status_code == 200, resposta.get_json()
        assert resposta.get_json()["success_count"] == 2
        saidas = Saida.query.filter_by(codigo_item=ESTILETE).all()
        assert sorted((s.matricula, s.tipo_custodia, s.quantidade) for s in saidas) == sorted(
            [(VICTOR, "permanente", 1.0), (LORRAN, "permanente", 1.0)])
        assert _saldo(ESTILETE) == pytest.approx(1.0)


def test_diaria_pela_lista_entra_na_custodia(cliente):
    """A custódia diária vai pela rota individual (uma chamada por pessoa) e precisa gerar a retirada para a devolução."""
    app, client = cliente
    with app.app_context():
        resposta = client.post(f"/itens/{ESTILETE}/saida", data={"matricula": VICTOR, "quantidade": "1", "tipo_custodia": "temporaria"},
                               headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
        assert resposta.status_code == 200, resposta.get_json()
        retirada = RetiradaFerramenta.query.filter_by(codigo_item=ESTILETE, matricula=VICTOR).one()
        assert retirada.status == "em_uso"
        assert _saldo(ESTILETE) == pytest.approx(2.0)


def test_recusa_diz_o_motivo_e_o_nome(cliente):
    """Sem estoque, as duas recusam pelo mesmo motivo: ele vai na mensagem principal, com o nome de cada um na lista."""
    app, client = cliente
    with app.app_context():
        db.session.get(StockBalance, ESTILETE).quantity_base = 0.0
        db.session.add(StockMovement(product_id=ESTILETE, movement_type="ajuste", quantity_base=-3.0, unit_base="un",
                                     reference_type="admin_balance_override", metadata_json={"source": "teste"},
                                     created_at=datetime(2026, 12, 18, 9, 0)))
        db.session.add(Saida(codigo_item=ESTILETE, matricula=ADMIN, quantidade=3.0, data_saida=datetime(2026, 12, 18, 9, 0),
                             tipo_custodia="permanente"))
        db.session.commit()
        resposta = _lote(client, ESTILETE, [VICTOR, LORRAN])
        corpo = resposta.get_json()
        assert resposta.status_code == 400
        assert corpo["message"].startswith("Nenhuma atribuição foi concluída: ")
        assert len(corpo["message"]) > len("Nenhuma atribuição foi concluída: ")
        assert [e.split(":")[0] for e in corpo["errors"]] == ["VICTOR CAUAN", "LORRAN"]


def test_ferramenta_nao_sai_fracionada(cliente):
    app, client = cliente
    with app.app_context():
        resposta = client.post(f"/itens/{ESTILETE}/saida", data={"matricula": VICTOR, "quantidade": "1.5", "tipo_custodia": "permanente"},
                               headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
        assert resposta.status_code == 400
        assert resposta.get_json()["message"] == "Ferramenta sai em unidades inteiras."


def test_material_comum_segue_o_caminho_de_sempre(cliente):
    """Só ferramenta muda de caminho: material sai pelo registro comum e não abre custódia."""
    app, client = cliente
    with app.app_context():
        resposta = client.post(f"/itens/{FITA}/saida", data={"matricula": VICTOR, "quantidade": "1", "tipo_custodia": "temporaria"},
                               headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
        assert resposta.status_code == 200, resposta.get_json()
        assert RetiradaFerramenta.query.filter_by(codigo_item=FITA).count() == 0
        assert _saldo(FITA) == pytest.approx(2.0)
