"""Limite de tentativas de login (01/12/2026).

Preparação para o GALINT na internet (galint-almoxarifado.com.br, pelo Cloudflare Tunnel, como o Pipocas): 5 senhas
erradas em 15 minutos bloqueiam por 15 minutos a pessoa (matrícula) e o endereço de quem tenta. Vale para o login do
site e o do app, nos dois processos (rede local e publicado), com as mesmas chaves no banco (tabela login_tentativas).

O endereço: no processo publicado, o IP real do visitante vem no cabeçalho da Cloudflare (GALINT_IP_HEADER =
CF-Connecting-IP, definido pelo run_publico.py); na rede local, o endereço da conexão.

Também no processo publicado: as contas de teste/padrão da lista GALINT_PUBLICO_MATRICULAS_BLOQUEADAS (padrão:
"Administrador" 0000000000000 e "Admin Test" 9999999999991) não entram pela internet.
"""
from __future__ import annotations

import os
from datetime import timedelta

from flask import current_app, request

from ..extensions import db
from ..models import LoginTentativa
from ..utils.time_service import TimeService

LIMITE = 5
JANELA = timedelta(minutes=15)
BLOQUEIO = timedelta(minutes=15)
MATRICULAS_BLOQUEADAS_PADRAO = "0000000000000,9999999999991"


def ip_do_cliente() -> str:
    cabecalho = (os.environ.get("GALINT_IP_HEADER") or "").strip()
    if cabecalho:
        valor = (request.headers.get(cabecalho) or "").split(",")[0].strip()
        if valor:
            return valor
    return str(request.remote_addr or "").strip() or "desconhecido"


def _chaves(matricula: str | None) -> list[str]:
    chaves = [f"ip:{ip_do_cliente()}"]
    if matricula:
        chaves.append(f"pessoa:{str(matricula).strip()}")
    return chaves


def minutos_de_bloqueio(matricula: str | None) -> int:
    """Minutos que faltam do bloqueio (0 = pode tentar)."""
    agora = TimeService.now_db()
    restante = timedelta(0)
    for chave in _chaves(matricula):
        linha = db.session.get(LoginTentativa, chave)
        if linha and linha.bloqueado_ate and linha.bloqueado_ate > agora:
            restante = max(restante, linha.bloqueado_ate - agora)
    return int(restante.total_seconds() // 60) + (1 if restante.total_seconds() % 60 else 0)


def registrar_falha(matricula: str | None) -> None:
    agora = TimeService.now_db()
    for chave in _chaves(matricula):
        linha = db.session.get(LoginTentativa, chave)
        if linha is None:
            linha = LoginTentativa(chave=chave, falhas=0)
            db.session.add(linha)
        if not linha.primeira_falha or agora - linha.primeira_falha > JANELA:
            linha.falhas = 0
            linha.primeira_falha = agora
        linha.falhas = int(linha.falhas or 0) + 1
        if linha.falhas >= LIMITE:
            linha.bloqueado_ate = agora + BLOQUEIO
            linha.falhas = 0
            linha.primeira_falha = None
    db.session.commit()


def registrar_sucesso(matricula: str | None) -> None:
    if not matricula:
        return
    linha = db.session.get(LoginTentativa, f"pessoa:{str(matricula).strip()}")
    if linha is not None:
        db.session.delete(linha)
        db.session.commit()


def conta_bloqueada_na_internet(matricula: str | None) -> bool:
    if not current_app.config.get("GALINT_PUBLICO") or not matricula:
        return False
    lista = os.environ.get("GALINT_PUBLICO_MATRICULAS_BLOQUEADAS", MATRICULAS_BLOQUEADAS_PADRAO)
    return str(matricula).strip() in {m.strip() for m in lista.split(",") if m.strip()}


def aviso_de_bloqueio(minutos: int) -> str:
    return f"Muitas tentativas erradas. Tente de novo em {minutos} minuto{'s' if minutos != 1 else ''}."
