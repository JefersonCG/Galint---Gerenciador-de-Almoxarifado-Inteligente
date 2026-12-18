"""Rotas para gerenciamento de ferramentas."""
from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path

from flask import Blueprint, current_app, flash, jsonify, redirect, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..mako_renderer import render_mako_template
from ..services.ferramentas import ferramentas_service
from ..services import item_lookup_service
from ..services.inventory import inventory_service
from ..services.operation_visual_payload import operation_visual_payload_service
from ..services.tool_custody_service import tool_custody_service
from ..utils.time_service import TimeService
from ..services.users import user_service
from ..models import Item, RetiradaFerramenta, Usuario
from ..extensions import db

blueprint = Blueprint("ferramentas", __name__, url_prefix="/ferramentas")


def _require_admin() -> None:
    if not bool(getattr(current_user, "is_admin", False)):
        from flask import abort
        abort(403)


def _sim(valor: str | None) -> bool:
    return str(valor or "").strip().lower() in {"1", "true", "sim", "on"}


def _filtros_custodia() -> dict:
    """Filtros da aba Custódia Diária (a mesma leitura vale para a aba, o histórico da linha, o modal e o PDF).
    O modal de período das páginas manda data_inicio/data_fim; a aba manda de/ate."""
    def _data(*nomes: str) -> date | None:
        for nome in nomes:
            try:
                return date.fromisoformat(str(request.args.get(nome) or "").strip())
            except ValueError:
                continue
        return None

    situacao = (request.args.get("situacao") or "posse").strip().lower()
    return {
        "matricula": (request.args.get("matricula") or "").strip(),
        "situacao": situacao if situacao in ("posse", "todos") else "posse",
        "inicio": _data("de", "data_inicio"),
        "fim": _data("ate", "data_fim"),
    }


def _pessoa(matricula: str) -> dict:
    """Nome, cargo, setor e foto do colaborador para o modal e o PDF individual (funciona com ex-funcionário)."""
    usuario = db.session.get(Usuario, matricula)
    nome = (usuario.nome if usuario else None) or matricula
    return {
        "matricula": matricula,
        "nome": nome,
        "cargo": (usuario.cargo if usuario else None) or "",
        "setor": (usuario.setor if usuario else None) or "",
        "ex": bool(usuario and usuario.excluido),
        "photo_path": tool_custody_service.get_employee_photo_path(matricula),
        "initials": tool_custody_service._build_employee_initials(nome),
    }


@blueprint.get("/")
@login_required
def index():
    """Ferramentas numa página só (01/12/2026): kits e custódia, reparo, perdas e quebras, em abas.

    Substitui as listas da Central de Kits, de Auditar Ferramentas e de Em reparo (os endereços antigos trazem
    para cá, com os mesmos filtros). Os detalhes de cada kit, colaborador e reparo continuam onde estavam.
    """
    from flask import render_template

    from ..services import ferramentas_painel

    aba = (request.args.get("aba") or "colaboradores").strip().lower()
    if aba not in ferramentas_painel.ABAS:
        aba = "colaboradores"

    employees = tool_custody_service.get_all_employees_with_tools()
    matriculas_ativas = {
        matricula for (matricula,) in Usuario.ativos().with_entities(Usuario.matricula).all()
    }
    employees_ativos = [
        employee for employee in employees if str(employee.get("matricula") or "") in matriculas_ativas
    ]
    perdas = ferramentas_painel.perdas_e_quebras()
    contexto: dict = {
        "aba": aba,
        "resumo": ferramentas_painel.resumo(employees_ativos, perdas=perdas),
        "pode_gerir": bool(getattr(current_user, "is_admin", False)),
        "relatorio_inicio_padrao": TimeService.now_local().date().replace(day=1).isoformat(),
        "relatorio_fim_padrao": TimeService.now_local().date().isoformat(),
    }

    if aba == "colaboradores":
        # 09/12/2026: a aba virou "Equipe" (Usuários + Ferramentas, ferramentas_painel.equipe). Os filtros correm na
        # tela; os do endereço (links antigos, /usuarios/?setor=…) só chegam como ponto de partida.
        filtros = {
            "busca": (request.args.get("busca") or "").strip(),
            "grupo": (request.args.get("grupo") or "todos").strip() or "todos",
            "custodia": (request.args.get("custodia") or "todos").strip() or "todos",
            "so_pendencias": _sim(request.args.get("pendencias")),
            "setor": (request.args.get("setor") or "").strip(),
            "perfil": (request.args.get("perfil") or "").strip(),
        }
        contexto["filtros"] = filtros
        contexto["equipe"] = ferramentas_painel.equipe(employees=employees_ativos)
        ex_colaboradores = (
            Usuario.query.filter(Usuario.excluido_em.isnot(None))
            .order_by(Usuario.excluido_em.desc(), Usuario.nome)
            .all()
        )
        contexto["ex_colaboradores"] = ex_colaboradores
        contexto["ex_ferramentas_por_matricula"] = {
            str(emp.get("matricula")): emp for emp in employees if emp.get("matricula")
        }
    elif aba == "reparo":
        filtros = {
            "busca": (request.args.get("busca") or "").strip(),
            "status": (request.args.get("status") or "").strip(),
            "so_abertos": _sim(request.args.get("abertos")),
        }
        contexto["filtros"] = filtros
        contexto["reparos"] = ferramentas_painel.reparos(**filtros)
        # Outras telas abrem o "novo reparo" já com o item (?codigo_item=...), como na lista antiga.
        contexto["novo_reparo_codigo"] = (request.args.get("codigo_item") or "").strip()
    elif aba == "custodia":
        from ..services import custodia_ferramentas

        filtros = _filtros_custodia()
        todas = custodia_ferramentas.carregar()
        contexto["filtros"] = filtros
        contexto["opcoes_colaborador"] = custodia_ferramentas.opcoes_de_colaborador(todas)
        contexto["custodia"] = custodia_ferramentas.montar(
            inicio=filtros["inicio"], fim=filtros["fim"], matricula=filtros["matricula"],
            so_com_ferramenta=filtros["situacao"] == "posse" and not filtros["matricula"], custodias=todas,
        )
    else:
        for row in perdas:
            foto_path = row.get("foto_path")
            row["foto_url"] = url_for("static", filename=foto_path) if foto_path else None
        contexto["perdas"] = perdas

    return render_template("ferramentas/index.html", **contexto)


@blueprint.get("/custodia/colaborador/<matricula>")
@login_required
def custodia_colaborador(matricula: str):
    """Histórico de um colaborador na aba Custódia Diária: abre ao clicar na linha (a página não carrega tudo)."""
    from flask import render_template

    from ..services import custodia_ferramentas

    filtros = _filtros_custodia()
    painel = custodia_ferramentas.montar(inicio=filtros["inicio"], fim=filtros["fim"], matricula=matricula)
    colaborador = painel["colaboradores"][0] if painel["colaboradores"] else None
    return render_template("ferramentas/_custodia_historico.html", colaborador=colaborador)


@blueprint.get("/custodia/colaborador/<matricula>/resumo")
@login_required
def custodia_colaborador_resumo(matricula: str):
    """Modal do colaborador na aba Custódia Diária (07/12/2026): bolsa e kit, custódia diária, permanente, perdas e
    quebras, todos com valor, e as pizzas das mais usadas e das mais perdidas. Mesmo período da aba."""
    from flask import render_template

    from ..services import custodia_ferramentas
    from ..services.central_kits_service import central_kits_service

    filtros = _filtros_custodia()
    painel = custodia_ferramentas.montar(
        inicio=filtros["inicio"], fim=filtros["fim"], matricula=matricula,
        custodias=custodia_ferramentas.carregar(matricula=matricula),
    )
    try:
        kit = central_kits_service.get_kit_detail(matricula)
    except Exception:  # noqa: BLE001 - sem o kit, o modal mostra o resto
        current_app.logger.exception("Kit do colaborador %s não carregou no modal da custódia", matricula)
        kit = None
    return render_template(
        "ferramentas/_colaborador_resumo.html",
        pessoa=_pessoa(matricula), painel=painel, kit=kit,
        pode_gerir=bool(getattr(current_user, "is_admin", False)),
    )


@blueprint.get("/custodia.pdf")
@login_required
def custodia_pdf():
    """Relatório com fotos e gráficos (07/12/2026): cartões de KPI, pizzas, mais e menos usadas, movimento por
    ferramenta, perdas, atrasos na diária, valores por mês e as listas. Coletivo (todos do período; o filtro "Com
    ferramenta" é só da tela) ou individual, com ?matricula=, saindo da aba, do modal ou da página do colaborador."""
    from ..services import custodia_ferramentas

    if not bool(getattr(current_user, "is_admin", False)):
        flash("Só administradores geram o relatório com valores.", "warning")
        return redirect(url_for("ferramentas.index", aba="custodia"))
    filtros = _filtros_custodia()
    matricula = filtros["matricula"]
    painel = custodia_ferramentas.montar(
        inicio=filtros["inicio"], fim=filtros["fim"], matricula=matricula,
        custodias=custodia_ferramentas.carregar(matricula=matricula or None),
    )
    filtro = ""
    pessoa = None
    if matricula:
        dados = _pessoa(matricula)
        filtro = f"{dados['nome']} ({matricula})"
        pessoa = {**dados, "foto_path": dados["photo_path"]}
    raiz_static = Path(current_app.static_folder or (Path(current_app.root_path) / "static"))
    pdf = custodia_ferramentas.gerar_pdf(
        painel, raiz_static=raiz_static, gerado_por=getattr(current_user, "nome", None), filtro=filtro, colaborador=pessoa,
    )
    nome = f"CUSTODIA-FERRAMENTAS-{painel['inicio']:%Y%m%d}-{painel['fim']:%Y%m%d}"
    if filtros["matricula"]:
        nome += f"-{filtros['matricula']}"
    return send_file(BytesIO(pdf), mimetype="application/pdf", as_attachment=True, download_name=nome + ".pdf", max_age=0)


@blueprint.get("/custodia.xlsx")
@login_required
def custodia_xlsx():
    """Excel com abas (07/12/2026), irmão do PDF completo: coletivo (painel de todos, colaboradores, uma aba por
    pessoa, em posse, perdas, meses e histórico) ou individual com ?matricula=. Fotos em miniatura, % de uso com a
    curva ABC (alto uso) e estimativas de 12 meses em fórmula."""
    from ..services import custodia_ferramentas, custodia_xlsx as relatorio

    if not bool(getattr(current_user, "is_admin", False)):
        flash("Só administradores geram o relatório com valores.", "warning")
        return redirect(url_for("ferramentas.index", aba="custodia"))
    filtros = _filtros_custodia()
    matricula = filtros["matricula"]
    painel = custodia_ferramentas.montar(
        inicio=filtros["inicio"], fim=filtros["fim"], matricula=matricula,
        custodias=custodia_ferramentas.carregar(matricula=matricula or None),
    )
    filtro = ""
    pessoa = None
    if matricula:
        pessoa = _pessoa(matricula)
        filtro = f"{pessoa['nome']} ({matricula})"
    raiz_static = Path(current_app.static_folder or (Path(current_app.root_path) / "static"))
    arquivo = relatorio.gerar_xlsx(
        painel, raiz_static=raiz_static, gerado_por=getattr(current_user, "nome", None), filtro=filtro, colaborador=pessoa,
    )
    nome = f"CUSTODIA-FERRAMENTAS-{painel['inicio']:%Y%m%d}-{painel['fim']:%Y%m%d}"
    if matricula:
        nome += f"-{matricula}"
    return send_file(
        BytesIO(arquivo), as_attachment=True, download_name=nome + ".xlsx", max_age=0,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@blueprint.get("/custodia.imagem")
@login_required
def custodia_imagem():
    """Lista de quem está com ferramenta agora, em imagem (PNG) para o WhatsApp (09/12/2026, pedido do usuário:
    "criar um botão na aba custódia diária para gerar uma lista em imagem"). Um bloco por colaborador, com o setor em
    destaque e o avatar, no mesmo desenho das imagens de saída e devolução. Sem valores, então não é só de admin."""
    from ..services import cartao_movimento, custodia_ferramentas

    filtros = _filtros_custodia()
    matricula = filtros["matricula"]
    painel = custodia_ferramentas.montar(
        inicio=filtros["inicio"], fim=filtros["fim"], matricula=matricula, so_com_ferramenta=not matricula,
        custodias=custodia_ferramentas.carregar(matricula=matricula or None),
    )
    dados = custodia_ferramentas.dados_imagem_posse(painel, registrado_por=getattr(current_user, "nome", None))
    if not dados["grupos"]:
        flash("Ninguém está com ferramenta neste filtro.", "info")
        return redirect(url_for("ferramentas.index", aba="custodia"))
    imagem = cartao_movimento.desenhar(dados)
    nome = f"CUSTODIA-EM-POSSE-{painel['inicio']:%Y%m%d}-{painel['fim']:%Y%m%d}"
    if matricula:
        nome += f"-{matricula}"
    return send_file(BytesIO(imagem), mimetype="image/png", as_attachment=True, download_name=nome + ".png", max_age=0)


@blueprint.get("/custodia-diaria.imagem")
@login_required
def custodia_diaria_imagem():
    """Custódia diária em imagem para o WhatsApp, do botão do painel "Ferramentas em Custódia" do Dashboard (18/12/2026,
    pedido do usuário: "um botão de compartilhamento das ferramentas em custódia diária. tantos a devolvidas como as não
    devolvidas (em atraso) em uma imagem igual aos de retiradas"). NÃO DEVOLVIDAS e DEVOLVIDAS HOJE no desenho das
    retiradas. Vai como imagem (não download): a página guarda o arquivo e o entrega ao compartilhar. Sem valores, então
    não é só de admin."""
    from ..services import cartao_movimento, custodia_ferramentas

    agora = TimeService.now_db()
    dados = custodia_ferramentas.dados_imagem_diaria(
        custodia_ferramentas.carregar(agora), agora=agora, registrado_por=getattr(current_user, "nome", None),
    )
    if not dados["secoes"]:
        return jsonify({"success": False, "message": "NENHUMA FERRAMENTA EM CUSTÓDIA DIÁRIA HOJE."}), 404
    imagem = cartao_movimento.desenhar(dados)
    nome = f"CUSTODIA-DIARIA-{agora:%Y%m%d-%H%M}.png"
    return send_file(BytesIO(imagem), mimetype="image/png", as_attachment=False, download_name=nome, max_age=0)


@blueprint.get("/retirar")
@login_required
def retirar_page():
    """Página de retirada de ferramentas (formulário apenas)."""
    _require_admin()
    
    return render_mako_template(
        'ferramentas/retirar.mako',
        usuarios=user_service.list_users(),
        itens=[],
    )


@blueprint.post("/retirar")
@login_required
def retirar():
    """Processa retirada de ferramenta."""
    _require_admin()
    
    codigo = (request.form.get("codigo") or "").strip()
    matricula = (request.form.get("matricula") or "").strip()
    quantidade_str = (request.form.get("quantidade") or "1").strip()
    local_servico = (request.form.get("local_servico") or "").strip() or None
    observacao = (request.form.get("observacao") or "").strip() or None
    
    try:
        quantidade = int(quantidade_str)
        if quantidade < 1:
            raise ValueError("Quantidade deve ser maior que zero")
    except ValueError:
        flash("Quantidade inválida", "danger")
        return redirect(url_for("ferramentas.retirar_page"))
    
    if not codigo:
        flash("Informe o código da ferramenta", "danger")
        return redirect(url_for("ferramentas.retirar_page"))
    
    if not matricula:
        flash("Informe a matrícula do funcionário", "danger")
        return redirect(url_for("ferramentas.retirar_page"))
    
    try:
        retirada_id = ferramentas_service.retirar_ferramenta(
            codigo_item=codigo,
            matricula=matricula,
            quantidade=quantidade,
            local_servico=local_servico,
            observacao=observacao,
        )
        flash(f"Ferramenta retirada com sucesso! ID: {retirada_id}", "success")
        return redirect(url_for("ferramentas.retirar_page"))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("ferramentas.retirar_page"))


@blueprint.post("/retirar-multipla")
def retirar_multipla():
    """Processa retirada de múltiplas ferramentas (JSON).

    Espera payload:
    {
      "matricula": "...",
      "local_servico": "..." | null,
      "observacao": "..." | null,
      "itens": [{"codigo": "...", "quantidade": 1}, ...]
    }

    Retorna resultados por item (sucesso parcial).
    """
    # Endpoint chamado via fetch; para evitar HTML de redirect do Flask-Login (login_required),
    # retornamos sempre JSON em casos de não autenticado/não autorizado.
    if not bool(getattr(current_user, "is_authenticated", False)):
        return jsonify({"success": False, "message": "Sessão expirada. Faça login novamente."}), 401

    if not bool(getattr(current_user, "is_admin", False)):
        return jsonify({"success": False, "message": "Acesso negado."}), 403

    payload = request.get_json(silent=True) or {}
    matricula = (payload.get("matricula") or "").strip()
    local_servico = (payload.get("local_servico") or "").strip() or None
    observacao = (payload.get("observacao") or "").strip() or None
    itens = payload.get("itens") or []

    if not matricula:
        return jsonify({"success": False, "message": "Informe a matrícula do funcionário"}), 400

    if not isinstance(itens, list) or len(itens) == 0:
        return jsonify({"success": False, "message": "Adicione pelo menos uma ferramenta"}), 400

    resultados: list[dict[str, object]] = []
    retirada_ids_ok: list[int] = []

    for idx, item in enumerate(itens):
        codigo = ((item or {}).get("codigo") or "").strip()
        quantidade_raw = (item or {}).get("quantidade")

        if not codigo:
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": False,
                "message": "Código inválido",
            })
            continue

        try:
            quantidade = int(quantidade_raw) if quantidade_raw is not None else 1
            if quantidade < 1:
                raise ValueError
        except Exception:
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": False,
                "message": "Quantidade inválida",
            })
            continue

        try:
            retirada_id = ferramentas_service.retirar_ferramenta(
                codigo_item=codigo,
                matricula=matricula,
                quantidade=quantidade,
                local_servico=local_servico,
                observacao=observacao,
                notify_telegram=False,
            )
            retirada_ids_ok.append(int(retirada_id))
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": True,
                "retirada_id": retirada_id,
                "message": "Retirada registrada",
            })
        except ValueError as exc:
            resultados.append({
                "index": idx,
                "codigo": codigo,
                "success": False,
                "message": str(exc),
            })

    total_ok = sum(1 for r in resultados if r.get("success"))
    total = len(resultados)
    success = (total_ok == total)

    if success:
        message = f"Retirada registrada para {total_ok} ferramenta(s)."
    else:
        message = f"Retirada parcial: {total_ok}/{total} registrada(s)."

    # Notificação consolidada (uma mensagem para o lote)
    if retirada_ids_ok:
        try:
            retiradas_ok = (
                db.session.query(RetiradaFerramenta)
                .filter(RetiradaFerramenta.id.in_(retirada_ids_ok))
                .order_by(RetiradaFerramenta.id.asc())
                .all()
            )
            ferramentas_service._notificar_retirada_multipla_telegram(retiradas_ok)  # type: ignore[attr-defined]
        except Exception:
            pass

    return jsonify({
        "success": success,
        "message": message,
        "resultados": resultados,
    })


# Rota do painel separada removida - agora está integrado na página de retirada
# @blueprint.get("/painel") foi descontinuado

@blueprint.post("/devolver/<int:retirada_id>")
@login_required
def devolver(retirada_id: int):
    """Registra devolução de ferramenta."""
    _require_admin()
    
    observacao = (request.form.get("observacao") or "").strip() or None
    
    try:
        ferramentas_service.devolver_ferramenta(retirada_id, observacao)
        flash("Ferramenta devolvida com sucesso!", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    
    return redirect(url_for("ferramentas.retirar_page"))


@blueprint.post("/devolver/<int:retirada_id>/api")
@login_required
def devolver_api(retirada_id: int):
    """Registra devolução de ferramenta via API (JSON)."""
    _require_admin()

    observacao = (request.form.get("observacao") or "").strip() or None

    try:
        ferramentas_service.devolver_ferramenta(retirada_id, observacao)
        return jsonify({"success": True, "message": "Ferramenta devolvida com sucesso"})
    except ValueError as exc:
        message = str(exc)
        if message.strip().lower() == "ferramenta já foi devolvida":
            return jsonify({"success": True, "message": message})
        return jsonify({"success": False, "message": message}), 400


@blueprint.post("/marcar-reparo/<int:retirada_id>")
@login_required
def marcar_reparo(retirada_id: int):
    """Marca ferramenta para reparo."""
    _require_admin()
    
    observacao = (request.form.get("observacao") or "").strip()
    
    if not observacao:
        flash("Informe o motivo do reparo", "danger")
        return redirect(url_for("ferramentas.retirar_page"))
    
    try:
        ferramentas_service.marcar_para_reparo(retirada_id, observacao)
        flash("Ferramenta marcada para reparo", "warning")
    except ValueError as exc:
        flash(str(exc), "danger")
    
    return redirect(url_for("ferramentas.retirar_page"))


@blueprint.get("/item-info/<codigo>")
@login_required
def item_info(codigo: str):
    """API: Informações de uma ferramenta."""
    _require_admin()
    codigo = (codigo or "").strip()
    if not codigo:
        return jsonify({"found": False}), 400
    
    item = inventory_service.get_item(codigo)
    if not item:
        return jsonify({"found": False}), 404

    item_model = Item.query.get(codigo)
    financial_reference = operation_visual_payload_service.resolve_item_financial_reference(item_model)
    foto_path = item.get("foto_path")
    
    return jsonify({
        "found": True,
        "codigo": codigo,
        "descricao": item.get("descricao"),
        "categoria": item.get("categoria"),
        "marca": item.get("marca"),
        "unidade": item.get("unidade"),
        "saldo": item.get("saldo"),
        "saldo_display": item.get("saldo_display"),
        "saldo_disponivel": item.get("saldo_disponivel"),
        "saldo_disponivel_display": item.get("saldo_disponivel_display"),
        "is_available": item.get("is_available"),
        "unavailable_reason": item.get("unavailable_reason"),
        "unavailable_detail": item.get("unavailable_detail"),
        "has_open_repair": item.get("has_open_repair"),
        "valor_referencia": financial_reference,
        "foto_path": foto_path,
        "foto_url": url_for("static", filename=foto_path) if foto_path else None,
    })


@blueprint.get("/buscar-item")
@login_required
def buscar_item():
    """API: Busca itens por código ou nome (parcial)."""
    _require_admin()
    query = (request.args.get("q") or "").strip()
    
    if not query or len(query) < 1:
        return jsonify({"items": [], "itens": []})
    
    resultados = item_lookup_service.search_items(query, limit=20, only_available=True)
    return jsonify(item_lookup_service.autocomplete_response_payload(resultados))


@blueprint.get("/buscar-funcionario")
@login_required
def buscar_funcionario():
    """API: Busca funcionários por nome ou matrícula (parcial)."""
    _require_admin()
    query = (request.args.get("q") or "").strip()
    
    if not query or len(query) < 1:
        return jsonify({"funcionarios": []})
    
    # Buscar funcionários que correspondam ao query (nome ou matrícula)
    from ..models import Usuario as UsuarioModel
    
    query_lower = query.lower()
    funcionarios_list = (
        db.session.query(UsuarioModel)
        .filter(
            or_(
                UsuarioModel.nome.ilike(f"%{query}%"),
                UsuarioModel.matricula.ilike(f"%{query}%")
            )
        )
        .order_by(UsuarioModel.nome)
        .limit(20)
        .all()
    )
    
    resultados = [
        {
            "matricula": f.matricula,
            "nome": f.nome,
            "setor": f.setor or "N/D",
            "cargo": f.cargo or "N/D",
        }
        for f in funcionarios_list
    ]
    
    return jsonify({"funcionarios": resultados})


@blueprint.get("/api/devolucao-expressa/colaboradores")
def devolucao_expressa_colaboradores_api():
    if not bool(getattr(current_user, "is_authenticated", False)):
        return jsonify({"success": False, "message": "Sessão expirada. Faça login novamente."}), 401
    if not bool(getattr(current_user, "is_admin", False)):
        return jsonify({"success": False, "message": "Acesso negado."}), 403

    employees = tool_custody_service.get_all_employees_with_tools()
    collaborators = []
    for employee in employees:
        tools = list(employee.get("tools") or [])
        preview_items = [
            str(tool.get("descricao") or tool.get("codigo_item") or "").strip()
            for tool in tools[:2]
            if str(tool.get("descricao") or tool.get("codigo_item") or "").strip()
        ]
        collaborators.append(
            {
                "matricula": employee.get("matricula"),
                "nome": employee.get("nome"),
                "label": f"{employee.get('nome') or employee.get('matricula')} — {employee.get('matricula')}",
                "total_items": int(employee.get("total_ferramentas") or len(tools)),
                "preview_items": preview_items,
                "latest_label": (
                    f"{int(employee.get('total_temporaria') or 0)} diária(s) • "
                    f"{int(employee.get('total_permanente') or 0)} permanente(s)"
                ),
            }
        )

    return jsonify(
        {
            "success": True,
            "collaborators": collaborators,
            "collaborators_count": len(collaborators),
            "message": None if collaborators else "Nenhum colaborador com ferramenta em aberto foi encontrado.",
        }
    )


@blueprint.get("/api/devolucao-expressa")
def devolucao_expressa_itens_api():
    if not bool(getattr(current_user, "is_authenticated", False)):
        return jsonify({"success": False, "message": "Sessão expirada. Faça login novamente."}), 401
    if not bool(getattr(current_user, "is_admin", False)):
        return jsonify({"success": False, "message": "Acesso negado."}), 403

    matricula = (request.args.get("matricula") or request.args.get("usuario") or "").strip()
    payload = {
        "success": True,
        "items": [],
        "items_count": 0,
        "usuario": None,
        "message": None,
    }

    if not matricula:
        payload["message"] = "Selecione um colaborador para carregar as ferramentas em aberto."
        return jsonify(payload)

    employee = tool_custody_service.get_employee_details(matricula)
    if not employee:
        return jsonify({"success": False, "message": "Colaborador não encontrado."}), 404

    active_tools = list(employee.get("active_tools") or [])
    payload["usuario"] = {
        "nome": employee.get("nome") or matricula,
        "matricula": employee.get("matricula") or matricula,
    }
    payload["items"] = [
        {
            "saida_id": tool.get("saida_id"),
            "source": tool.get("source") or "saida",
            "codigo": tool.get("codigo_item"),
            "descricao": tool.get("descricao"),
            "categoria": tool.get("categoria"),
            "marca": tool.get("marca"),
            "quantidade": tool.get("quantidade"),
            "data_saida_label": tool.get("data_saida_formatada"),
            "local_servico": tool.get("local_servico"),
            "observacao": tool.get("observacao"),
            "days_in_use": tool.get("days_in_use"),
            "tipo_custodia": tool.get("tipo_custodia"),
            "is_alert": bool(tool.get("is_alert")),
        }
        for tool in active_tools
        if tool.get("saida_id")
    ]
    payload["items_count"] = len(payload["items"])
    if not payload["items"]:
        payload["message"] = "Nenhuma ferramenta em aberto foi encontrada para este colaborador."

    return jsonify(payload)
