"""Dashboard routes."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import csv
import io
from random import sample
from typing import Any

from flask import Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..services.analytics_service import analytics_service
from ..services import dashboard_destaques
from ..services.category_catalog import category_catalog_service
from ..services.inventory import inventory_service
from ..extensions import db
from ..models import Entrada
from ..utils.navegacao import abriu_no_navegador
from ..utils.report_branding import get_company_header_lines
from ..utils.time_service import TimeService
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

blueprint = Blueprint("dashboard", __name__)

_DASHBOARD_MONTH_NAMES = (
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
)

# Cartão do relógio (01/12/2026, pedido do usuário: "o relógio de um lado, no outro o mês e a data, e esse
# iconezinho do mês bem personalizado"): ícone, assunto e cor de cada mês. Única lista: o servidor desenha e o
# script do relógio usa a mesma (antes o navegador trocava o ícone por outro de uma segunda lista).
_DASHBOARD_MONTH_THEMES = (
    {"abbr": "JAN", "icon": "🏖️", "note": "Verão", "color": "#f59e0b"},
    {"abbr": "FEV", "icon": "🎭", "note": "Carnaval", "color": "#a855f7"},
    {"abbr": "MAR", "icon": "🌧️", "note": "Águas de março", "color": "#0ea5e9"},
    {"abbr": "ABR", "icon": "🐣", "note": "Páscoa", "color": "#f97316"},
    {"abbr": "MAI", "icon": "💐", "note": "Mês das mães", "color": "#ec4899"},
    {"abbr": "JUN", "icon": "🌽", "note": "Festa junina", "color": "#eab308"},
    {"abbr": "JUL", "icon": "🧣", "note": "Inverno", "color": "#38bdf8"},
    {"abbr": "AGO", "icon": "👔", "note": "Mês dos pais", "color": "#6366f1"},
    {"abbr": "SET", "icon": "🌻", "note": "Primavera", "color": "#84cc16"},
    {"abbr": "OUT", "icon": "🎀", "note": "Outubro Rosa", "color": "#db2777"},
    {"abbr": "NOV", "icon": "💙", "note": "Novembro Azul", "color": "#2563eb"},
    {"abbr": "DEZ", "icon": "🎄", "note": "Natal", "color": "#16a34a"},
)
_DASHBOARD_MONTH_ICONS = tuple(theme["icon"] for theme in _DASHBOARD_MONTH_THEMES)
_DASHBOARD_WEEKDAYS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")


def _require_admin() -> None:
    if not bool(getattr(current_user, "is_admin", False)):
        abort(403)


def _format_codigo_barra(value: object) -> str:
    if value is None:
        return "N/D"
    text = str(value).strip()
    if not text:
        return "N/D"
    return text[-4:] if len(text) >= 4 else text


def _build_dashboard_now_context() -> dict[str, Any]:
    now_local = TimeService.now_local()
    month_index = now_local.month - 1
    theme = _DASHBOARD_MONTH_THEMES[month_index]
    month_name = _DASHBOARD_MONTH_NAMES[month_index]
    return {
        "dashboard_now_iso": now_local.isoformat(),
        "dashboard_clock_display": now_local.strftime("%H:%M:%S"),
        "dashboard_month_name": month_name,
        "dashboard_month_icon": theme["icon"],
        "dashboard_month_theme": theme,
        "dashboard_day": f"{now_local.day:02d}",
        "dashboard_year": now_local.year,
        "dashboard_date_long": f"{_DASHBOARD_WEEKDAYS[now_local.weekday()]}, {now_local.day} de {month_name.lower()} de {now_local.year}",
        # Para o script do relógio trocar de mês/dia sem recarregar a página.
        "dashboard_calendar_js": {
            "months": list(_DASHBOARD_MONTH_NAMES),
            "themes": [dict(item) for item in _DASHBOARD_MONTH_THEMES],
            "weekdays": list(_DASHBOARD_WEEKDAYS),
        },
    }


def _categorias_contexto(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Linhas da "Distribuição por categoria" com até 2 fotos sorteadas por categoria."""
    category_summary: list[dict[str, Any]] = []
    for row in snapshot["category_summary"]:
        payload = dict(row)
        raw_photo_paths: list[str] = []
        for photo_path in row.get("photo_paths") or []:
            normalized_photo_path = str(photo_path or "").strip()
            if not normalized_photo_path:
                continue
            raw_photo_paths.append(normalized_photo_path)

        selected_photo_paths = sample(raw_photo_paths, min(2, len(raw_photo_paths))) if raw_photo_paths else []
        photo_urls = [
            url_for("static", filename=photo_path)
            for photo_path in selected_photo_paths
        ]
        payload["photo_urls"] = photo_urls
        category_summary.append(payload)
    return category_summary


def _dashboard_context(
    *,
    shared_view: bool = False,
    header_title: str | None = None,
    header_subtitle: str | None = None,
    tag_label: str | None = None,
) -> dict[str, Any]:
    snapshot = inventory_service.dashboard_snapshot()
    category_summary = _categorias_contexto(snapshot)
    resumo = snapshot["resumo"]
    total_quantity = snapshot["total_quantity"]
    competencia = date.today().strftime("%m-%Y")
    dashboard_now = _build_dashboard_now_context()
    total_entradas_registradas = db.session.query(Entrada.id_entrada).count()

    from ..services.entrada_report_service import entrada_report_service

    ultimo_ciclo = entrada_report_service.get_ultimo_ciclo_gerado()
    proximo_ciclo = ultimo_ciclo + 1
    entradas_necessarias = proximo_ciclo * entrada_report_service.CONTADOR_CICLO
    faltam_entradas = max(0, entradas_necessarias - total_entradas_registradas)
    progresso_pct = min(100, int((total_entradas_registradas % entrada_report_service.CONTADOR_CICLO) / entrada_report_service.CONTADOR_CICLO * 100))

    reports = [
        {
            "id": "falta",
            "label": "Produtos em falta",
            "description": "Itens com saldo abaixo do mínimo",
        },
        {
            "id": "perda",
            "label": "Produtos com perda",
            "description": "Eventos de inventário registrados como perda",
        },
        {
            "id": "avariado",
            "label": "Produtos avariados",
            "description": "Eventos registrados como avaria ou dano",
        },
    ]
    try:
        projection_cards = list((analytics_service.get_dashboard_payload().get("projection_cards") or []))
    except Exception:
        projection_cards = []

    # Saídas de hoje e quem mais retira material (01/12/2026), no lugar de Registros de entradas e Alertas de estoque.
    try:
        destaques = dashboard_destaques.destaques()
    except Exception:
        current_app.logger.exception("Falha ao montar os destaques do Dashboard.")
        destaques = {"saidas_hoje": None, "ranking": []}

    return {
        "destaques": destaques,
        "resumo": resumo,
        "competencia": competencia,
        "total_quantity": total_quantity,
        "total_entradas_registradas": total_entradas_registradas,
        "ultimo_ciclo_relatorio": ultimo_ciclo,
        "proximo_ciclo_relatorio": proximo_ciclo,
        "faltam_entradas": faltam_entradas,
        "progresso_relatorio_pct": progresso_pct,
        "reports": reports,
        "projection_cards": projection_cards,
        "category_summary": category_summary,
        "shared_view": shared_view,
        "header_title": header_title or f"Resumo Mensal de Estoque - {competencia}",
        "header_subtitle": header_subtitle or "Resumo Mensal do Estoque",
        "tag_label": tag_label or "Painel de Controle do Almoxarifado",
        "category_visual_catalog": category_catalog_service.list_visual_catalog(include_inactive=True),
        "live_feed_enabled": bool(current_app.config.get("FEATURE_LIVE_FEED_ENABLED", False)),
        **dashboard_now,
    }


@blueprint.get("/")
@login_required
def index():
    return render_template("dashboard/index.html", **_dashboard_context(shared_view=False))


@blueprint.get("/painel/destaques")
@login_required
def destaques_json():
    """Saídas de hoje e ranking do mês, para os cartões do Dashboard se atualizarem sozinhos (01/12/2026)."""
    return jsonify({"success": True, **dashboard_destaques.destaques()})


@blueprint.get("/painel/categorias")
@login_required
def categorias_palco():
    """Só o miolo da "Distribuição por categoria", com o estoque do momento (atualizado a cada minuto)."""
    snapshot = inventory_service.dashboard_snapshot()
    return render_template(
        "dashboard/_categorias_palco.html",
        category_summary=_categorias_contexto(snapshot),
        category_visual_catalog=category_catalog_service.list_visual_catalog(include_inactive=True),
    )


@blueprint.get("/projecoes-futuras", endpoint="projecoes_futuras")
@login_required
def future_rupture_projection_page():
    payload = analytics_service.get_dashboard_payload()
    cards = list(payload.get("projection_cards") or [])
    cards.sort(key=lambda card: (card.get("forecast_days") is None, card.get("forecast_days") or 999999, str(card.get("item") or "")))
    return render_template("dashboard/future_rupture_projection.html", projection_cards=cards)


@blueprint.get("/compartilhar/<token>")
def share(token: str):
    configured = current_app.config.get("DASHBOARD_SHARE_TOKEN")
    if not configured or token != configured:
        abort(404)
    return render_template("dashboard/index.html", **_dashboard_context(shared_view=True))


@blueprint.get("/rede-galint/<token>")
def rede_galint(token: str):
    configured = current_app.config.get("DASHBOARD_SHARE_TOKEN")
    if not configured or token != configured:
        abort(404)
    return render_template(
        "dashboard/index.html",
        **_dashboard_context(
            shared_view=True,
            header_title="Rede Galint",
            header_subtitle="Painel público do almoxarifado para acesso na rede interna",
            tag_label="Rede Galint",
        ),
    )


@blueprint.get("/saidas-feed")
@login_required
def saidas_feed():
    """Retorna as últimas saídas registradas para o feed de saídas."""
    if abriu_no_navegador(request):
        return redirect(url_for("dashboard.index"))

    if not bool(current_app.config.get("FEATURE_LIVE_FEED_ENABLED", False)):
        abort(404)

    cutoff = TimeService.now_db() - timedelta(days=14)
    registros = inventory_service.list_saidas_por_usuario(
        current_user.id,
        limit=25,
        data_inicial=cutoff,
    )
    itens: list[dict[str, Any]] = []
    for registro in registros:
        itens.append(
            {
                "id": registro.get("id"),
                "codigo": registro.get("codigo"),
                "descricao": registro.get("descricao"),
                "quantidade": registro.get("quantidade"),
                "data_iso": TimeService.isoformat_utc(registro.get("data")),
                "usuario": registro.get("usuario"),
                "matricula": registro.get("matricula"),
            }
        )
    return jsonify({"items": itens})


@blueprint.get("/api/custody/active")
@login_required
def custody_active():
    """Retorna apenas ferramentas temporárias ativas para o feed do dashboard."""
    # 16/12/2026: quem abre este endereço numa aba caía numa tela de código com a lista inteira em JSON. Erro que
    # originou: o usuário chegou a /api/custody/active pelo navegador e viu as 11 ferramentas em texto cru. Rota de
    # dados é para o script da página; navegação de documento vai para a aba Custódia Diária, que mostra o mesmo.
    if abriu_no_navegador(request):
        return redirect(url_for("ferramentas.index", aba="custodia"))

    from ..services.tool_custody_service import tool_custody_service
    itens = tool_custody_service.get_daily_custody_feed_items()
    for item in itens:
        foto_path = item.pop("foto_path", None)
        item["foto_url"] = url_for("static", filename=foto_path) if foto_path else None

    itens.sort(key=lambda item: item.get("data_retirada_iso") or "", reverse=True)
    itens = itens[:50]

    return jsonify({"items": itens, "total": len(itens)})


@blueprint.get("/clima")
@login_required
def clima():
    """O tempo da Zona Oeste para o cartão do relógio (17/12/2026, pedido do usuário).

    A página pergunta por aqui em vez de o servidor consultar na hora de desenhar o painel: o painel não pode
    ficar esperando a internet para abrir. Sem resposta do serviço, volta vazio e o cartão não mostra nada.
    """
    if abriu_no_navegador(request):
        return redirect(url_for("dashboard.index"))

    from ..services import previsao_tempo

    return jsonify(previsao_tempo.previsao() or {"locais": []})


def _build_report(tipo: str) -> tuple[str, list[str], list[list[Any]]]:
    # Esta função será movida para o service
    pass


@blueprint.get("/relatorio/<string:tipo>.csv")
@login_required
def download_report(tipo: str):
    try:
        filename, headers, rows = inventory_service.generate_report_csv(tipo)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(headers)
        writer.writerows(rows)
        buffer.seek(0)
        response = Response(buffer.getvalue(), mimetype="text/csv")
        response.headers["Content-Disposition"] = f"attachment; filename={filename}.csv"
        return response
    except ValueError:
        abort(404)


@blueprint.get("/relatorio/produtos-em-falta.xlsx")
@login_required
def download_low_stock_template():
    _require_admin()
    data = inventory_service.report_low_stock()
    headers = ["Descrição", "Marca/Fabricante", "Setor", "Qtd. Est.", "Código"]
    rows = [
        [
            item.get("descricao") or "",
            item.get("marca") or "",
            item.get("setor") or "",
            item.get("saldo_atual") or 0,
            _format_codigo_barra(item.get("codigo")),
        ]
        for item in data
    ]
    buffer = _build_table_report_pdf(
        title="Material em baixa no almoxarifado",
        subtitle="Itens com saldo abaixo do ponto esperado",
        headers=headers,
        rows=rows,
    )
    response = Response(
        buffer,
        mimetype="application/pdf",
    )
    response.headers[
        "Content-Disposition"
    ] = "attachment; filename=material-em-baixa-almoxarifado.pdf"
    return response


def _build_low_stock_workbook(items: list[dict[str, Any]]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Produtos em falta"
    total_columns = 5
    end_column = get_column_letter(total_columns)

    current_row = 1
    company_lines = get_company_header_lines()
    if company_lines:
        for idx, line in enumerate(company_lines):
            ws.merge_cells(f"A{current_row}:{end_column}{current_row}")
            cell = ws[f"A{current_row}"]
            cell.value = line
            cell.font = Font(bold=(idx == 0), size=20 if idx == 0 else 11)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.row_dimensions[current_row].height = 30 if idx == 0 else 18
            current_row += 1

    ws.merge_cells(f"A{current_row}:{end_column}{current_row}")
    title_cell = ws[f"A{current_row}"]
    title_cell.fill = PatternFill("solid", fgColor="0066CC")
    title_cell.font = Font(bold=True, color="FFFFFF")
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    title_cell.value = "MATERIAL EM BAIXA NO ALMOXARIFADO"
    ws.row_dimensions[current_row].height = 24
    current_row += 2

    headers = ["Descrição", "Marca/Fabricante", "Setor", "Qtd. Est.", "Código"]
    for col, header in enumerate(headers, start=1):
        ws.cell(row=current_row, column=col, value=header)
    header_fill = PatternFill("solid", fgColor="FDE047")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=current_row, column=col)
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    current_row += 1

    for item in items:
        codigo_display = _format_codigo_barra(item.get("codigo"))
        row = [
            item.get("descricao"),
            item.get("marca"),
            item.get("setor"),
            item.get("saldo_atual"),
            codigo_display,
        ]
        for col_idx, value in enumerate(row, start=1):
            ws.cell(row=current_row, column=col_idx, value=value)
        row_idx = current_row
        for col in range(1, len(headers) + 1):
            col_cell = ws.cell(row=row_idx, column=col)
            col_cell.border = thin_border
            col_cell.alignment = Alignment(horizontal="left", vertical="top")

        current_row += 1

    column_widths = [45, 25, 20, 12, 8]
    for idx, width in enumerate(column_widths, start=1):
        column_letter = get_column_letter(idx)
        ws.column_dimensions[column_letter].width = width

    return wb


def _build_event_report_workbook(
    *,
    title: str,
    subtitle: str,
    headers: list[str],
    rows: list[list[Any]],
    column_widths: list[int] | None = None,
) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = subtitle
    total_columns = len(headers)
    if total_columns == 0:
        return wb
    end_column = get_column_letter(total_columns)
    current_row = 1
    company_lines = get_company_header_lines()
    if company_lines:
        for idx, line in enumerate(company_lines):
            ws.merge_cells(f"A{current_row}:{end_column}{current_row}")
            cell = ws[f"A{current_row}"]
            cell.value = line
            cell.font = Font(bold=(idx == 0), size=18 if idx == 0 else 11)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.row_dimensions[current_row].height = 28 if idx == 0 else 18
            current_row += 1

    ws.merge_cells(f"A{current_row}:{end_column}{current_row}")
    ws[f"A{current_row}"] = title
    ws[f"A{current_row}"].font = Font(bold=True, size=18)
    ws[f"A{current_row}"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[current_row].height = 30
    current_row += 1

    ws.merge_cells(f"A{current_row}:{end_column}{current_row}")
    ws[f"A{current_row}"] = subtitle
    ws[f"A{current_row}"].alignment = Alignment(horizontal="center")
    ws.row_dimensions[current_row].height = 20
    current_row += 2

    header_row = current_row
    for column_idx, header in enumerate(headers, start=1):
        ws.cell(row=header_row, column=column_idx, value=header)
    header_fill = PatternFill("solid", fgColor="FDE047")
    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )
    for column_idx in range(1, total_columns + 1):
        cell = ws.cell(row=header_row, column=column_idx)
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    data_row = header_row + 1
    for row_data in rows:
        for column_idx, value in enumerate(row_data, start=1):
            ws.cell(row=data_row, column=column_idx, value=value)
        row_idx = data_row
        for column_idx in range(1, total_columns + 1):
            column_cell = ws.cell(row=row_idx, column=column_idx)
            column_cell.border = thin_border
            column_cell.alignment = Alignment(horizontal="left", vertical="top")
        data_row += 1

    widths = column_widths or [20] * total_columns
    for idx, width in enumerate(widths[:total_columns], start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    return wb


def _build_table_report_pdf(
    *,
    title: str,
    subtitle: str,
    headers: list[str],
    rows: list[list[Any]],
) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=0.5 * cm,
        rightMargin=0.5 * cm,
        topMargin=0.5 * cm,
        bottomMargin=0.5 * cm,
        title=title,
        author="GALINT",
    )
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    title_style.alignment = 1
    title_style.fontSize = 16
    subtitle_style = styles["Normal"]
    subtitle_style.alignment = 1
    body_style = styles["BodyText"]
    body_style.fontSize = 7
    body_style.leading = 8

    story = []
    for line in get_company_header_lines():
        story.append(Paragraph(str(line), subtitle_style))
    story.append(Spacer(1, 0.15 * cm))
    story.append(Paragraph(title, title_style))
    story.append(Paragraph(subtitle, subtitle_style))
    story.append(Spacer(1, 0.3 * cm))

    table_data: list[list[Any]] = [headers]
    for row in rows:
        table_data.append([
            Paragraph(("" if value is None else str(value)).replace("\n", "<br/>"), body_style)
            for value in row
        ])

    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


@blueprint.get("/relatorio/perdas.xlsx")
@login_required
def download_loss_template():
    _require_admin()
    dados = inventory_service.report_inventory_events("perda")
    headers = ["Data", "Código", "Tipo", "Quantidade", "Responsável", "Descrição"]
    rows = [
        [
            registro["data"].isoformat() if registro.get("data") else "",
            _format_codigo_barra(registro.get("codigo")),
            registro.get("tipo", ""),
            registro.get("quantidade", 0),
            registro.get("responsavel", ""),
            registro.get("descricao", ""),
        ]
        for registro in dados
    ]
    buffer = _build_table_report_pdf(
        title="Produtos com perda",
        subtitle="Eventos de inventário registrados como perda",
        headers=headers,
        rows=rows,
    )
    response = Response(
        buffer,
        mimetype="application/pdf",
    )
    response.headers["Content-Disposition"] = "attachment; filename=produtos-com-perda.pdf"
    return response


@blueprint.get("/relatorio/avariados.xlsx")
@login_required
def download_avariados_template():
    _require_admin()
    dados = inventory_service.report_inventory_events("avari")
    headers = ["Data", "Código", "Tipo", "Quantidade", "Responsável", "Descrição"]
    rows = [
        [
            registro["data"].isoformat() if registro.get("data") else "",
            _format_codigo_barra(registro.get("codigo")),
            registro.get("tipo", ""),
            registro.get("quantidade", 0),
            registro.get("responsavel", ""),
            registro.get("descricao", ""),
        ]
        for registro in dados
    ]
    buffer = _build_table_report_pdf(
        title="Produtos avariados",
        subtitle="Eventos registrados como avaria ou dano",
        headers=headers,
        rows=rows,
    )
    response = Response(
        buffer,
        mimetype="application/pdf",
    )
    response.headers["Content-Disposition"] = "attachment; filename=produtos-avariados.pdf"
    return response


@blueprint.get("/api/timezone-sync")
@login_required
def timezone_sync():
    """Sincroniza o relógio com a API Google Time Zone.

    Parâmetros opcionais de query: lat (float), lng (float).
    Padrão quando omitidos: Brasília (-15.7942, -47.8822).

    Se ``GALINT_GOOGLE_MAPS_API_KEY`` estiver definido como variável de
    ambiente, consulta a API do Google e devolve ``utc_offset_seconds``
    (rawOffset + dstOffset, em segundos).  Caso contrário devolve apenas
    ``server_iso`` para que o front-end sincronize com o horário do servidor.
    """
    import json
    import os
    import time
    from urllib.parse import urlencode
    from urllib.request import Request as UrlRequest
    from urllib.request import urlopen

    lat_raw = request.args.get("lat", "").strip()
    lng_raw = request.args.get("lng", "").strip()
    try:
        lat = float(lat_raw) if lat_raw else -15.7942
        lng = float(lng_raw) if lng_raw else -47.8822
    except ValueError:
        return jsonify({"ok": False, "message": "Coordenadas inválidas."}), 400

    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        return jsonify({"ok": False, "message": "Coordenadas fora do intervalo permitido."}), 400

    api_key = os.environ.get("GALINT_GOOGLE_MAPS_API_KEY", "").strip()
    now_local = TimeService.now_local()
    utc_offset_seconds = None
    timezone_id = None
    timezone_name = None

    if api_key:
        try:
            params = urlencode({
                "location": f"{lat:.6f},{lng:.6f}",
                "timestamp": int(time.time()),
                "key": api_key,
            })
            url = f"https://maps.googleapis.com/maps/api/timezone/json?{params}"
            with urlopen(UrlRequest(url), timeout=5) as resp:
                data = json.loads(resp.read(4096).decode())
            if data.get("status") == "OK":
                utc_offset_seconds = int(data["rawOffset"]) + int(data["dstOffset"])
                timezone_id = data.get("timeZoneId")
                timezone_name = data.get("timeZoneName")
        except Exception:
            current_app.logger.exception("Falha ao consultar Google Time Zone API")

    return jsonify({
        "ok": True,
        "server_iso": now_local.isoformat(),
        "utc_offset_seconds": utc_offset_seconds,
        "timezone_id": timezone_id,
        "timezone_name": timezone_name,
    })
