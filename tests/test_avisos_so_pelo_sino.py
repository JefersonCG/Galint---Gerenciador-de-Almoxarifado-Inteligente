"""Avisos só pelo sino do site e do app (21/12/2026).

Pedido do usuário: "remova tudo relacionado a telegram do galint, paginas, scripsts, algoritimos, tudo será removido!
usaremos o sistema de notificação que temos no Apk galint". O canal de mensagens antigo saiu inteiro; o que ficou dele
é só o dossiê em docs/historico. Estes testes seguram as duas pontas: o roteador entrega só no sino e o nome do canal
antigo não volta ao repositório.
"""
import subprocess
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import NotificationRouterConfig
from galint_flask.services import notification_router
from galint_flask.services.galint_notify_service import GalintNotifyService

RAIZ = Path(__file__).resolve().parents[1]
DOSSIE = "docs/historico/dossie-" + "tele" + "gram.md"
LINK_DO_DOSSIE = DOSSIE.rsplit("/", 1)[1].encode()  # outros documentos podem apontar para ele
PROIBIDAS = ("tele" + "gram", "ng" + "rok")


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="sino", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        yield app
        db.session.remove()


def test_router_delivers_only_to_the_bell(app, monkeypatch):
    entregues = []
    monkeypatch.setattr(GalintNotifyService, "deliver_message", staticmethod(lambda **kw: entregues.append(kw) or {"success": True}))
    resultado = notification_router.NotificationRouterService.route_event(
        event_name="withdrawal", notify_payload={"recipient_ids": ["1"], "title": "T", "body": "B", "payload": {}},
    )
    assert resultado == {"success": True, "channel": "notify", "result": {"success": True}, "attempted": ["notify"]}
    assert [aviso["title"] for aviso in entregues] == ["T"]


def test_router_off_sends_nothing(app, monkeypatch):
    db.session.add(NotificationRouterConfig(id=1, notify_enabled=False))
    db.session.commit()
    monkeypatch.setattr(GalintNotifyService, "deliver_message", staticmethod(lambda **kw: pytest.fail("não devia entregar")))
    resultado = notification_router.NotificationRouterService.route_event(event_name="withdrawal", notify_payload={})
    assert resultado["success"] is False and resultado["attempted"] == []


def test_router_config_has_only_the_bell_columns():
    assert set(NotificationRouterConfig.__table__.columns.keys()) == {"id", "notify_enabled", "push_provider", "push_enabled", "updated_at"}


def test_no_blueprint_or_table_of_the_old_channel():
    from galint_flask import models
    from galint_flask.views import BLUEPRINTS

    nomes = [str(getattr(bp, "name", bp)) for bp in BLUEPRINTS] + list(db.metadata.tables) + dir(models)
    assert not [nome for nome in nomes if any(p in nome.lower() for p in PROIBIDAS)]


def test_the_old_channel_is_only_in_the_dossier():
    try:
        arquivos = subprocess.run(["git", "ls-files", "-z"], cwd=RAIZ, capture_output=True, check=True).stdout.split(b"\0")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("sem git nesta máquina")
    achados = []
    for nome in filter(None, (a.decode("utf-8") for a in arquivos)):
        if nome == DOSSIE:
            continue
        if any(p in nome.lower() for p in PROIBIDAS):
            achados.append(nome)
            continue
        caminho = RAIZ / nome
        if not caminho.is_file():
            continue
        texto = caminho.read_bytes().lower().replace(LINK_DO_DOSSIE, b"")
        if any(p.encode() in texto for p in PROIBIDAS):
            achados.append(nome)
    assert achados == [], f"ainda citam o canal antigo: {achados[:30]}"
