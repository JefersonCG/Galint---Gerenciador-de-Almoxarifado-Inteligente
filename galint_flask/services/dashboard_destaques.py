"""Destaques do Dashboard (01/12/2026): saídas de hoje e quem mais retira material no mês.

Pedido do usuário: no lugar de "Registros de entradas" e "Alertas de estoque", "um card contando as saídas do dia" e
"o colaborador que mais retira material, passando (1º, 2º...), igual a gente tem no segundo monitor". A conta do
ranking é a do Painel Espelho (MirrorInsightsService: retiradas do mês por colaborador, empate pela mais recente),
só com material: ferramenta tem custódia própria (Ferramentas). O banco grava a hora de São Paulo (TimeService.now_db).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from flask import url_for
from sqlalchemy import func, or_

from ..extensions import db
from ..models import Item, Saida, Usuario
from ..utils.time_service import TimeService
from .tool_custody_service import ToolCustodyService


def _inicio_do_dia(momento: datetime) -> datetime:
    return momento.replace(hour=0, minute=0, second=0, microsecond=0)


def _contagem(inicio: datetime, fim: datetime) -> tuple[int, int, int, datetime | None]:
    total, colaboradores, itens, ultima = (
        db.session.query(
            func.count(Saida.id_saida),
            func.count(func.distinct(Saida.matricula)),
            func.count(func.distinct(Saida.codigo_item)),
            func.max(Saida.data_saida),
        )
        .filter(Saida.data_saida >= inicio, Saida.data_saida < fim)
        .one()
    )
    return int(total or 0), int(colaboradores or 0), int(itens or 0), ultima


def saidas_hoje(agora: datetime | None = None) -> dict[str, Any]:
    agora = agora or TimeService.now_db()
    hoje = _inicio_do_dia(agora)
    total, colaboradores, itens, ultima = _contagem(hoje, hoje + timedelta(days=1))
    ontem, _, _, _ = _contagem(hoje - timedelta(days=1), hoje)
    return {
        "total": total,
        "colaboradores": colaboradores,
        "itens": itens,
        "ultima": ultima.strftime("%H:%M") if ultima else None,
        "ontem": ontem,
    }


def _iniciais(nome: str) -> str:
    partes = [parte for parte in str(nome or "").split() if parte[:1].isalpha()]
    if not partes:
        return "?"
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


def _foto_url(matricula: str | None) -> str | None:
    if not matricula:
        return None
    caminho = ToolCustodyService.get_employee_photo_path(matricula)
    if not caminho:
        return None
    try:
        return url_for("static", filename=caminho)
    except RuntimeError:
        return None


def ranking_retiradas(limite: int = 5, agora: datetime | None = None) -> list[dict[str, Any]]:
    """Quem mais retirou material no mês corrente (1º ao `limite`º)."""
    agora = agora or TimeService.now_db()
    inicio_mes = _inicio_do_dia(agora).replace(day=1)
    retiradas = func.count(Saida.id_saida)
    linhas = (
        db.session.query(Usuario.matricula, Usuario.nome, retiradas.label("retiradas"), func.max(Saida.data_saida).label("ultima"))
        .join(Saida, Saida.matricula == Usuario.matricula)
        .outerjoin(Item, Item.codigo_item == Saida.codigo_item)
        .filter(Saida.data_saida >= inicio_mes)
        .filter(or_(Item.categoria.is_(None), func.lower(Item.categoria).notlike("%ferrament%")))
        .group_by(Usuario.matricula, Usuario.nome)
        .order_by(retiradas.desc(), func.max(Saida.data_saida).desc())
        .limit(max(1, int(limite)))
        .all()
    )
    return [
        {
            "posicao": posicao,
            "matricula": linha.matricula,
            "nome": (linha.nome or linha.matricula or "Colaborador").strip(),
            "iniciais": _iniciais(linha.nome or linha.matricula),
            "retiradas": int(linha.retiradas or 0),
            "foto_url": _foto_url(linha.matricula),
        }
        for posicao, linha in enumerate(linhas, start=1)
    ]


def destaques(agora: datetime | None = None) -> dict[str, Any]:
    agora = agora or TimeService.now_db()
    return {"saidas_hoje": saidas_hoje(agora), "ranking": ranking_retiradas(agora=agora)}
