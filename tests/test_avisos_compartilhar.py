"""Avisos do app 2.8.0 (01/12/2026): avisos de um dia (?data=AAAA-MM-DD) e compartilhar de novo a saída, retirada ou
devolução de um aviso (/notifications/inbox/<id>/compartilhar), montado dos registros com a data e a hora do movimento.

Pedido do usuário: "caso alguém não consiga ver ou fique muito tempo sem verificar, eu vou lá, coloco a data, pesquiso o
dia e a hora da saída de tal material, pego ele e recompartilho no WhatsApp".
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import GalintNotifyMessage, GalintNotifyRecipient, InventarioEvento, Item, Saida, Usuario
from galint_flask.utils.time_service import TimeService
from galint_flask.views import api_mobile

TOKENS = {"jef": "9001", "outro": "7000"}


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _auth(nome):
    return {"Authorization": f"Bearer {nome}"}


def _aviso(matricula, criado, payload, titulo="Aviso"):
    mensagem = GalintNotifyMessage(title=titulo, body="", category="withdrawal", payload=payload, created_at=criado)
    db.session.add(mensagem)
    db.session.flush()
    db.session.add(GalintNotifyRecipient(message_id=mensagem.id, matricula=matricula, status="read"))
    return mensagem


@pytest.fixture
def client(monkeypatch):
    agora = datetime(2026, 12, 1, 15, 0)
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: agora))
    app = Flask(__name__)
    app.config.update(SECRET_KEY="avisos", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(api_mobile.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="JEFERSON", is_admin=True),
            Usuario(matricula="7000", nome="OUTRA PESSOA"),
            Usuario(matricula="1740", nome="LORRAN"),
            Usuario(matricula="1800", nome="BRUNO"),
            Item(codigo_item="MASSA", descricao="MASSA CORRIDA 25KG", unidade="Unidade", categoria="Pintura", setor="ALMOXARIFADO"),
            Item(codigo_item="TRINCHA", descricao="TRINCHA 2", unidade="Unidade", categoria="Pintura", setor="ALMOXARIFADO"),
            Item(codigo_item="TRENA", descricao="TRENA 5M", unidade="Unidade", categoria="Ferramentas", setor="ALMOXARIFADO"),
        ])
        s1 = Saida(codigo_item="MASSA", matricula="1740", quantidade=1, data_saida=datetime(2026, 11, 28, 7, 42), local_servico="BLOCO 3 - 1003")
        s2 = Saida(codigo_item="TRINCHA", matricula="1740", quantidade=2, data_saida=datetime(2026, 11, 28, 7, 42), local_servico="BLOCO 3 - 1003")
        s3 = Saida(codigo_item="TRENA", matricula="1800", quantidade=1, data_saida=datetime(2026, 11, 28, 7, 43), local_servico="", tipo_custodia="permanente")
        db.session.add_all([s1, s2, s3])
        evento = InventarioEvento(codigo_item="TRENA", matricula="1800", tipo="devolucao_ferramenta", quantidade=1, data_evento=datetime(2026, 11, 30, 16, 5))
        evento2 = InventarioEvento(codigo_item="TRENA", matricula="1740", tipo="devolucao_ferramenta", quantidade=1, data_evento=datetime(2026, 11, 30, 16, 7))
        entrada = InventarioEvento(codigo_item="MASSA", matricula="9001", tipo="entrada", quantidade=10, data_evento=datetime(2026, 11, 30, 9, 0))
        db.session.add_all([evento, evento2, entrada])
        db.session.flush()
        app.ids = {
            "lote": _aviso("9001", datetime(2026, 11, 28, 7, 44), {"kind": "withdrawal_batch", "saidaIds": [s1.id_saida, s2.id_saida, s3.id_saida]}).id,
            "uma": _aviso("9001", datetime(2026, 11, 28, 7, 50), {"kind": "withdrawal", "saidaId": s1.id_saida}).id,
            "devolucao": _aviso("9001", datetime(2026, 11, 30, 16, 6), {"kind": "inventory_event", "eventId": evento.id_evento, "tipo": "devolucao_ferramenta"}).id,
            "devolucoes": _aviso("9001", datetime(2026, 11, 30, 16, 8), {"kind": "inventory_batch", "eventIds": [evento.id_evento, evento2.id_evento]}).id,
            "entrada": _aviso("9001", datetime(2026, 11, 30, 9, 1), {"kind": "inventory_event", "eventId": entrada.id_evento, "tipo": "entrada"}).id,
            "cadastro": _aviso("9001", datetime(2026, 12, 1, 10, 0), {"kind": "item_created"}).id,
        }
        db.session.commit()
        monkeypatch.setattr(api_mobile, "get_mobile_user", lambda token: Usuario.query.get(TOKENS[token]) if token in TOKENS else None)
        yield app
        db.session.remove()


def test_avisos_de_um_dia(client):
    http = client.test_client()
    resposta = http.get("/api/mobile/notifications/inbox?data=2026-11-28&per_page=100", headers=_auth("jef")).get_json()
    assert resposta["success"] and resposta["data"] == "2026-11-28"
    assert [item["id"] for item in resposta["items"]] == [client.ids["uma"], client.ids["lote"]]  # mais novo primeiro
    todos = http.get("/api/mobile/notifications/inbox?per_page=100", headers=_auth("jef")).get_json()
    assert len(todos["items"]) == 6 and todos["data"] is None
    assert http.get("/api/mobile/notifications/inbox?data=28/11/2026", headers=_auth("jef")).status_code == 400


def test_compartilhar_saida_de_varios_itens_traz_todos_com_a_hora_da_saida(client):
    resposta = client.test_client().get(f"/api/mobile/notifications/inbox/{client.ids['lote']}/compartilhar", headers=_auth("jef")).get_json()
    assert resposta["success"] and resposta["tipo"] == "saida"
    assert resposta["quando"] == "28/11/2026 às 07:42"
    grupos = resposta["grupos"]
    assert [(g["retiradoPor"], g["local"], [i["descricao"] for i in g["items"]]) for g in grupos] == [
        ("LORRAN", "BLOCO 3 - 1003", ["MASSA CORRIDA 25KG", "TRINCHA 2"]),
        ("BRUNO", None, ["TRENA 5M"]),
    ]
    trena = grupos[1]["items"][0]
    assert trena["ferramenta"] is True and trena["custodia"] == "permanente"
    assert grupos[0]["items"][0]["ferramenta"] is False and grupos[0]["items"][0]["custodia"] is None
    assert all(item["quantidade"] for grupo in grupos for item in grupo["items"])


def test_compartilhar_devolucao(client):
    resposta = client.test_client().get(f"/api/mobile/notifications/inbox/{client.ids['devolucao']}/compartilhar", headers=_auth("jef")).get_json()
    assert resposta["success"] and resposta["tipo"] == "devolucao"
    assert resposta["quando"] == "30/11/2026 às 16:05"
    assert resposta["devolucao"]["descricao"] == "TRENA 5M"
    assert resposta["devolucao"]["ferramenta"] is True
    assert resposta["devolucao"]["devolvidoPor"] == "BRUNO"


def test_compartilhar_devolucoes_agrupadas(client):
    """09/12/2026: a baixa de várias ferramentas pelo card de Custódia Diária vira um aviso só (inventory_batch); o
    compartilhar de novo monta uma imagem única, um bloco por quem devolveu."""
    resposta = client.test_client().get(f"/api/mobile/notifications/inbox/{client.ids['devolucoes']}/compartilhar", headers=_auth("jef")).get_json()
    assert resposta["success"] and resposta["tipo"] == "devolucao_lote"
    assert resposta["quando"] == "30/11/2026 às 16:05"
    grupos = resposta["grupos"]
    assert sorted((g["devolvidoPor"], tuple(i["descricao"] for i in g["items"])) for g in grupos) == [
        ("BRUNO", ("TRENA 5M",)),
        ("LORRAN", ("TRENA 5M",)),
    ]
    assert all(item["ferramenta"] for grupo in grupos for item in grupo["items"])


def test_so_saida_retirada_e_devolucao_sao_compartilhadas(client):
    http = client.test_client()
    for chave in ("entrada", "cadastro"):
        resposta = http.get(f"/api/mobile/notifications/inbox/{client.ids[chave]}/compartilhar", headers=_auth("jef"))
        assert resposta.status_code == 422, chave


def test_aviso_de_outra_pessoa_nao_aparece(client):
    resposta = client.test_client().get(f"/api/mobile/notifications/inbox/{client.ids['uma']}/compartilhar", headers=_auth("outro"))
    assert resposta.status_code == 404
