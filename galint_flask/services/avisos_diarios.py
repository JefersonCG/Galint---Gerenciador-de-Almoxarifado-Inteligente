"""Bom dia e fim de expediente nos Avisos, todos os dias (02/12/2026).

Pedido do usuário: "a notificação de bom dia e de fim de expediente tem que ser enviadas para o avisos todos os dias.
sempre que o sistema for reiniciado por algum motivo ele não enviará notificação alguma."

Erro que originou:
- o bom dia era a saudação do Telegram a cada religada (send_startup_broadcast). Com o Telegram em espera desde
  01/12/2026, ele parou de sair;
- o fim de expediente das 17h ia pelo Telegram em espera só para quem tinha o Telegram ativo, e os 6 cadastros do
  Telegram foram desativados na noite de 01/12/2026. Do jeito que estava, ninguém mais receberia.

Como ficou:
- quem recebe: "todos que tiverem o APK instalado" (resposta do usuário). O sistema não sabe quando alguém
  desinstala, então vale quem já entrou pelo app num aparelho que segue ativo (não bloqueado nem removido);
- Bom dia às 07:50 (escolha do usuário; era a hora a partir da qual a saudação antiga saía), um aviso por pessoa com o
  nome dela. Fim de expediente às 17:00, um aviso para todos;
- no máximo uma vez por dia cada um: antes de enviar, confere no banco se o daquele dia já saiu. Religar não envia
  nada: o vigia (agendador, a cada minuto) só envia dentro do horário e se ainda não saiu no dia;
- se o computador estava desligado no horário, sai assim que o GALINT voltar dentro da janela (bom dia até 12:00, fim de
  expediente até 19:00, fim do plantão). Fora dela, aquele dia fica sem.
"""
from __future__ import annotations

import logging
import random
from datetime import datetime, time
from typing import Any

from ..extensions import db
from ..models import Device, DeviceSession, GalintNotifyMessage, Usuario
from ..utils.time_service import TimeService
from .galint_notify_service import GalintNotifyService

logger = logging.getLogger(__name__)

CATEGORIA_BOM_DIA = "bom_dia"
# Mesma categoria do fim de expediente que vinha do Telegram: a conferência do dia enxerga os dois.
CATEGORIA_FIM = "end_of_workday"

JANELAS: dict[str, tuple[time, time]] = {
    CATEGORIA_BOM_DIA: (time(7, 50), time(12, 0)),
    CATEGORIA_FIM: (time(17, 0), time(19, 0)),
}

# Contas de teste e o administrador padrão (recriado pelo ensure_default_admin) não recebem.
CONTAS_FORA = {"0000000000000", "9999999999991"}

MENSAGENS_FIM = [
    ("🎉 Fim de Expediente! 🎉", "Parabéns por mais um dia de trabalho! 💪\nDescanse bem, você merece! 🌟\n\nAté amanhã! 👋"),
    ("⏰ 17h - Hora de Descansar! ⏰", "Missão cumprida! 🏆\nAproveite seu merecido descanso. 😊\n\nNos vemos amanhã com energia renovada! 🚀"),
    ("✨ Expediente Encerrado! ✨", "Mais um dia de sucesso! 🎯\nHora de recarregar as energias! ⚡\n\nTenha uma excelente noite! 🌙"),
    ("🌟 Fim do Dia de Trabalho! 🌟", "Você fez a diferença hoje! 💼\nDescanse, relaxe e volte com tudo amanhã! 💚\n\nAté logo! 👋"),
    ("🎊 17h00 - Hora de Ir! 🎊", "Excelente trabalho hoje! 👏\nSeu esforço é reconhecido e valorizado! 🏅\n\nAproveite seu tempo livre! 🎈"),
]


def destinatarios() -> list[str]:
    """Quem já entrou pelo app num aparelho que segue ativo."""
    linhas = (
        db.session.query(DeviceSession.user_id)
        .join(Device, Device.id == DeviceSession.device_id)
        .join(Usuario, Usuario.matricula == DeviceSession.user_id)
        .filter(Device.status == "active", Device.deleted_at.is_(None), Usuario.excluido_em.is_(None))
        .distinct()
        .all()
    )
    return sorted({linha[0] for linha in linhas if linha[0] and linha[0] not in CONTAS_FORA})


def _ja_saiu_hoje(categoria: str, agora: datetime) -> bool:
    inicio_do_dia = datetime.combine(agora.date(), time(0, 0))
    return (
        db.session.query(GalintNotifyMessage.id)
        .filter(GalintNotifyMessage.category == categoria, GalintNotifyMessage.created_at >= inicio_do_dia)
        .first()
        is not None
    )


def _primeiro_nome(nome: str | None) -> str:
    partes = str(nome or "").split()
    return partes[0].upper() if partes else "AMIGO"


def _enviar_bom_dia(dia: str, pessoas: list[str]) -> int:
    nomes = dict(db.session.query(Usuario.matricula, Usuario.nome).filter(Usuario.matricula.in_(pessoas)).all())
    enviados = 0
    for matricula in pessoas:
        resultado = GalintNotifyService.deliver_message(
            recipient_ids=[matricula],
            title=f"☀️ Bom dia, {_primeiro_nome(nomes.get(matricula))}!",
            body="Que seu dia seja uma benção. O almoxarifado está aberto!",
            category=CATEGORIA_BOM_DIA,
            message_type="info",
            payload={"origem": "avisos_diarios", "dia": dia},
        )
        enviados += 1 if resultado.get("success") else 0
    return enviados


def _enviar_fim(dia: str, pessoas: list[str]) -> int:
    titulo, corpo = random.choice(MENSAGENS_FIM)
    resultado = GalintNotifyService.deliver_message(
        recipient_ids=pessoas,
        title=titulo,
        body=corpo,
        category=CATEGORIA_FIM,
        message_type="info",
        payload={"origem": "avisos_diarios", "dia": dia},
    )
    return len(pessoas) if resultado.get("success") else 0


def enviar_avisos_do_horario(agora: datetime | None = None) -> dict[str, Any]:
    """Chamado pelo agendador a cada minuto. Envia o bom dia ou o fim de expediente se for a hora e se ainda não saiu."""
    agora = TimeService.as_db_naive(agora) if agora is not None else TimeService.now_db()
    dia = agora.date().isoformat()
    feito: dict[str, Any] = {}
    for categoria, (de, ate) in JANELAS.items():
        if not (de <= agora.time() < ate) or _ja_saiu_hoje(categoria, agora):
            continue
        pessoas = destinatarios()
        if not pessoas:
            logger.info("Avisos diários: ninguém entrou pelo app ainda; %s não enviado.", categoria)
            continue
        enviar = _enviar_bom_dia if categoria == CATEGORIA_BOM_DIA else _enviar_fim
        feito[categoria] = enviar(dia, pessoas)
        logger.info("Avisos diários: %s de %s para %d pessoa(s).", categoria, dia, feito[categoria])
    return feito
