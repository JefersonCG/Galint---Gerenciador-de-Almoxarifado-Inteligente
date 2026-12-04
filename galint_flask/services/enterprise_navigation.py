from __future__ import annotations

from typing import Any

from flask import current_app, url_for


def _endpoint_exists(endpoint: str) -> bool:
    # 01/12/2026: rota de módulo em espera (Morador, Mensageria, Administração) conta como inexistente.
    from ..modulos_em_espera import endpoint_em_espera

    return endpoint in current_app.view_functions and not endpoint_em_espera(endpoint)


def _optional_url(endpoint: str, *, enabled: bool = True) -> str | None:
    if not enabled or not _endpoint_exists(endpoint):
        return None
    return url_for(endpoint)


def _item(label: str, href: str | None, icon: str, code: str, family: str, tone: str = "cyan") -> dict[str, str] | None:
    if not href:
        return None
    return {
        "label": label,
        "href": href,
        "icon": icon,
        "code": code,
        "family": family,
        "tone": tone,
    }


def _section(section_id: str, label: str, icon: str, collapse_id: str, items: list[dict[str, str] | None]) -> dict[str, Any] | None:
    visible_items = [item for item in items if item]
    if not visible_items:
        return None
    return {
        "id": section_id,
        "label": label,
        "icon": icon,
        "collapse_id": collapse_id,
        "items": visible_items,
    }


def build_enterprise_sections(*, is_admin: bool) -> list[dict[str, Any]]:
    sections = [
        _section(
            "condominio",
            "Condomínio",
            "bi-buildings",
            "enterpriseCondominioMenu",
            [
                _item("Dashboard Geral", _optional_url("condominium.admin_condominium_general_dashboard"), "bi-clipboard-data", "ADM-004", "Gestão", "cyan"),
                _item("Editor de Blocos", _optional_url("condominium.admin_condominium_blocks_editor"), "bi-building-gear", "ADM-000", "Estrutura", "cyan"),
                _item("Cadastro Mestre", _optional_url("condominium.admin_condominium_registry"), "bi-person-vcard", "ADM-001", "Cadastro", "cyan"),
                _item("Agendamentos", _optional_url("condominium.admin_condominium_schedule"), "bi-calendar2-week", "ADM-002", "Agenda", "amber"),
                _item("Prestadores", _optional_url("condominium.admin_service_providers"), "bi-building-check", "ADM-003", "Serviços", "green"),
                _item("Dossie Vivo", _optional_url("condominium.admin_condominium_dossier"), "bi-journal-richtext", "ADM-005", "Operação", "cyan"),
                _item("Portaria", _optional_url("condominium.admin_condominium_gatehouse"), "bi-door-open", "ADM-006", "Operação", "amber"),
                _item("Mensageria", _optional_url("condominium.admin_condominium_operations"), "bi-box-seam", "ADM-007", "Operação", "green"),
                _item("Portal do Morador", _optional_url("condominium_portal.login"), "bi-house-heart", "ADM-008", "Morador", "violet"),
            ],
        ),
        _section(
            "suprimentos",
            "Gestão de Suprimentos",
            "bi-briefcase-fill",
            "enterpriseSuprimentosMenu",
            [
                _item("Financeiro", _optional_url("inventory.valor_estoque"), "bi-cash-stack", "SUP-001", "Gestão", "green"),
                _item("Projeção", _optional_url("inventory.purchase_projection_page"), "bi-graph-up-arrow", "SUP-002", "Gestão", "green"),
                # 02/12/2026: Fornecedores = Laboratório de Lojas + Cadastrar fornecedor numa página só.
                _item("Fornecedores", _optional_url("inventory.fornecedores_page") or _optional_url("config.fornecedores"), "bi-shop", "SUP-003", "Fiscal", "amber"),
                _item("Documentos Fiscais", _optional_url("nf.nf_index", enabled=bool(current_app.config.get("FEATURE_NOTAS_ENABLED", True))), "bi-receipt", "SUP-004", "Fiscal", "amber"),
                _item("Laboratório de Lojas", None if _endpoint_exists("inventory.fornecedores_page") else _optional_url("inventory.lojas_lab"), "bi-shop", "SUP-005", "Operação", "cyan"),
            ],
        ),
        _section(
            "dashboard",
            "Dashboard",
            "bi-speedometer2",
            "enterpriseDashboardMenu",
            [
                _item("Resumo de Estoque", _optional_url("dashboard.index"), "bi-grid-1x2-fill", "DASH-001", "Leitura", "cyan"),
            ],
        ),
        _section(
            "ferramentas",
            "Ferramentas",
            "bi-tools",
            "enterpriseFerramentasMenu",
            [
                # Kits, custódia e reparo numa página só, com abas (01/12/2026).
                _item("Ferramentas", _optional_url("ferramentas.index"), "bi-tools", "FER-001", "Kits · Custódia · Reparo", "cyan"),
            ],
        ),
        _section(
            "power-bi",
            "Power BI",
            "bi-pie-chart-fill",
            "enterprisePowerBiMenu",
            [
                _item("Central Analítica", _optional_url("analytics.index"), "bi-bar-chart-line", "BI-001", "Analytics", "cyan"),
                _item("Financeiro", _optional_url("inventory.valor_estoque"), "bi-cash-stack", "BI-003", "Analytics", "green"),
                _item("Projeção", _optional_url("inventory.purchase_projection_page"), "bi-graph-up-arrow", "BI-004", "Analytics", "green"),
            ],
        ),
        _section(
            "sistema",
            "Sistema",
            "bi-sliders",
            "enterpriseSistemaMenu",
            [
                _item("Configurações", _optional_url("pages.config"), "bi-gear-fill", "SYS-000", "Sistema", "cyan"),
                _item("Checklist Final", _optional_url("pages.backup_final_checklist"), "bi-clipboard2-check", "SYS-005", "Core", "green"),
            ],
        ),
        _section(
            "operacao-tecnica",
            "Operação Técnica",
            "bi-terminal",
            "enterpriseOperacaoMenu",
            [
                # Rede e Telegram saíram das configurações; Backup e ConversionEngine viraram abas da mesma página (01/12/2026).
                _item("Backup e ConversionEngine", _optional_url("pages.config_backup"), "bi-database", "OPS-004", "Infra", "amber"),
            ],
        ),
        _section(
            "governanca",
            "Governança",
            "bi-shield-check",
            "enterpriseGovernancaMenu",
            [
                _item("Usuários", _optional_url("users.list_users"), "bi-people-fill", "GOV-001", "Acesso", "violet"),
                _item("Fornecedores", None if _endpoint_exists("inventory.fornecedores_page") else _optional_url("config.fornecedores"), "bi-building-add", "GOV-008", "Cadastro", "amber"),
            ],
        ),
    ]
    return [section for section in sections if section]
