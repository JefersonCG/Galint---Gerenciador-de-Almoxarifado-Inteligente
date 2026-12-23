"""Ler NF (PDF ou foto) e mandar os itens para o pré-cadastro (24/11/2026).

Página "Ler NF" do menu Suprimentos, só para administrador (como o lançamento de NF do site):
- envia um ou mais PDFs/fotos de NF; a leitura (texto do PDF ou OCR com Tesseract) roda em segundo plano;
- "Conferir" abre o formulário compacto: cabeçalho (número, fornecedor, datas) e uma linha por item
  com quantidade, valor e o item do GALINT sugerido (ou "Item novo", que vai para o pré-cadastro);
- "Lançar" grava a NF; itens novos abrem na lista de pré-cadastro, onde cada um é concluído na
  página do item (categoria, unidade básica, quantidade, valores).
- NF que já está no GALINT não é lançada de novo (25/11/2026): o arquivo fica guardado como a NF física do
  documento, com "Ver" e "Imprimir" aqui e em Documentos Fiscais (função nf_fisica dos templates).
Regras e motor: services/nf_leitura_service.py e services/nf_ocr.py.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from flask import Blueprint, abort, current_app, flash, g, jsonify, make_response, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Item, NFLeitura
from ..services import nf_leitura_service as service
from ..services import nf_ocr
from ..services.nome_na_nf import ean_na_nf, nome_na_nf

blueprint = Blueprint("nf_leitura", __name__, url_prefix="/nf/leitura")

STATUS_LABELS = {
    "lendo": "Lendo…",
    "lida": "Pronta para conferir",
    "erro": "Erro",
    "lancada": "Lançada",
    "arquivada": "Já no GALINT · arquivo guardado",
    "duplicada": "Já consta no sistema",
}
# Uploads NFs (09/12/2026): pedido do usuário "não quero mais que se misture as lançadas com as conferir". O que ainda
# espera leitura ou conferência fica em Uploads NFs; o Ler NF lista só o que já entrou (lançada ou arquivo guardado).
# A NF que já tínhamos (arquivo guardado) aparece também em Uploads NFs por 7 dias, dizendo qual é.
STATUS_UPLOADS = ("lendo", "lida", "erro", "duplicada")
STATUS_LANCADAS = ("lancada", "arquivada")
UPLOADS_JA_TEMOS_DIAS = 7


def _require_admin() -> None:
    if not bool(getattr(current_user, "is_admin", False)):
        abort(403)


def _visita() -> bool:
    from ..services.cortesia_nf import ativa

    return ativa()


def _pode_enviar() -> bool:
    return bool(getattr(current_user, "is_admin", False)) or _visita() or bool(getattr(current_user, "pode_enviar_nf", 0))


def _require_admin_ou_visita() -> None:
    """Uploads NFs: o administrador confere; quem envia (a visita do "Upload NF", só com o nome) olha a lista."""
    if not _pode_enviar():
        abort(403)


def _voltar(reading: NFLeitura | None = None):
    """Depois de ler, reler, descartar ou lançar: volta para a lista de onde a pessoa veio."""
    if (request.form.get("voltar") or request.args.get("voltar")) == "leitura":
        return redirect(url_for("nf_leitura.index"))
    if reading is not None and reading.status in STATUS_LANCADAS:
        return redirect(url_for("nf_leitura.index"))
    return redirect(url_for("nf_leitura.uploads"))


def _user_id() -> str | None:
    return getattr(current_user, "matricula", None) or getattr(current_user, "id", None)


def _get_reading(reading_id: int, *, voltar_para_lista: bool = True) -> NFLeitura:
    """Leitura que ainda vale. Descartada ou inexistente volta para a lista com o motivo (08/12/2026: a leitura 61 da
    NF 2057 foi descartada e relida; o "Voltar" do navegador reabriu /nf/leitura/61 e mostrou a página de erro 404).
    As rotas do arquivo (Ver/Imprimir) seguem com 404."""
    reading = db.session.get(NFLeitura, reading_id)
    if reading is None or reading.status == "descartada":
        if not voltar_para_lista:
            abort(404)
        flash(_motivo_leitura_indisponivel(reading_id, reading), "warning")
        abort(redirect(url_for("nf_leitura.uploads")))
    return reading


def _quando(momento) -> str:
    return momento.strftime("%d/%m/%Y às %H:%M") if momento else ""


def _motivo_leitura_indisponivel(reading_id: int, reading: NFLeitura | None) -> str:
    if reading is None:
        return f"A leitura {reading_id} não existe."
    texto = f"Leitura descartada em {_quando(reading.atualizado_em)}." if reading.atualizado_em else "Leitura descartada."
    numero = str(reading.numero_documento or "").strip()
    if not numero:
        return texto
    outra = (
        NFLeitura.query.filter(
            NFLeitura.numero_documento == numero,
            NFLeitura.id != reading.id,
            NFLeitura.status.in_(("lancada", "arquivada", "lida")),
        )
        .order_by(NFLeitura.id.desc())
        .first()
    )
    if outra is None:
        return texto
    if outra.status == "lida":
        return f"{texto} A NF {numero} está na lista, pronta para conferir."
    return f"{texto} A NF {numero} já foi lançada em {_quando(outra.atualizado_em)}."


def _parse_iso(value: str | None) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()) if value else None
    except ValueError:
        return None


def _lista(readings: list[NFLeitura]) -> dict:
    # Fila: a mais antiga é a que está sendo lida; as outras esperam a vez (1 = lendo agora).
    reading_ids = sorted(reading.id for reading in readings if reading.status == "lendo")
    matriculas = {str(reading.criado_por) for reading in readings if reading.criado_por}
    from ..models import Usuario

    nomes = {u.matricula: u.nome for u in Usuario.query.filter(Usuario.matricula.in_(matriculas)).all()} if matriculas else {}
    from ..services import nf_miniatura

    return {
        "readings": readings,
        "results": {reading.id: service.load_result(reading) for reading in readings},
        "fila_pos": {reading_id: position for position, reading_id in enumerate(reading_ids, start=1)},
        "enviado_por": {reading.id: nomes.get(str(reading.criado_por or "")) for reading in readings},
        "status_labels": STATUS_LABELS,
        # A miniatura pronta vai direto na página; as outras a página pede de uma vez (miniaturas_situacao).
        "miniaturas_prontas": {reading.id for reading in readings if nf_miniatura.pronta(reading)},
    }


@blueprint.get("/")
@login_required
def index():
    """Ler NF: o envio do administrador (PDF ou foto) e as NFs que já entraram (lançadas ou arquivo guardado)."""
    _require_admin()
    return render_template(
        "nf/leitura.html",
        **_lista(service.listar_leituras(status=STATUS_LANCADAS)),
        ocr=nf_ocr.ocr_status(),
        accept=",".join(sorted(nf_ocr.ACCEPTED_SUFFIXES)),
    )


@blueprint.get("/uploads")
@login_required
def uploads():
    """Uploads NFs (09/12/2026): as NFs enviadas esperando leitura e conferência; a que já tínhamos diz qual é."""
    _require_admin_ou_visita()
    from ..utils.time_service import TimeService

    desde = TimeService.now_db() - timedelta(days=UPLOADS_JA_TEMOS_DIAS)
    return render_template(
        "nf/uploads.html",
        **_lista(service.listar_leituras(100, status=STATUS_UPLOADS, arquivadas_desde=desde)),
        pode_conferir=bool(getattr(current_user, "is_admin", False)) and not _visita(),
        pode_enviar=_pode_enviar(),
    )


@blueprint.post("/uploads/arquivo")
@login_required
def uploads_arquivo():
    """Um PDF por vez (a barra da tartaruga mostra cada um subindo). Só PDF: NF-e ou NFC-e."""
    if not _pode_enviar():
        return jsonify({"ok": False, "mensagem": "SEM PERMISSÃO PARA ENVIAR NF."}), 403
    arquivo = request.files.get("arquivo")
    nome = str(getattr(arquivo, "filename", "") or "").strip()
    if arquivo is None or not nome:
        return jsonify({"ok": False, "mensagem": "ESCOLHA O PDF DA NF."}), 400
    if Path(nome).suffix.lower() not in nf_ocr.PDF_SUFFIXES or arquivo.stream.read(5) != b"%PDF-":
        return jsonify({"ok": False, "mensagem": "SÓ PDF."}), 400
    arquivo.stream.seek(0)
    from ..services import cortesia_nf

    visita = _visita()
    if visita and not cortesia_nf.pode_mandar_mais():
        return jsonify({"ok": False, "mensagem": f"LIMITE DE {cortesia_nf.LIMITE_POR_VISITA} PDFs POR VISITA."}), 429
    repetidos: list[str] = []
    try:
        created = service.enviar_arquivos([arquivo], usuario=_user_id(), repetidos=repetidos)
    except ValueError as exc:
        return jsonify({"ok": False, "repetida": bool(repetidos), "mensagem": str(exc)}), (409 if repetidos else 400)
    if visita:
        cortesia_nf.contar_envio()
    return jsonify({"ok": True, "leituras": [reading.id for reading in created], "avisos": repetidos})


@blueprint.app_template_global("nf_uploads_pendentes")
def nf_uploads_pendentes() -> int:
    """Número na aba Uploads NFs (lendo, a conferir, com erro ou repetidas)."""
    try:
        return service.contar_uploads_pendentes()
    except Exception:  # a aba não pode derrubar a página
        db.session.rollback()
        return 0


@blueprint.post("/enviar")
@login_required
def enviar():
    _require_admin()
    repetidos: list[str] = []
    try:
        created = service.enviar_arquivos(request.files.getlist("arquivos"), usuario=_user_id(), repetidos=repetidos)
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("nf_leitura.index"))
    for aviso in repetidos:  # mesmo arquivo enviado de novo (26/11/2026): não entra
        flash(aviso, "danger")
    flash(f"{len(created)} arquivo(s) enviado(s). A leitura leva de alguns segundos a 1 minuto por página.", "info")
    return redirect(url_for("nf_leitura.uploads"))


@blueprint.get("/situacao")
@login_required
def situacao():
    _require_admin_ou_visita()
    ids = [int(part) for part in str(request.args.get("ids") or "").split(",") if part.strip().isdigit()]
    rows = NFLeitura.query.filter(NFLeitura.id.in_(ids)).all() if ids else []
    return jsonify({str(row.id): row.status for row in rows})


@blueprint.get("/<int:reading_id>")
@login_required
def conferir(reading_id: int):
    _require_admin()
    reading = _get_reading(reading_id)
    if reading.status == "duplicada":
        flash(reading.mensagem or "Esta NF já consta no sistema.", "danger")
        return redirect(url_for("nf_leitura.uploads"))
    found = service.verificar_nf_existente(reading)  # a NF pode ter entrado por outro caminho depois da leitura
    if found and found.get("duplicada"):
        flash(found["duplicada"], "danger")
        return redirect(url_for("nf_leitura.uploads"))
    if found:
        flash(f"NF {found['numero']} já está no GALINT: o arquivo ficou guardado como NF física.", "info")
        return redirect(url_for("nf_leitura.uploads"))
    if reading.status != "lida":
        flash(STATUS_LABELS.get(reading.status, reading.status) + (f": {reading.mensagem}" if reading.mensagem else "."), "warning")
        return redirect(url_for("nf_leitura.uploads"))
    result = service.load_result(reading)
    service.suggest_catalog_items(result)
    items = sorted(
        result.get("itens", []),
        key=lambda item: (item.get("acao") == "novo", int(item.get("n") or 0)),
    )
    # Prova real (24/11/2026): embalagem atual de cada item sugerido (vale também para leituras antigas).
    from ..services.item_lookup_service import carregar_modelos, packaging_proof_fields

    sugestoes = [s for item in items for s in item.get("sugestoes", [])]
    modelos = carregar_modelos(sorted({str(s.get("codigo") or "") for s in sugestoes if s.get("codigo")}))
    for sugestao in sugestoes:
        sugestao.update(packaging_proof_fields(modelos.get(str(sugestao.get("codigo") or ""))))
    parecidas = [] if result.get("lancamento", {}).get("linhas") else service.documentos_parecidos(result)
    # Nome do produto na NF, sem o que o PDF junta ("- EAN … - Cód. Forn …"), e o EAN dele (26/11/2026).
    from ..services.embalagem_na_nf import por_embalagem_na_descricao

    for item in items:
        item["nome_nf"] = nome_na_nf(item.get("descricao")) or item.get("descricao")
        item["ean_nf"] = ean_na_nf(item.get("descricao"))
        # "500PC", "C/100": o número aparece na linha quando o item escolhido não tem embalagem (23/12/2026).
        item["por_embalagem"] = por_embalagem_na_descricao(item.get("descricao"))
        pesquisa = [
            item["nome_nf"],
            f"NCM {item['ncm']}" if item.get("ncm") else "",
            f"EAN {item['ean_nf']}" if item["ean_nf"] else "",
            f"código {item['codigo']}" if item.get("codigo") else "",
        ]
        item["google_search_url"] = "https://www.google.com/search?q=" + quote_plus(" ".join(part for part in pesquisa if part))
    return render_template(
        "nf/leitura_conferir.html",
        reading=reading,
        result=result,
        parecidas=parecidas,
        header=service._header_with_file_number(result.get("cabecalho", {}), reading.arquivo_nome),
        items=items,
        launched=set(result.get("lancamento", {}).get("linhas", [])),
        today=date.today().isoformat(),
    )


@blueprint.get("/cnpj/<cnpj>")
@login_required
def fornecedor_do_cnpj(cnpj: str):
    """Nome do fornecedor pelo CNPJ, para a conferência preencher o campo sozinha (07/12/2026)."""
    _require_admin()
    nome = service.nome_do_fornecedor(cnpj)
    if not nome:
        return jsonify({"success": False}), 404
    return jsonify({"success": True, "nome": nome})


@blueprint.post("/<int:reading_id>/lancar")
@login_required
def lancar(reading_id: int):
    _require_admin()
    reading = _get_reading(reading_id)
    form = request.form
    result = service.load_result(reading)
    header = {
        "numero": form.get("numero"),
        "chave": form.get("chave"),
        "cnpj": form.get("cnpj"),
        "fornecedor": form.get("fornecedor"),
        "data_emissao": _parse_iso(form.get("data_emissao")),
        "data_recebimento": _parse_iso(form.get("data_recebimento")) or date.today(),
    }
    lines = []
    from ..services.nome_na_nf import ean_na_nf

    # "+ ITEM" (23/12/2026): linhas digitadas na conferência, para a NF cujos itens o OCR não leu. Ficam guardadas na
    # leitura antes do lançamento e seguem o mesmo caminho das linhas lidas.
    manuais = []
    for campo in form:
        if not campo.startswith("manual_") or not campo[7:].isdigit():
            continue
        n = int(campo[7:])
        manuais.append(
            {
                "n": n,
                "descricao": form.get(f"descricao_nf_{n}"),
                "unidade": form.get(f"unidade_{n}"),
                "quantidade": nf_ocr.parse_number(form.get(f"quantidade_{n}")),
                "valor_unitario": nf_ocr.parse_number(form.get(f"valor_unitario_{n}")),
            }
        )
    if manuais and service.acrescentar_itens_manuais(reading, manuais):
        result = service.load_result(reading)

    for item in result.get("itens", []):
        n = int(item["n"])
        acao = str(form.get(f"acao_{n}") or "novo").strip()
        codigo_item = None
        if acao == "outro":
            codigo_item = str(form.get(f"outro_{n}") or "").strip()
            acao = "existente"
        elif acao != "novo":
            codigo_item, acao = acao, "existente"
        estoque = str(form.get(f"estoque_{n}") or "").strip()  # id da entrada antiga, ou vazio = entrar
        lines.append(
            {
                "n": n,
                "incluir": bool(form.get(f"incluir_{n}")),
                "acao": acao,
                "codigo_item": codigo_item,
                # descricao = nome no GALINT (só vale para item novo); descricao_nf = como está na NF.
                "descricao": form.get(f"descricao_{n}") or nome_na_nf(item.get("descricao")) or item.get("descricao"),
                "descricao_nf": item.get("descricao"),
                "unidade_nf": form.get(f"unidade_{n}") or item.get("unidade"),
                "quantidade": nf_ocr.parse_number(form.get(f"quantidade_{n}")) or 0,
                "valor_unitario": nf_ocr.parse_number(form.get(f"valor_unitario_{n}")),
                "codigo_fornecedor": item.get("codigo"),
                "ean_nf": ean_na_nf(item.get("descricao")),
                "movimento_existente": int(estoque) if estoque.isdigit() and acao == "existente" else None,
            }
        )
        # Unidades por embalagem conferidas na linha (23/12/2026): vazio = a NF já está em unidades.
        if f"por_embalagem_{n}" in form:
            lines[-1]["por_embalagem"] = form.get(f"por_embalagem_{n}")
    try:
        launched = service.lancar_leitura(reading, header, lines, usuario=_user_id(), usuario_nome=getattr(current_user, "nome", None))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("nf_leitura.conferir", reading_id=reading.id))
    novos, existentes = len(launched["novos"]), len(launched["existentes"])
    documentados = len(launched.get("documentados", []))
    partes = []
    if novos:
        partes.append(f"{novos} item(ns) novo(s) no pré-cadastro")
    if existentes:
        partes.append(f"{existentes} com entrada no estoque")
    if documentados:
        partes.append(f"{documentados} já no estoque (só documentado{'s' if documentados > 1 else ''})")
    resumo = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]
    flash(f"NF {launched['numero']} lançada: {resumo}.", "success")
    for warning in launched["avisos"]:
        flash(warning, "warning")
    if novos:
        # 17/12/2026: os pré-cadastrados viraram aba dos Documentos Fiscais (antes era um modal que esta rota
        # mandava abrir na página de Itens cadastrados).
        return redirect(url_for("nf.pre_cadastrados", numero=launched["numero"]))
    return redirect(url_for("nf_leitura.uploads"))  # a próxima NF a conferir


@blueprint.post("/<int:reading_id>/unir")
@login_required
def unir(reading_id: int):
    """É a mesma compra já lançada (ex.: cupom digitado do papel e a NFC-e em PDF): vira a NF física dela."""
    _require_admin()
    reading = _get_reading(reading_id)
    try:
        documento = service.unir_a_documento(reading, int(request.form.get("documento_id") or 0), usuario=_user_id())
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("nf_leitura.conferir", reading_id=reading.id))
    flash(f"Guardada como NF física de {documento.tipo_documento.upper()} {documento.numero_documento}.", "success")
    return redirect(url_for("nf_leitura.uploads"))


@blueprint.post("/<int:reading_id>/reler")
@login_required
def reler(reading_id: int):
    _require_admin()
    reading = _get_reading(reading_id)
    try:
        service.reler(reading)
    except ValueError as exc:
        flash(str(exc), "danger")
    return _voltar(reading)


@blueprint.post("/<int:reading_id>/chave")
@login_required
def usar_chave(reading_id: int):
    """Chave digitada na linha da NF que nenhuma leitura achou (23/12/2026)."""
    _require_admin()
    reading = _get_reading(reading_id)
    try:
        service.usar_chave_digitada(reading, request.form.get("chave"))
    except ValueError as exc:
        flash(str(exc), "danger")
        return _voltar(reading)
    if reading.status == "lida":
        return redirect(url_for("nf_leitura.conferir", reading_id=reading.id))
    return _voltar(reading)


@blueprint.post("/<int:reading_id>/descartar")
@login_required
def descartar(reading_id: int):
    _require_admin()
    try:
        service.descartar(_get_reading(reading_id))
    except ValueError as exc:
        flash(str(exc), "danger")
    return _voltar()


def _pode_ver_arquivo(reading: NFLeitura) -> bool:
    is_proof = reading.status in service.PROOF_STATUSES and reading.documento_id
    return bool(getattr(current_user, "is_admin", False)) or bool(is_proof) or _visita()  # a visita vê o PDF enviado


def _reading_with_file(reading_id: int) -> NFLeitura:
    """Arquivo da leitura: o administrador vê todos; os outros, só a NF física de um documento, que já
    aparece para eles em Documentos Fiscais."""
    reading = _get_reading(reading_id, voltar_para_lista=False)
    if not _pode_ver_arquivo(reading):
        abort(403)
    if not service.reading_file_path(reading).is_file():
        abort(404)
    return reading


# "Gerenciador de Uploads NF" (09/12/2026): o instalador do atalho do Upload NF (+ GalintRemote), para a pessoa baixar
# da própria aba Uploads NFs. Compilado por instaladores/gerenciador_uploads_nf/construir.ps1 e copiado para
# instance/downloads (não vai no git: tem o agente do GalintRemote embutido, ~3,5 MB).
GERENCIADOR_EXE = "GerenciadorUploadsNF.exe"


def _gerenciador_path() -> Path:
    return Path(current_app.instance_path) / "downloads" / GERENCIADOR_EXE


@blueprint.app_template_global("gerenciador_uploads_disponivel")
def gerenciador_uploads_disponivel() -> bool:
    """O instalador do Gerenciador de Uploads NF está publicado (instance/downloads)?"""
    try:
        return _gerenciador_path().is_file()
    except Exception:  # a aba não pode cair por causa do aviso de download
        return False


@blueprint.get("/gerenciador")
@login_required
def gerenciador():
    """Baixa o instalador do Gerenciador de Uploads NF. Só para quem pode enviar (admin, visita ou "Pode enviar NF")."""
    if not _pode_enviar():
        abort(403)
    caminho = _gerenciador_path()
    if not caminho.is_file():
        abort(404)
    return send_file(caminho, download_name="Gerenciador de Uploads NF.exe", as_attachment=True)


@blueprint.get("/<int:reading_id>/arquivo")
@login_required
def arquivo(reading_id: int):
    reading = _reading_with_file(reading_id)
    return send_file(service.reading_file_path(reading), download_name=reading.arquivo_nome, as_attachment=False)


@blueprint.get("/<int:reading_id>/miniatura")
@login_required
def miniatura(reading_id: int):
    """1ª página da NF em miniatura (Uploads NFs, 09/12/2026); a mesma permissão do arquivo."""
    from ..services import nf_miniatura

    reading = _reading_with_file(reading_id)
    caminho = nf_miniatura.caminho(reading)
    if caminho is None:
        abort(404)
    if caminho == nf_miniatura.ESPERANDO:  # a fila está fazendo: a página pergunta de novo
        resposta = make_response("", 503)
        resposta.headers["Retry-After"] = "2"
        resposta.headers["Cache-Control"] = "no-store"
        return resposta
    resposta = send_file(caminho, mimetype="image/webp", max_age=3600)
    resposta.headers["Cache-Control"] = "private, max-age=3600"
    return resposta


@blueprint.get("/miniaturas")
@login_required
def miniaturas_situacao():
    """Situação de várias miniaturas numa pergunta só (09/12/2026, lentidão no localhost): a página manda os ids das que
    faltam a cada 2 s; as que faltam entram na fila. Antes, cada imagem perguntava sozinha a cada 1,5 s (duas requisições
    por vez) e uma página com 30 NFs ocupava as 4 threads do waitress da rede."""
    from ..services import nf_miniatura

    ids: list[int] = []
    for parte in (request.args.get("ids") or "").split(",")[:100]:
        if parte.strip().isdigit():
            ids.append(int(parte))
    prontas: list[int] = []
    esperando: list[int] = []
    leituras = {r.id: r for r in NFLeitura.query.filter(NFLeitura.id.in_(ids)).all()} if ids else {}
    for reading_id in ids:
        reading = leituras.get(reading_id)
        situacao = nf_miniatura.caminho(reading) if reading is not None and _pode_ver_arquivo(reading) else None
        if situacao == nf_miniatura.ESPERANDO:
            esperando.append(reading_id)
        elif situacao is not None:
            prontas.append(reading_id)
    sem = [reading_id for reading_id in ids if reading_id not in prontas and reading_id not in esperando]
    resposta = jsonify({"prontas": prontas, "esperando": esperando, "sem": sem})
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


@blueprint.get("/<int:reading_id>/imprimir")
@login_required
def imprimir(reading_id: int):
    """Abre o arquivo da NF (PDF ou foto) e chama a impressão do navegador."""
    reading = _reading_with_file(reading_id)
    return render_template(
        "nf/leitura_imprimir.html",
        reading=reading,
        is_pdf=Path(reading.arquivo_nome or reading.arquivo_path).suffix.lower() in nf_ocr.PDF_SUFFIXES,
        file_url=url_for("nf_leitura.arquivo", reading_id=reading.id),
    )


@blueprint.app_template_global("nf_fisica")
def nf_fisica(documento_id) -> list[NFLeitura]:
    """Arquivos de NF física (lida no Ler NF) ligados ao documento; usada em Documentos Fiscais.

    Uma consulta por página: a lista de NFs chama esta função para cada documento.
    """
    try:
        documento_id = int(documento_id)
    except (TypeError, ValueError):
        return []
    cache = g.get("_nf_fisica")
    if cache is None:
        cache = {}
        try:
            rows = (
                NFLeitura.query.filter(NFLeitura.documento_id.isnot(None), NFLeitura.status.in_(service.PROOF_STATUSES))
                .order_by(NFLeitura.id)
                .all()
            )
        except Exception:  # a página de Documentos Fiscais não pode cair por causa disto
            db.session.rollback()
            rows = []
        for row in rows:
            cache.setdefault(row.documento_id, []).append(row)
        g._nf_fisica = cache
    return cache.get(documento_id, [])


@blueprint.app_template_global("nf_rastro")
def nf_rastro(documento_id) -> list[dict]:
    """Para onde foram os itens da NF: cada retirada que gastou o que ela trouxe (services/nf_rastro.py).
    Usada no detalhe do documento em Documentos Fiscais (25/11/2026)."""
    from ..services.nf_rastro import rastro_do_documento

    try:
        return rastro_do_documento(int(documento_id))
    except (TypeError, ValueError):
        return []
    except Exception:  # a página de Documentos Fiscais não pode cair por causa disto
        db.session.rollback()
        import logging

        logging.getLogger(__name__).exception("Rastro da NF %s", documento_id)
        return []


@blueprint.get("/itens")
@login_required
def buscar_itens():
    """Busca de item do GALINT para a opção "Outro item" da conferência (código ou nome)."""
    _require_admin()
    query = str(request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify([])
    from ..services.item_lookup_service import find_item_by_code_or_ean

    exact = find_item_by_code_or_ean(query)
    found = []
    if exact is not None:
        from ..services.item_lookup_service import packaging_proof_fields

        found.append({"codigo": exact.codigo_item, "descricao": exact.descricao, "marca": exact.marca or "", "unidade": exact.unidade or "", **packaging_proof_fields(exact)})
    catalog = service.load_catalog()
    for suggestion in service.suggest_items({"codigo": "", "descricao": query}, catalog, limit=10):
        if not any(row["codigo"] == suggestion["codigo"] for row in found):
            found.append(suggestion)
    if len(found) < 10:
        needle = service._normalize(query)
        for item in catalog:
            if len(found) >= 10:
                break
            if (needle in item.norm or item.codigo.startswith(query)) and not any(row["codigo"] == item.codigo for row in found):
                found.append({"codigo": item.codigo, "descricao": item.descricao, "marca": item.marca, "unidade": item.unidade,
                              "fator_embalagem": item.fator_embalagem, "unidade_documental": item.unidade_documental})
    return jsonify(found[:10])


@blueprint.get("/estoque/<path:codigo>")
@login_required
def estoque_do_item(codigo: str):
    """Saldo do item e as entradas sem NF dele, para a coluna "Estoque" da conferência (26/11/2026)."""
    _require_admin()
    return jsonify(service.entradas_anteriores(codigo))
