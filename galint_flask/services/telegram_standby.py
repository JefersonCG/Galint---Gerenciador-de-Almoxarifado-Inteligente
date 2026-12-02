"""Telegram em espera (01/12/2026).

Pedido do usuário: "o Telegram não funcionará mais após o GALINT ficar no ar; deixe o Telegram em standby no código.
Usaremos o sistema de notificações do próprio GALINT para isso."

O código do Telegram fica inteiro, mas parado, enquanto GALINT_TELEGRAM_ATIVO não for "true" no .env:
- nada sai para a api.telegram.org: sem robô (polling), sem webhook, sem vigia, sem a saudação a cada religada, sem a
  fila de saída (outbox) e sem novas tentativas;
- o roteador de avisos (notification_router) não usa o canal Telegram, só o aviso interno (GalintNotify, o 🔔 do app e
  do site), que já recebia a cópia de saídas, entradas, movimentos e itens;
- o que ainda chamaria o Telegram direto (estoque baixo, alertas agendados, ferramentas, custódia, dano e conserto,
  fim do expediente, botão "avisar" do item...) vira aviso interno para a pessoa do GALINT ligada àquele chat
  (telegram_users.chat_id → matrícula). Mensagem para chat sem pessoa do GALINT fica só no log.

Para religar o Telegram: GALINT_TELEGRAM_ATIVO=true no .env e religar o GALINT.
"""
from __future__ import annotations

import html
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

_LIGADO = ("1", "true", "yes", "sim")
_TAG = re.compile(r"<[^>]+>")


def telegram_em_espera() -> bool:
    return os.environ.get("GALINT_TELEGRAM_ATIVO", "").strip().lower() not in _LIGADO


def resposta_em_espera(**extras: Any) -> dict[str, Any]:
    """O que as funções de rede do Telegram devolvem em espera (sem tentar a internet)."""
    return {"success": False, "standby": True, "error": "Telegram em espera (GALINT_TELEGRAM_ATIVO)", **extras}


def _texto_limpo(texto: str | None) -> str:
    sem_tags = _TAG.sub("", str(texto or "").replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n"))
    linhas = [linha.rstrip() for linha in html.unescape(sem_tags).splitlines()]
    limpo = "\n".join(linhas).strip()
    return re.sub(r"\n{3,}", "\n\n", limpo)


def _matriculas_do_chat(chat_id: str | int | None) -> list[str]:
    from ..models import TelegramUser

    chave = str(chat_id or "").strip()
    if not chave:
        return []
    linhas = TelegramUser.query.filter(TelegramUser.chat_id == chave).all()
    return sorted({linha.matricula for linha in linhas if getattr(linha, "matricula", None)})


def _aviso_com_a_mesma_chave(chave: str, categoria: str, matriculas: list[str]) -> int | None:
    """A fila do Telegram não repetia a mesma chave (idempotency_key); o aviso no lugar dela também não (02/12/2026).

    Erro que originou: o alerta de custódia usa a chave return_alert_4h:<janela de 4h>:chat:<chat>, mas em espera a chave
    só ia para o payload. Em 01/12/2026, duas religadas na mesma janela (13:53 e 14:23) geraram 12 avisos iguais.
    """
    from datetime import timedelta

    from ..extensions import db
    from ..models import GalintNotifyMessage, GalintNotifyRecipient
    from ..utils.time_service import TimeService

    candidatos = (
        db.session.query(GalintNotifyMessage)
        .join(GalintNotifyRecipient, GalintNotifyRecipient.message_id == GalintNotifyMessage.id)
        .filter(
            GalintNotifyMessage.category == str(categoria or "telegram")[:80],
            GalintNotifyMessage.created_at >= TimeService.now_db() - timedelta(days=2),
            GalintNotifyRecipient.matricula.in_(matriculas),
        )
        .all()
    )
    for mensagem in candidatos:
        if (mensagem.payload or {}).get("chave") == chave:
            return mensagem.id
    return None


def aviso_no_lugar_do_telegram(
    chat_id: str | int | None,
    texto: str | None,
    *,
    categoria: str = "telegram",
    chave: str | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    """Grava como aviso interno (GalintNotify) a mensagem que iria para o chat do Telegram.

    `commit=False` (a fila de saída chamada no meio de uma gravação): só adiciona na sessão; quem chamou grava junto.
    """
    from ..extensions import db
    from ..models import GalintNotifyMessage, GalintNotifyRecipient

    corpo = _texto_limpo(texto)
    matriculas = _matriculas_do_chat(chat_id)
    if not corpo or not matriculas:
        logger.info("Telegram em espera: mensagem para o chat %s sem pessoa do GALINT ligada; não virou aviso.", chat_id)
        return {"success": True, "standby": True, "aviso": None}
    repetido = _aviso_com_a_mesma_chave(chave, categoria, matriculas) if chave else None
    if repetido is not None:
        return {"success": True, "standby": True, "aviso": repetido, "duplicado": True, "matriculas": matriculas}
    linhas = corpo.split("\n", 1)
    titulo = linhas[0].strip()[:200] or "Aviso do GALINT"
    resto = linhas[1].strip() if len(linhas) > 1 else ""
    mensagem = GalintNotifyMessage(
        category=str(categoria or "telegram")[:80],
        message_type="info",
        title=titulo,
        body=resto or titulo,
        payload={"origem": "telegram_em_espera", **({"chave": chave} if chave else {})},
    )
    db.session.add(mensagem)
    db.session.flush()
    db.session.add_all([GalintNotifyRecipient(message_id=mensagem.id, matricula=m, status="unread") for m in matriculas])
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return {"success": True, "standby": True, "aviso": mensagem.id, "matriculas": matriculas}
