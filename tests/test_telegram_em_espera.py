"""Telegram em espera (01/12/2026, services/telegram_standby.py).

Pedido do usuário: "o Telegram não funcionará mais após o GALINT ficar no ar; deixe o Telegram em standby no código.
Usaremos o sistema de notificações do próprio GALINT para isso." Sem GALINT_TELEGRAM_ATIVO=true, nada sai para a
api.telegram.org: o que iria a um chat vira aviso interno (GalintNotify) da pessoa ligada a ele, o roteador não usa o
canal Telegram e o webhook não recebe nada.
"""
import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import GalintNotifyMessage, GalintNotifyRecipient, TelegramConfig, TelegramUser, Usuario
from galint_flask.services import telegram_standby
from galint_flask.services.notification_router import NotificationRouterService
from galint_flask.services.telegram_service import TelegramService


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("GALINT_TELEGRAM_ATIVO", raising=False)

    def _sem_internet(*args, **kwargs):
        raise AssertionError("Em espera, nada pode ir para a api.telegram.org")

    monkeypatch.setattr("galint_flask.services.telegram_service.requests.post", _sem_internet)
    monkeypatch.setattr("galint_flask.services.telegram_service.requests.get", _sem_internet)
    app = Flask(__name__)
    app.config.update(SECRET_KEY="telegram-em-espera", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    from galint_flask.views import telegram_bot

    app.register_blueprint(telegram_bot.bp)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="2778256993091", nome="ANDERSON"),
            TelegramUser(matricula="2778256993091", chat_id="5458407313", enabled=True),
            TelegramConfig(bot_token="123:abc", enabled=True),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_standby_is_the_default_and_the_env_turns_it_back_on(monkeypatch):
    monkeypatch.delenv("GALINT_TELEGRAM_ATIVO", raising=False)
    assert telegram_standby.telegram_em_espera() is True
    monkeypatch.setenv("GALINT_TELEGRAM_ATIVO", "true")
    assert telegram_standby.telegram_em_espera() is False


def test_message_to_a_chat_becomes_a_galint_notice(app):
    resultado = TelegramService.send_message("5458407313", "<b>📦 Estoque baixo</b>\nMASSA CORRIDA 25KG: <i>2 latas</i>")
    assert resultado["success"] is True and resultado["standby"] is True
    aviso = GalintNotifyMessage.query.one()
    assert (aviso.title, aviso.body) == ("📦 Estoque baixo", "MASSA CORRIDA 25KG: 2 latas")
    assert [r.matricula for r in GalintNotifyRecipient.query.all()] == ["2778256993091"]


def test_outbox_in_the_middle_of_a_write_only_joins_the_session(app):
    resultado = TelegramService.enqueue_outbox_message(
        chat_id="5458407313", recipient_name="ANDERSON", message_type="tool_withdraw",
        message_text="🔧 Retirada de ferramenta\nFURADEIRA", idempotency_key="tool_withdraw:1", commit=False,
    )
    assert resultado["success"] is True
    db.session.rollback()  # quem chamou desistiu da gravação: o aviso não fica
    assert GalintNotifyMessage.query.count() == 0


def test_chat_without_galint_person_and_network_calls_do_nothing(app):
    assert TelegramService.send_message("-100999", "grupo")["aviso"] is None
    assert TelegramService.send_startup_broadcast()["standby"] is True
    assert TelegramService.process_outbox()["standby"] is True
    assert TelegramService.test_connection()["standby"] is True
    assert TelegramService.start_polling_background(app) is None
    assert GalintNotifyMessage.query.count() == 0


def test_router_skips_telegram_and_webhook_is_closed(app):
    assert NotificationRouterService.telegram_available() is False
    resposta = app.test_client().post("/telegram/webhook", json={"message": {"chat": {"id": 5458407313}, "text": "/start"}})
    assert resposta.status_code == 404
