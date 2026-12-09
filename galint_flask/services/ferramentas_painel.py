"""Ferramentas numa página só (01/12/2026).

Pedido do usuário: "fazer um levantamento sobre o kit de ferramentas, auditoria e em reparo, e fazer uma única página
que englobe todas as informações, o mais sucinto e breve possível, no mesmo design da página de documentos".

Central de Kits e Auditar Ferramentas mostravam a mesma pessoa (colaborador com ferramenta) por dois ângulos: o kit
(bolsa-chave, permanentes, diárias, atrasos, valor, último movimento) e a custódia (dias da ferramenta mais antiga,
alertas). Aqui as duas viram uma linha por matrícula. Em reparo e perdas/quebras vêm dos serviços de sempre.
Este módulo só lê: as ações continuam nas rotas de cada parte (associação do kit, devolução, reparo, relatórios).
"""
from __future__ import annotations

import unicodedata
from typing import Any

from sqlalchemy import func

from ..extensions import db
from ..models import InventarioEvento
from ..utils.time_service import TimeService
from .central_kits_service import central_kits_service
from .reparo_service import reparo_service
from .tool_custody_service import tool_custody_service

ABAS = ("colaboradores", "reparo", "perdas", "custodia")  # custodia: services/custodia_ferramentas.py (07/12/2026)
CUSTODIAS = ("todos", "permanente", "diaria")


def _norm(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _iso(valor: Any) -> str | None:
    if not valor:
        return None
    return valor.isoformat() if hasattr(valor, "isoformat") else str(valor)


def _custodia(employees: list[dict[str, Any]]) -> dict[str, Any]:
    today_start = TimeService.now_db().replace(hour=0, minute=0, second=0, microsecond=0)
    devolucoes_hoje = (
        db.session.query(func.count(InventarioEvento.id_evento))
        .filter(
            InventarioEvento.tipo.in_(["devolucao_ferramenta", "devolucao_material"]),
            InventarioEvento.data_evento >= today_start,
        )
        .scalar()
    ) or 0
    return {
        "colaboradores": len(employees),
        "ferramentas": sum(int(e.get("total_ferramentas") or 0) for e in employees),
        "alertas": sum(int(e.get("alerts_count") or 0) for e in employees),
        "devolucoes_hoje": int(devolucoes_hoje),
    }


def resumo(
    employees: list[dict[str, Any]] | None = None, *, perdas: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Números da faixa de cima (custódia, reparo, perdas e quebras)."""
    if employees is None:
        employees = tool_custody_service.get_all_employees_with_tools()
    if perdas is None:
        perdas = perdas_e_quebras()
    custodia = _custodia(employees)
    reparo = reparo_service.get_estatisticas()
    return {
        **custodia,
        "reparo_abertos": int(reparo.get("abertos") or 0),
        "reparo": reparo,
        "perdas": len(perdas),
        "perdas_valor": round(sum(float(row.get("valor_total") or 0.0) for row in perdas), 2),
    }


def colaboradores(
    *,
    busca: str = "",
    grupo: str = "todos",
    custodia: str = "todos",
    so_pendencias: bool = False,
    employees: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Uma linha por colaborador com ferramenta: kit (Central de Kits) + custódia (Auditar Ferramentas)."""
    custodia = custodia if custodia in CUSTODIAS else "todos"
    if employees is None:
        employees = tool_custody_service.get_all_employees_with_tools()
    dashboard = central_kits_service.get_dashboard(
        search=busca, group_filter=grupo or "todos", custody_filter=custodia, alert_only=so_pendencias
    )
    por_matricula = {str(e.get("matricula")): e for e in employees}
    linhas: list[dict[str, Any]] = []
    vistos: set[str] = set()

    for kit in dashboard["kits"]:
        matricula = str(kit.get("matricula"))
        vistos.add(matricula)
        emp = por_matricula.get(matricula) or {}
        bolsa = kit.get("bolsa_chave") or {}
        linhas.append({
            "matricula": matricula,
            "nome": kit.get("nome"),
            "grupo": kit.get("group") or kit.get("setor"),
            "setor": kit.get("setor"),
            "bolsa": bolsa.get("descricao") if kit.get("has_bolsa_chave") else None,
            "permanentes": int(kit.get("permanent_count") or 0),
            "diarias": int(kit.get("temporary_count") or 0),
            "dias_mais_antiga": emp.get("days_oldest"),
            "pendencias": max(int(kit.get("overdue_count") or 0), int(emp.get("alerts_count") or 0)),
            "ocorrencias": int(kit.get("critical_occurrences") or 0),
            "valor": float(kit.get("total_value") or 0.0),
            "ultimo_movimento": kit.get("last_movement_label"),
            "ultimo_movimento_em": _iso(kit.get("last_movement")),
            "tem_kit": True,
            "tem_custodia": bool(emp),
        })

    # Quem tem ferramenta em custódia mas não entra na Central de Kits (setor fora dos kits, por exemplo).
    # Sem grupo próprio: só aparece quando o filtro de grupo está em "todos".
    if (grupo or "todos") == "todos":
        termo = _norm(busca)
        for matricula, emp in por_matricula.items():
            if matricula in vistos:
                continue
            if termo and termo not in _norm(emp.get("nome")) and termo not in _norm(matricula):
                continue
            if custodia == "permanente" and not emp.get("has_permanente"):
                continue
            if custodia == "diaria" and not emp.get("has_temporaria"):
                continue
            if so_pendencias and not emp.get("has_alerts"):
                continue
            linhas.append({
                "matricula": matricula,
                "nome": emp.get("nome"),
                "grupo": emp.get("setor"),
                "setor": emp.get("setor"),
                "bolsa": None,
                "permanentes": int(emp.get("total_permanente") or 0),
                "diarias": int(emp.get("total_temporaria") or 0),
                "dias_mais_antiga": emp.get("days_oldest"),
                "pendencias": int(emp.get("alerts_count") or 0),
                "ocorrencias": 0,
                "valor": None,
                "ultimo_movimento": None,
                "tem_kit": False,
                "tem_custodia": True,
            })

    linhas.sort(key=lambda linha: (-int(linha["pendencias"] or 0), _norm(linha["nome"])))
    return {
        "linhas": linhas,
        "grupos": dashboard["groups"],
        "valor_total": round(sum(float(linha["valor"] or 0.0) for linha in linhas), 2),
        "bolsas": sum(1 for linha in linhas if linha["bolsa"]),
    }


def _fotos_por_matricula() -> dict[str, str]:
    """Fotos de static/uploads/funcionarios lidas de uma vez (a mais nova de cada matrícula), em vez de uma busca por linha."""
    pasta = tool_custody_service._employee_photo_folder()
    escolhidas: dict[str, tuple[float, str]] = {}
    for arquivo in pasta.iterdir():
        if not arquivo.is_file():
            continue
        data = arquivo.stat().st_mtime
        atual = escolhidas.get(arquivo.stem)
        if atual is None or data > atual[0]:
            escolhidas[arquivo.stem] = (data, "/".join([*tool_custody_service._EMPLOYEE_PHOTO_DIR, arquivo.name]))
    return {matricula: caminho for matricula, (_data, caminho) in escolhidas.items()}


def equipe(*, employees: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Usuários e Ferramentas numa lista só (09/12/2026): uma linha por pessoa ativa, com o cadastro e a custódia.

    Pedido do usuário: "quando vou em usuários e clico em um usuário ele abre a página de ferramentas. temos que
    centralizar isso. concentrar usuários e ferramentas em uma única página, altamente gerencial e dinâmica, que seja de
    fácil entendimento visual e sem excessos de verbosidade". Quem não tem ferramenta também aparece (era só em
    Usuários); filtros e ordem ficam na tela (templates/ferramentas/_equipe.html).
    """
    from ..models import Usuario
    from . import avatares

    painel = colaboradores(employees=employees)
    por_matricula = {str(linha["matricula"]): linha for linha in painel["linhas"]}
    fotos = _fotos_por_matricula()
    linhas: list[dict[str, Any]] = []
    for usuario in Usuario.ativos().order_by(Usuario.nome).all():
        matricula = str(usuario.matricula)
        custodia = por_matricula.get(matricula) or {}
        foto = fotos.get(matricula)
        avatar = None if foto else avatares.do_usuario(usuario)
        permanentes = int(custodia.get("permanentes") or 0)
        diarias = int(custodia.get("diarias") or 0)
        pendencias = int(custodia.get("pendencias") or 0)
        ultimo = custodia.get("ultimo_movimento")
        linhas.append({
            "matricula": matricula,
            "nome": usuario.nome,
            "cargo": (usuario.cargo or "").strip(),
            "setor": (usuario.setor or "").strip(),
            "foto": foto or avatar,
            # 09/12/2026: todo mundo tem avatar (o do setor, se ninguém escolheu); "sem foto" = sem foto de verdade.
            "sem_foto": not foto,
            "iniciais": tool_custody_service._build_employee_initials(usuario.nome),
            "admin": bool(usuario.is_admin),
            "padrao": bool(usuario.is_standard),
            "app_so_retirada": bool(getattr(usuario, "app_so_retirada", 0)),
            "altera_estoque": bool(getattr(usuario, "pode_ajustar_estoque", 0)),
            "envia_nf": bool(getattr(usuario, "pode_enviar_nf", 0)),
            "plantao": f"{usuario.plantao_inicio}–{usuario.plantao_fim}" if usuario.plantao_inicio and usuario.plantao_fim else None,
            "permanentes": permanentes,
            "diarias": diarias,
            "ferramentas": permanentes + diarias,
            "pendencias": pendencias,
            "ocorrencias": int(custodia.get("ocorrencias") or 0),
            "dias_mais_antiga": custodia.get("dias_mais_antiga"),
            "valor": float(custodia["valor"]) if custodia.get("valor") else None,
            "ultimo_movimento": ultimo if ultimo and custodia.get("ultimo_movimento_em") else None,
            "ultimo_movimento_em": custodia.get("ultimo_movimento_em"),
            "bolsa": custodia.get("bolsa"),
            "tem_kit": bool(custodia.get("tem_kit")),
            "situacao": "pendencia" if pendencias else ("diaria" if diarias else ("permanente" if permanentes else "livre")),
        })
    return {
        "linhas": linhas,
        "setores": sorted({linha["setor"] for linha in linhas if linha["setor"]}, key=_norm),
        "total": len(linhas),
        "com_ferramenta": sum(1 for linha in linhas if linha["ferramentas"]),
        "pendencias": sum(1 for linha in linhas if linha["pendencias"]),
        "ferramentas": sum(linha["ferramentas"] for linha in linhas),
        "valor_total": round(sum(linha["valor"] or 0.0 for linha in linhas), 2),
        "sem_foto": sum(1 for linha in linhas if linha["sem_foto"]),
    }


def reparos(*, busca: str = "", status: str | None = None, so_abertos: bool = False) -> list[Any]:
    if busca:
        return reparo_service.buscar_reparos(busca, limit=100)
    return reparo_service.listar_reparos(status=status or None, apenas_abertos=so_abertos, limit=100)


def perdas_e_quebras() -> list[dict[str, Any]]:
    return tool_custody_service.list_lost_broken_tools(limit=500)
