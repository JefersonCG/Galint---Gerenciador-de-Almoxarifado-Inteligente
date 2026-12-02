"""Bom dia e fim de expediente nos Avisos, e nada ao religar (02/12/2026).

Pedido do usuário: "a notificação de bom dia e de fim de expediente tem que ser enviadas para o avisos todos os dias.
sempre que o sistema for reiniciado por algum motivo ele não enviará notificação alguma." Quem recebe: "todos que
tiverem o APK instalado" = quem já entrou pelo app num aparelho ativo. Bom dia às 07:50 (escolha do usuário).
"""
import uuid
from datetime import datetime, time, timedelta

import pytest
from apscheduler.triggers.cron import CronTrigger
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import (
    Device,
    DeviceSession,
    GalintNotifyMessage,
    GalintNotifyRecipient,
    TelegramConfig,
    TelegramUser,
    Usuario,
)
from galint_flask.services import avisos_diarios
from galint_flask.services.scheduler_service import SchedulerService
from galint_flask.services.telegram_service import TelegramService
from galint_flask.utils.time_service import TimeService


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("GALINT_TELEGRAM_ATIVO", raising=False)
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="avisos-diarios", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True
    )
    monkeypatch.setattr("galint_flask.services.galint_notify_service.GalintNotifyService._send_push", lambda **kw: {"success": True})
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="8442390562553", nome="FELIPE"),
            Usuario(matricula="8364585680302", nome="RAPHAEL DA SILVA"),
            Usuario(matricula="1041362870312", nome="ISAIAS"),
            Usuario(matricula="0000000000000", nome="Administrador"),
            Usuario(matricula="7000000000001", nome="CELULAR BLOQUEADO"),
        ])
        db.session.commit()
        _entrou_pelo_app("8442390562553")
        _entrou_pelo_app("8364585680302")
        _entrou_pelo_app("0000000000000")
        _entrou_pelo_app("7000000000001", status="blocked")
        db.session.commit()
        yield app
        db.session.remove()


def _entrou_pelo_app(matricula, status="active"):
    aparelho = Device(device_uuid=str(uuid.uuid4()), apk_version="2.8.0", apk_channel="release", status=status)
    db.session.add(aparelho)
    db.session.flush()
    db.session.add(DeviceSession(
        device_id=aparelho.id, user_id=matricula, session_token_hash=uuid.uuid4().hex,
        expires_at=TimeService.now_db() + timedelta(hours=12),
    ))


def _hoje(hora, minuto=0):
    return datetime.combine(TimeService.now_db().date(), time(hora, minuto))


def _avisos(categoria):
    return GalintNotifyMessage.query.filter_by(category=categoria).order_by(GalintNotifyMessage.id).all()


def _quem_recebeu(mensagens):
    ids = [m.id for m in mensagens]
    return sorted(r.matricula for r in GalintNotifyRecipient.query.filter(GalintNotifyRecipient.message_id.in_(ids)).all())


def test_only_who_has_the_app_on_an_active_phone_receives(app):
    # Isaías nunca entrou pelo app; o administrador padrão fica de fora; celular bloqueado não conta.
    assert avisos_diarios.destinatarios() == ["8364585680302", "8442390562553"]


def test_good_morning_at_0750_once_a_day_with_each_name(app):
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(7, 49)) == {}
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(7, 50)) == {"bom_dia": 2}
    bom_dia = _avisos("bom_dia")
    assert sorted(m.title for m in bom_dia) == ["☀️ Bom dia, FELIPE!", "☀️ Bom dia, RAPHAEL!"]
    assert bom_dia[0].body == "Que seu dia seja uma benção. O almoxarifado está aberto!"
    assert _quem_recebeu(bom_dia) == ["8364585680302", "8442390562553"]
    # Religar às 07:51, às 09:00 ou às 11:59: o do dia já saiu, nada de novo.
    for hora, minuto in ((7, 51), (9, 0), (11, 59)):
        assert avisos_diarios.enviar_avisos_do_horario(_hoje(hora, minuto)) == {}
    assert len(_avisos("bom_dia")) == 2


def test_computer_off_at_0750_sends_when_it_comes_back_but_not_after_noon(app):
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(12, 0)) == {}
    assert _avisos("bom_dia") == []
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(9, 15)) == {"bom_dia": 2}


def test_end_of_workday_at_1700_once_for_everyone(app):
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(16, 59)) == {}
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(17, 0)) == {"end_of_workday": 2}
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(17, 30)) == {}
    fim = _avisos("end_of_workday")
    assert len(fim) == 1 and _quem_recebeu(fim) == ["8364585680302", "8442390562553"]
    assert (fim[0].title, fim[0].body) in avisos_diarios.MENSAGENS_FIM
    assert "â" not in fim[0].body  # o "âš¡" quebrado da mensagem antiga
    assert avisos_diarios.enviar_avisos_do_horario(_hoje(19, 0)) == {}


def test_standby_does_not_repeat_the_same_key(app):
    """01/12/2026: duas religadas na mesma janela de 4h geraram o alerta de custódia em dobro."""
    db.session.add_all([
        TelegramUser(matricula="8442390562553", chat_id="7670993444", enabled=True),
        TelegramConfig(bot_token="123:abc", enabled=True),
    ])
    db.session.commit()
    for _ in range(2):
        resultado = TelegramService.enqueue_outbox_message(
            chat_id="7670993444", recipient_name="FELIPE", message_type="return_alert_4h",
            message_text="🚨 ALERTA DE CUSTÓDIA TEMPORÁRIA\nFURADEIRA", idempotency_key="return_alert_4h:20261201T12:chat:7670993444:part:1",
        )
        assert resultado["success"] is True
    assert len(_avisos("return_alert_4h")) == 1
    # Outra janela (16h) é outro alerta.
    TelegramService.enqueue_outbox_message(
        chat_id="7670993444", recipient_name="FELIPE", message_type="return_alert_4h",
        message_text="🚨 ALERTA DE CUSTÓDIA TEMPORÁRIA\nFURADEIRA", idempotency_key="return_alert_4h:20261201T16:chat:7670993444:part:1",
    )
    assert len(_avisos("return_alert_4h")) == 2


def test_nothing_is_scheduled_for_the_start_of_the_system(app):
    db.session.add(TelegramConfig(bot_token="123:abc", enabled=True, alert_enabled=True))
    db.session.commit()
    agendador = SchedulerService()
    try:
        agendador.schedule_telegram_alerts(app)
        agendador.schedule_avisos_diarios(app)
        alerta = agendador.scheduler.get_job("telegram_alert_4h")
        assert isinstance(alerta.trigger, CronTrigger)
        # Antes: 30 s depois de ligar. Agora só 8h, 12h ou 16h em ponto.
        proxima = alerta.next_run_time
        assert (proxima.hour, proxima.minute, proxima.second) in ((8, 0, 0), (12, 0, 0), (16, 0, 0))
        diarios = agendador.scheduler.get_job("avisos_diarios")
        assert isinstance(diarios.trigger, CronTrigger) and diarios.next_run_time.second == 0
    finally:
        agendador.shutdown()
