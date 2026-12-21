"""Authentication views."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, abort, current_app, make_response, render_template, redirect, url_for, flash, request, session, jsonify
from flask_login import login_required

from ..services import primeiro_acesso
from ..services.auth import authenticate, end_session, login_web
from ..services.config_service import ConfigService
from ..services.users import user_service

blueprint = Blueprint("auth", __name__, url_prefix="/auth")

_MANAGEMENT_LOGIN_MODULES = {"gestao", "administracao", "mensageria"}


def _normalize_login_module(raw_module: str | None) -> str:
    normalized = str(raw_module or "").strip().lower()
    aliases = {
        "admin": "administracao",
        "administração": "administracao",
        "gestão": "gestao",
    }
    modulo = aliases.get(normalized, normalized)
    # 01/12/2026: Mensageria e Administração em espera (modulos_em_espera.py): o login vai para o Almoxarifado.
    from ..modulos_em_espera import em_espera

    return "almoxarifado" if em_espera(modulo) else modulo


def _abre_por_get(caminho: str) -> bool:
    """O destino é uma página que o navegador consegue abrir?

    17/12/2026, print do usuário (HTTP 405 "MethodNotAllowed", GET /auth/session-activity): o keepalive da sessão
    é um POST que só o script da página faz. Quando ele batia sem sessão valendo, virava o `next` da entrada e,
    ao entrar, o GALINT mandava o navegador ABRIR aquele endereço por GET — tela de erro no lugar do trabalho.
    Endereço que não atende GET, e endereço que não existe mais, não é destino de ninguém.
    """
    from werkzeug.exceptions import MethodNotAllowed, NotFound
    from werkzeug.routing import RequestRedirect

    try:
        rotas = current_app.url_map.bind(request.host, script_name=request.script_root or "/")
        rotas.match(caminho.split("?", 1)[0], method="GET")
    except RequestRedirect:
        return True  # a página existe; o Flask só quer a barra no fim
    except (MethodNotAllowed, NotFound):
        return False
    except Exception:
        return False
    return True


def _destino_depois_da_entrada(padrao: str) -> str:
    """Volta para a página de onde a pessoa veio.

    16/12/2026: o GALINT já mandava o endereço da página no `next` ao pedir que alguém entrasse (extensions.py),
    mas a entrada ignorava e todo mundo caía no painel. Quem foi tirado dos Lançamentos pela sessão terminada
    volta para os Lançamentos. Só caminho do próprio GALINT: endereço de fora não leva ninguém para fora daqui.
    """
    from urllib.parse import urlsplit, urlunsplit

    destino = str(request.form.get("next") or request.args.get("next") or "").strip()
    if not destino:
        return padrao
    partes = urlsplit(destino)
    if partes.scheme and partes.scheme not in ("http", "https"):
        return padrao
    if partes.netloc and partes.netloc != urlsplit(request.host_url).netloc:
        return padrao
    caminho = urlunsplit(("", "", partes.path or "", partes.query, ""))
    if not caminho.startswith("/") or caminho.startswith("//"):
        return padrao
    if caminho.split("?", 1)[0] == url_for("auth.login_form"):
        return padrao  # a própria entrada não é destino
    if not _abre_por_get(caminho):
        return padrao
    return caminho


def _build_login_redirect(*, login_module: str, is_management_login: bool) -> str:
    if is_management_login and login_module == "gestao":
        return url_for("auth.login_form", gestao=1)
    if login_module:
        return url_for("auth.login_form", module=login_module)
    return url_for("auth.login_form")


def _management_landing_url(usuario, *, login_module: str) -> str:
    if login_module == "mensageria":
        return url_for("condominium.admin_condominium_operations")
    if login_module == "administracao":
        return url_for("pages.administration_dashboard")
    return url_for("pages.config")


def _is_management_user(usuario) -> bool:
    if not usuario:
        return False
    admin_value = getattr(usuario, "is_admin", 0)
    if bool(admin_value) or str(admin_value).strip().lower() in {"1", "true", "sim", "yes"}:
        return True
    perfil = " ".join(
        str(getattr(usuario, attr, "") or "").strip().lower()
        for attr in ("cargo", "setor")
    )
    return any(token in perfil for token in ("desenvolvedor", "gerente", "gestor", "gestao", "gestão"))


def _set_session_flags(usuario, *, management_access: bool = False, management_module: str | None = None) -> None:
    session["galint_is_admin"] = bool(getattr(usuario, "is_admin", 0))
    session["galint_user_id"] = str(getattr(usuario, "matricula", ""))
    if management_access:
        session["galint_management_access"] = True
        session["galint_management_module"] = str(management_module or "gestao")
    else:
        session.pop("galint_management_access", None)
        session.pop("galint_management_module", None)


def _build_versioned_static_url(relative_path: str | None) -> str | None:
    normalized = (relative_path or "").strip().replace("\\", "/")
    if not normalized:
        return None

    try:
        file_path = Path(current_app.static_folder) / Path(*normalized.split("/"))
        version = int(file_path.stat().st_mtime)
    except OSError:
        version = None

    if version is None:
        return url_for("static", filename=normalized)
    return url_for("static", filename=normalized, v=version)


@blueprint.get("/login")
def login_form():
    # Empresa nova, sem nenhum usuário: a entrada leva ao primeiro acesso (21/12/2026, services/primeiro_acesso.py).
    if primeiro_acesso.liberado():
        return redirect(url_for("auth.primeiro_acesso_form"))
    # Passar configuração da empresa para personalizar login
    empresa_config = ConfigService.get_empresa_config()
    login_branding = ConfigService.get_login_branding_config()
    resposta = make_response(
        render_template(
            "auth/login.html",
            empresa_config=empresa_config,
            login_branding=login_branding,
        )
    )
    # 16/12/2026: a tela de entrada não fica guardada no navegador. Guardada, ela reaparecia depois (foi assim que
    # ela surgiu dentro do quadro dos Lançamentos) e o QR, que vale 2 minutos, voltaria vencido.
    resposta.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resposta.headers["Pragma"] = "no-cache"
    return resposta


def _sem_cache(resposta):
    resposta.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resposta.headers["Pragma"] = "no-cache"
    return resposta


# ---------- Primeiro acesso de uma empresa nova (21/12/2026, services/primeiro_acesso.py) ----------
# Com a tabela de usuários vazia, a entrada leva para cá: empresa, CNPJ (se quiser), administrador e senha. Depois do
# primeiro administrador a tela não existe mais (404), e nunca existiu pelo endereço publicado na internet.
@blueprint.get("/primeiro-acesso")
def primeiro_acesso_form():
    if not primeiro_acesso.liberado():
        abort(404)
    return _sem_cache(make_response(render_template("auth/primeiro_acesso.html", dados={})))


@blueprint.post("/primeiro-acesso")
def primeiro_acesso_submit():
    if not primeiro_acesso.liberado():
        abort(404)
    dados = {campo: request.form.get(campo, "") for campo in ("empresa", "cnpj", "nome")}
    try:
        usuario = primeiro_acesso.criar(
            senha=request.form.get("senha", ""), confirmacao=request.form.get("confirmacao", ""), **dados
        )
    except ValueError as erro:
        pagina = render_template("auth/primeiro_acesso.html", dados=dados, erro=str(erro).upper())
        return _sem_cache(make_response(pagina, 400))
    login_web(usuario)
    _set_session_flags(usuario)
    flash(f"SUA MATRÍCULA: {usuario.matricula}", "success")
    return redirect(url_for("dashboard.index"))


@blueprint.route("/gestao", methods=["GET", "POST"])
def management_login():
    return redirect(url_for("auth.login_form", gestao=1))


@blueprint.get("/login-photo")
def login_photo_lookup():
    matricula = (request.args.get("matricula") or "").strip()
    if not matricula:
        return jsonify({"photo_url": None, "has_custom_photo": False})

    usuario = user_service.get_user(matricula)
    if not usuario:
        return jsonify({"photo_url": None, "has_custom_photo": False})

    photo_path = user_service.get_photo_path(matricula)
    return jsonify(
        {
            "photo_url": _build_versioned_static_url(photo_path),
            "has_custom_photo": bool(photo_path),
        }
    )


@blueprint.post("/login")
def login_submit():
    matricula = request.form.get("matricula", "").strip()
    senha = request.form.get("senha", "")
    login_module = _normalize_login_module(request.form.get("modulo", ""))
    is_management_login = login_module in _MANAGEMENT_LOGIN_MODULES
    login_redirect = _build_login_redirect(login_module=login_module, is_management_login=is_management_login)
    # O acesso gerencial continua exclusivo do QR no endereço publicado; o acesso ao almoxarifado também aceita
    # matrícula e senha pela internet, protegido pelo limite compartilhado de tentativas.
    if current_app.config.get("GALINT_PUBLICO") and is_management_login:
        flash("Pela internet, entre pelo QR com o app GALINT.", "warning")
        return redirect(login_redirect)
    if not matricula or not senha:
        flash("Informe matrícula e senha.", "danger")
        return redirect(login_redirect)
    # 01/12/2026 (GALINT na internet): 5 senhas erradas bloqueiam pessoa e endereço por 15 min; contas de teste
    # continuam bloqueadas no processo público. Ver services/login_tentativas.py.
    from ..services import login_tentativas

    minutos = login_tentativas.minutos_de_bloqueio(matricula)
    if minutos:
        flash(login_tentativas.aviso_de_bloqueio(minutos), "danger")
        return redirect(login_redirect)
    usuario = None if login_tentativas.conta_bloqueada_na_internet(matricula) else authenticate(matricula, senha)
    if not usuario:
        login_tentativas.registrar_falha(matricula)
    else:
        login_tentativas.registrar_sucesso(matricula)
    if usuario:
        if is_management_login:
            if not _is_management_user(usuario):
                end_session()
                flash("Acesso restrito a gestores, gerentes e desenvolvedores.", "danger")
                return redirect(login_redirect)
            _set_session_flags(usuario, management_access=True, management_module=login_module)
            flash("Acesso gerencial liberado.", "success")
            return redirect(_management_landing_url(usuario, login_module=login_module))

        _set_session_flags(usuario)

        flash("Bem-vindo!", "success")
        return redirect(_destino_depois_da_entrada(url_for("dashboard.index")))
    flash("Credenciais inválidas.", "danger")
    return redirect(login_redirect)


# ---------- Entrar pelo QR com o app (01/12/2026, services/login_qr.py) ----------
# Pedido do usuário: "quero que o GALINT faça login via web igual ao Pipocas, por QR Code". A tela pede um QR novo,
# guarda o segredo na sessão deste navegador e pergunta o estado a cada 2 s; quando o app aprova, o navegador entra no
# módulo escolhido (os módulos de gestão continuam só para gestores).
@blueprint.post("/qr/novo")
def qr_novo():
    import base64
    from io import BytesIO

    import segno

    from ..services import login_qr, login_tentativas

    registro, texto, segredo = login_qr.novo_qr(login_qr.navegador_legivel(request.headers.get("User-Agent")),
                                                login_tentativas.ip_do_cliente())
    session["galint_qr"] = {"id": registro.id, "segredo": segredo}
    buffer = BytesIO()
    segno.make(texto, error="m").save(buffer, kind="png", scale=8, border=2)
    imagem = base64.b64encode(buffer.getvalue()).decode("ascii")
    return jsonify({"imagem": "data:image/png;base64," + imagem, "numero": registro.numero,
                    "segundos": int(login_qr.VALIDADE.total_seconds())})


@blueprint.get("/qr/estado")
def qr_estado():
    from ..services import login_qr
    from ..services.auth import login_web

    dados = session.get("galint_qr") or {}
    registro = login_qr.do_navegador(dados.get("id"), dados.get("segredo"))
    if registro is None:
        return jsonify({"status": "novo"})
    if registro.status != "aprovado":
        return jsonify({"status": registro.status})
    usuario = login_qr.entrar(registro)
    session.pop("galint_qr", None)
    if usuario is None:
        return jsonify({"status": "vencido"})
    login_module = _normalize_login_module(request.args.get("modulo", ""))
    is_management_login = login_module in _MANAGEMENT_LOGIN_MODULES
    if is_management_login and not _is_management_user(usuario):
        return jsonify({"status": "recusado", "mensagem": "Acesso restrito a gestores, gerentes e desenvolvedores."})
    login_web(usuario)
    if is_management_login:
        _set_session_flags(usuario, management_access=True, management_module=login_module)
        return jsonify({"status": "entrou", "destino": _management_landing_url(usuario, login_module=login_module)})
    _set_session_flags(usuario)
    return jsonify({"status": "entrou", "destino": url_for("dashboard.index")})


@blueprint.post("/cortesia/entrar")
def cortesia_entrar():
    """"Upload NF" da tela inicial (09/12/2026, services/cortesia_nf.py): só o nome de quem tem "Pode enviar NF"."""
    from ..services import cortesia_nf, login_tentativas

    dados = request.get_json(silent=True) or request.form
    nome = cortesia_nf.normalizar_nome(dados.get("nome"))
    chave = f"nome:{nome}" if nome else None
    minutos = login_tentativas.minutos_de_bloqueio(chave)
    if minutos:
        return jsonify({"ok": False, "mensagem": login_tentativas.aviso_de_bloqueio(minutos).upper()}), 429
    usuario = cortesia_nf.quem_envia(nome)
    if usuario is not None and cortesia_nf.eh_administrador(usuario):
        return jsonify({"ok": False, "mensagem": "ADMINISTRADOR ENTRA PELO QR OU PELA SENHA."}), 403
    if usuario is None:
        login_tentativas.registrar_falha(chave)
        return jsonify({"ok": False, "mensagem": "NOME SEM PERMISSÃO PARA ENVIAR NF."}), 403
    login_tentativas.registrar_sucesso(chave)
    cortesia_nf.entrar(usuario)
    return jsonify({"ok": True, "nome": usuario.nome, "enviar": url_for("nf_leitura.uploads_arquivo"),
                    "destino": url_for("nf.nf_index")})


@blueprint.post("/logout")
@login_required
def logout():
    end_session()
    session.pop("galint_cortesia", None)  # Upload NF: o Sair acaba a visita de cortesia
    flash("Sessão encerrada.", "info")
    return redirect(url_for("auth.login_form"))


@blueprint.post("/session-activity")
@login_required
def session_activity():
    return jsonify({"success": True})
