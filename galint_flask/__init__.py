"""GALINT Flask application factory."""
from __future__ import annotations

from pathlib import Path
import traceback

from dotenv import dotenv_values, load_dotenv
from flask import Flask
from flask import jsonify
from flask import current_app, render_template, request, url_for
from werkzeug.exceptions import HTTPException

from .config import load_config
from .extensions import register_extensions
from .sidebar_navigation import build_sidebar_navigation
from .services.document_integrity_service import install_document_integrity_guards
from .views import register_blueprints
from .cli import register_cli
import logging
import threading
import re
import os
import mimetypes

# Tipos que o Python lê do registro do Windows (09/12/2026). O WPS Office deixou ".webp" com "Content Type" vazio
# (HKCR\.webp), e toda foto de item (uploads/itens/*.webp) saía com "Content-Type: " vazio — pela Cloudflare, sem
# o cabeçalho. Navegador e app adivinham pelo conteúdo, mas quem respeita o tipo (compartilhar, nosniff) recebe lixo.
for _tipo, _extensao in (("image/webp", ".webp"), ("image/avif", ".avif"), ("image/heic", ".heic")):
    mimetypes.add_type(_tipo, _extensao)


def _background_services_disabled() -> bool:
    """Permite desabilitar efeitos colaterais (scheduler/polling/saudação) via env.

    Útil para diagnósticos e testes de formatação sem iniciar threads nem tocar
    em integrações externas.
    """

    return os.environ.get("GALINT_DISABLE_BACKGROUND_SERVICES", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _should_run_startup_side_effects() -> bool:
    """Evita executar efeitos colaterais duas vezes no modo debug com reloader.

    No Flask/Werkzeug reloader, o processo "pai" executa o import/init e depois
    spawna o processo real com WERKZEUG_RUN_MAIN=true.
    """

    flag = os.environ.get("WERKZEUG_RUN_MAIN")
    return flag is None or flag.strip().lower() in ("1", "true", "yes")


def _load_dotenv_hierarchy() -> None:
    """Carrega .env sem sobrescrever variáveis já definidas.

    Prioridade (maior -> menor):
    - variáveis já exportadas no ambiente/processo
    - .env.local da raiz do projeto
    - raiz do projeto
    - .env.local do diretório atual
    - diretório atual
    - .env.local do diretório pai
    - diretório pai
    - .env.local do diretório avô
    - diretório avô

    Isso evita herdar credenciais incorretas de diretórios acima quando o app
    é iniciado fora da pasta do projeto e permite override por máquina.
    """

    project_root = Path(__file__).resolve().parent.parent
    cwd = Path.cwd()

    candidates = [
        cwd.parent.parent / ".env",
        cwd.parent.parent / ".env.local",
        cwd.parent / ".env",
        cwd.parent / ".env.local",
        cwd / ".env",
        cwd / ".env.local",
        project_root / ".env",
        project_root / ".env.local",
    ]

    merged_values: dict[str, str] = {}
    for p in candidates:
        if p.exists():
            for key, value in dotenv_values(p).items():
                if value is not None:
                    merged_values[key] = value

    for key, value in merged_values.items():
        os.environ.setdefault(key, value)

    # fallback padrão do python-dotenv (procura .env automaticamente)
    load_dotenv(override=False)


_load_dotenv_hierarchy()


def create_app(config_name: str | None = None) -> Flask:
    """Application factory used by both production and tests."""
    app = Flask(__name__, template_folder="templates", static_folder="static")

    load_config(app, config_name)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    # O Mako já confere o disco a cada requisição (filesystem_checks=True). Sem isto,
    # o Jinja mantinha em memória o template compilado na primeira vez em que foi
    # usado: depois de uma atualização, telas abertas antes ficavam com a versão
    # velha e telas abertas depois com a nova, misturando HTML novo com layout
    # antigo (foi assim que o dashboard perdeu o fundo dos cartões).
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True
    register_extensions(app)
    install_document_integrity_guards()
    register_blueprints(app)
    register_cli(app)
    _register_error_handlers(app)
    _register_relatorio_em_imagem(app)

    # Nome do sistema (usado em título/branding). Pode ser sobrescrito via env.
    app.config.setdefault(
        "SYSTEM_NAME",
        os.environ.get("GALINT_SYSTEM_NAME", "Gerenciador de Almoxarifado Inteligente").strip()
        or "Gerenciador de Almoxarifado Inteligente",
    )

    def _system_image_path(slot_key: str) -> str:
        from .services.config_service import ConfigService

        return ConfigService.get_system_image_path(slot_key)

    def _system_image_url(slot_key: str, version: str = "20260506-system-image") -> str:
        return url_for("static", filename=_system_image_path(slot_key), v=version)

    @app.context_processor
    def _inject_system_name():
        return {
            "system_name": app.config.get("SYSTEM_NAME", "Gerenciador de Almoxarifado Inteligente"),
            "build_sidebar_navigation": build_sidebar_navigation,
            "system_image_path": _system_image_path,
            "system_image_url": _system_image_url,
        }

    # Helpers globais para templates
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: endpoint in app.view_functions
    app.jinja_env.globals["build_sidebar_navigation"] = build_sidebar_navigation
    app.jinja_env.globals["system_image_path"] = _system_image_path
    app.jinja_env.globals["system_image_url"] = _system_image_url
    # 01/12/2026: Morador, Mensageria e Administração em espera (rotas 404, links escondidos). Ver modulos_em_espera.py.
    from .modulos_em_espera import registrar as _registrar_modulos_em_espera

    _registrar_modulos_em_espera(app)

    # Filtro customizado para formatar datas no timezone local
    from .utils.time_service import TimeService
    from .utils.formatters import (
        format_currency_br,
        format_datetime_br,
        format_number_br,
        format_percent_br,
    )
    
    @app.template_filter('format_local')
    def format_local_filter(dt, fmt='%d/%m/%Y %H:%M'):
        """Converte datetime UTC para horário local e formata."""
        return TimeService.format_local(dt, fmt)

    @app.template_filter('number_br')
    def number_br_filter(value, decimals=0, strip_trailing_zeros=False, default='0'):
        return format_number_br(value, decimals, strip_trailing_zeros, default)

    @app.template_filter('currency_br')
    def currency_br_filter(value, default='R$ 0,00'):
        return format_currency_br(value, default)

    @app.template_filter('percent_br')
    def percent_br_filter(value, decimals=0, default='0%'):
        return format_percent_br(value, decimals, default)

    @app.template_filter('datetime_br')
    def datetime_br_filter(value, fmt='%d/%m/%Y %H:%M', default='-'):
        return format_datetime_br(value, fmt, default)
    
    # Guardas de execução antes de tocar em autenticação/DB
    _register_restore_guard(app)

    # Permite autenticar janelas nativas auxiliares via token assinado local.
    _register_workspace_window_token_auth(app)

    # Modo global para bloquear operação durante atualização/implantação.
    _register_system_maintenance_guard(app)

    # Middleware de monitoramento de inatividade
    _register_inactivity_middleware(app)

    # 09/12/2026 ("o galint está muito lento ... mesmo sendo o localhost"): requisição de 2 s ou mais vai para
    # instance/logs/lentas.jsonl (a porta 5000 não tem log).
    from .services.lentidao import registrar as _registrar_lentidao

    _registrar_lentidao(app)

    # Upload NF (09/12/2026): a visita que entrou só com o nome olha o site e não grava nada (services/cortesia_nf.py).
    # Depois da inatividade, para valer o "fecha com o navegador" da visita.
    from .services.cortesia_nf import registrar as _registrar_cortesia_nf

    _registrar_cortesia_nf(app)

    @app.get("/api/health")
    def api_health():
        return jsonify({"status": "ok"}), 200

    # Rotas legadas: algumas instalações antigas usavam /login e /logout.
    # Mantemos como alias para a UI atual (/auth/login).
    try:
        from flask import redirect, url_for

        @app.get("/login")
        def _legacy_login_get():
            return redirect(url_for("auth.login_form"))

        @app.post("/login")
        def _legacy_login_post():
            return redirect(url_for("auth.login_submit"))

        @app.get("/logout")
        def _legacy_logout_get():
            from .services.auth import end_session

            end_session()
            return redirect(url_for("auth.login_form"))
    except Exception:
        # não bloquear o app caso falhe import por algum motivo
        pass
    
    # Inicializar scheduler do Telegram
    if not _background_services_disabled():
        _initialize_scheduler(app)
    else:
        app.logger.info(
            "Serviços em background desabilitados via GALINT_DISABLE_BACKGROUND_SERVICES=true"
        )
    # Aplicar filtro de sanitização de logs para evitar dump de bytes binários
    class _SanitizeFilter(logging.Filter):
        def filter(self, record):
            try:
                if isinstance(record.msg, str):
                    record.msg = re.sub(r"\\x[0-9a-fA-F]{2}", "<bin>", record.msg)
            except Exception:
                pass
            return True

    sanitize = _SanitizeFilter()
    root = logging.getLogger()
    for h in root.handlers:
        h.addFilter(sanitize)
    app.logger.addFilter(sanitize)
    # Iniciar polling do Telegram automaticamente se indicado pela env
    # Telegram em espera (01/12/2026, services/telegram_standby.py): sem robô e sem saudação ao religar.
    from .services.telegram_standby import telegram_em_espera

    try:
        if _background_services_disabled() or telegram_em_espera():
            pass
        elif os.environ.get("GALINT_TELEGRAM_POLLING", "true").strip().lower() in (
            "1",
            "true",
            "yes",
        ):
            # Em debug com reloader, o Werkzeug cria 2 processos. Para evitar dois bots
            # respondendo ao mesmo tempo, só iniciamos o polling no processo "real".
            # Se use_reloader=False, WERKZEUG_RUN_MAIN não é setado, então iniciamos normalmente.
            if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") is not None and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
                app.logger.info("Telegram polling ignorado no processo do reloader (WERKZEUG_RUN_MAIN!=true)")
            else:
                from .services.telegram_service import TelegramService
                # keep_webhook pode ser controlado por var de ambiente também
                keep = os.environ.get("GALINT_TELEGRAM_KEEP_WEBHOOK", "false").strip().lower() in ("1", "true", "yes")
                TelegramService.start_polling_background(app, keep_webhook=keep)
                app.logger.info("Telegram polling iniciado em background (GALINT_TELEGRAM_POLLING=true)")
    except Exception:
        pass

    # Saudação no startup via Telegram (não bloquear init).
    # 02/12/2026: desligada por padrão. Pedido do usuário: "sempre que o sistema for reiniciado por algum motivo ele não
    # enviará notificação alguma"; o bom dia agora sai às 07:50 nos Avisos (services/avisos_diarios.py).
    try:
        if (
            (not _background_services_disabled())
            and not telegram_em_espera()
            and _should_run_startup_side_effects()
            and os.environ.get(
            "GALINT_TELEGRAM_STARTUP_GREETING", "false"
            ).strip().lower()
            in ("1", "true", "yes")
        ):
            from .services.telegram_service import TelegramService
            from .utils.action_logger import log_action

            def _startup_greeting_task() -> None:
                try:
                    with app.app_context():
                        # registra status inicial (e tenta auto-recuperar polling, se necessário)
                        try:
                            TelegramService.watchdog_check(app)
                        except Exception:
                            pass

                        log_action("Iniciando saudação de startup (thread)")
                        TelegramService.send_startup_broadcast()
                        log_action("Saudação de startup finalizada (thread)")
                except Exception as exc:
                    try:
                        log_action(f"Erro na saudação de startup: {exc}")
                    except Exception:
                        app.logger.exception("Erro ao logar falha na saudação de startup")

            threading.Thread(target=_startup_greeting_task, daemon=True).start()
    except Exception:
        app.logger.exception("Falha ao disparar thread de saudação de startup")

    return app


def _register_relatorio_em_imagem(app: Flask) -> None:
    """Todo relatório em PDF do site também sai em imagem, bastando `?como=imagem` no endereço.

    Pedido do usuário em 17/12/2026: "quero que todos gerem relatórios em imagem tb...". Em vez de mexer numa
    a uma nas dezenas de telas que geram PDF (categoria, custódia, ferramentas, valor do estoque, consumo,
    histórico do colaborador, fornecedor...), a troca acontece na saída: a página monta o PDF como sempre e,
    se pediram imagem, ele vira PNG aqui. Relatório novo já nasce com imagem, sem ninguém lembrar disso.
    """
    from .services import relatorio_imagem

    @app.after_request
    def _converter_relatorio_em_imagem(response):
        try:
            if not relatorio_imagem.pediram_imagem(request.args):
                return response
            if (response.mimetype or "") != "application/pdf" or response.status_code != 200:
                return response
            response.direct_passthrough = False
            nome = relatorio_imagem.nome_da_imagem(
                (response.headers.get("Content-Disposition") or "").split("filename=")[-1].strip('";')
            )
            response.set_data(relatorio_imagem.pdf_para_png(response.get_data()))
            response.mimetype = "image/png"
            response.headers["Content-Type"] = "image/png"
            response.headers["Content-Disposition"] = f'inline; filename="{nome}"'
            response.headers["Content-Length"] = str(len(response.get_data()))
        except Exception:
            # Imagem é um atalho: se falhar, o PDF de sempre continua indo, em vez de a tela dar erro.
            app.logger.exception("falha ao converter o relatório em imagem")
        return response


def _register_system_maintenance_guard(app: Flask) -> None:
    allowed_endpoints = {
        "api_health",
        "auth.login_form",
        "auth.login_submit",
        "auth.login_photo_lookup",
        "auth.logout",
        "auth.management_login",
        "auth.session_activity",
        "static",
        "_legacy_login_get",
        "_legacy_login_post",
        "_legacy_logout_get",
    }
    allowed_prefixes = (
        "/api/health",
        "/auth/gestao",
        "/auth/login",
        "/auth/login-photo",
        "/auth/logout",
        "/auth/session-activity",
        "/favicon.ico",
        "/login",
        "/logout",
        "/static/",
    )

    def _lock_file_path() -> Path | None:
        raw_path = str(app.config.get("MAINTENANCE_LOCK_FILE") or "").strip()
        if not raw_path:
            return None
        path = Path(raw_path)
        if not path.is_absolute():
            path = Path(app.instance_path) / path
        return path

    def _read_lock_message(path: Path | None) -> str:
        if path is None or not path.exists():
            return ""
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _maintenance_message() -> str:
        configured = str(app.config.get("MAINTENANCE_MESSAGE") or "").strip()
        return configured or _read_lock_message(_lock_file_path())

    def _maintenance_enabled() -> bool:
        if bool(app.config.get("MAINTENANCE_MODE", False)):
            return True
        path = _lock_file_path()
        return bool(path and path.exists())

    def _request_allowed() -> bool:
        if request.method == "OPTIONS":
            return True
        if request.endpoint in allowed_endpoints:
            return True
        path = request.path or ""
        return any(path.startswith(prefix) for prefix in allowed_prefixes)

    @app.before_request
    def block_requests_during_system_maintenance():
        if not _maintenance_enabled() or _request_allowed():
            return None

        message = _maintenance_message()
        default_message = (
            "O GALINT esta em manutencao para atualizacao de codigo, compilacao ou implantacao. "
            "Qualquer perfil que entrar agora vera esta tela ate a liberacao."
        )
        if _request_expects_json():
            return jsonify({
                "success": False,
                "error": "SystemMaintenance",
                "message": message or default_message,
                "status_code": 503,
            }), 503

        return render_template(
            "mensageria_maintenance.html",
            maintenance_context={
                "page_title": "Sistema em manutenção",
                "kicker": "Atualização do sistema",
                "title": "Sistema em manutenção",
                "icon": "bi-tools",
                "copy": message or default_message,
                "notes": [
                    "A tela de login continua disponivel; depois de autenticar, o acesso operacional fica bloqueado por seguranca.",
                    "Nenhuma rotina do Almoxarifado, Administracao ou Mensageria deve ser usada enquanto este modo estiver ativo.",
                ],
            },
            maintenance_disable_global_tools=True,
            maintenance_hide_navigation=True,
        ), 503, {"Retry-After": "30"}


def _register_inactivity_middleware(app: Flask) -> None:
    """Registra middleware para monitorar inatividade e invalidar sessões expiradas."""
    from datetime import datetime
    from flask import session, request
    from flask_login import current_user
    
    @app.before_request
    def check_session_inactivity():
        """Verifica se a sessão expirou por inatividade conforme a configuração global."""
        def _expired_session_response(message: str):
            from flask import flash, redirect, session, url_for
            from flask_login import logout_user

            user_label = (
                getattr(current_user, "nome", None)
                or getattr(current_user, "matricula", None)
                or getattr(current_user, "id", None)
                or "usuario"
            )
            logout_user()
            session.clear()

            # 17/12/2026: o endereço de um fetch não é página — o keepalive da sessão é um POST. Mandá-lo no
            # `next` fazia o navegador abri-lo por GET depois de entrar, e dava HTTP 405 na cara da pessoa.
            # Quem estava numa página volta para ELA; sem página de origem, vai para o painel.
            from .utils.navegacao import pagina_de_origem

            origem = pagina_de_origem(request)
            login_url = url_for('auth.login_form', next=origem) if origem else url_for('auth.login_form')
            if _request_expects_json():
                return jsonify({
                    "success": False,
                    "error": "SessionExpired",
                    "message": message,
                    "login_url": login_url,
                    "status_code": 401,
                    "user": user_label,
                }), 401

            flash(message, 'warning')
            return redirect(login_url)

        # Ignora verificação para rotas públicas e API mobile (que tem seu próprio controle)
        if request.endpoint in ('auth.login_form', 'auth.login_submit', 'auth.login_photo_lookup', 'static', 'api_health'):
            return
        if request.path.startswith('/api/mobile/'):
            return
            
        if current_user.is_authenticated:
            login_at = session.get('login_at')
            last_activity = session.get('last_activity')
            now = datetime.utcnow()
            timeout_seconds = int(app.permanent_session_lifetime.total_seconds())

            if not login_at:
                login_at = now.isoformat()
                session['login_at'] = login_at
            
            if last_activity:
                last_activity_time = datetime.fromisoformat(last_activity)
                inactive_seconds = (now - last_activity_time).total_seconds()
                
                if inactive_seconds > timeout_seconds:
                    user_label = (
                        getattr(current_user, "nome", None)
                        or getattr(current_user, "matricula", None)
                        or getattr(current_user, "id", None)
                        or "usuario"
                    )
                    app.logger.info(
                        f"Sessão expirada por inatividade ({inactive_seconds:.0f}s): {user_label}"
                    )
                    return _expired_session_response(
                        'Sua sessão expirou após 2 horas sem interação. Por favor, faça login novamente.'
                    )
            
            # Só renova a atividade quando o frontend reporta interação real do usuário.
            if request.endpoint == 'auth.session_activity':
                session['last_activity'] = now.isoformat()
                session.permanent = True


def _register_restore_guard(app: Flask) -> None:
    """Bloqueia novas requisições durante restore para reduzir contenção no banco."""
    from .services.backup_restore_jobs import is_restore_running

    allowed_prefixes = (
        "/static/",
        "/auth/login",
        "/api/health",
        "/configuracoes/restaurar/status/",
    )

    @app.before_request
    def block_requests_during_restore():
        if not is_restore_running():
            return None

        path = request.path or ""
        if path.startswith(allowed_prefixes):
            return None

        if _request_expects_json():
            return jsonify({
                "success": False,
                "error": "RestoreInProgress",
                "message": "Restauração em andamento. Aguarde a conclusão para acessar o GALINT.",
                "status_code": 503,
            }), 503

        return (
            "<html><head><title>GALINT em restauração</title></head>"
            "<body style='font-family:Segoe UI,Arial,sans-serif;background:#08111f;color:#e5eefc;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;'>"
            "<div style='max-width:640px;padding:32px;border-radius:20px;background:#0f1b2f;border:1px solid rgba(125,211,252,.18);box-shadow:0 24px 56px rgba(2,8,23,.45)'>"
            "<h1 style='margin-top:0'>Restauração em andamento</h1>"
            "<p>O GALINT está implantando uma base e bloqueou novos acessos temporariamente para evitar corrupção e timeouts de lock.</p>"
            "<p>Atualize a página em instantes após a conclusão do processo.</p>"
            "</div></body></html>",
            503,
            {"Retry-After": "15"},
        )


def _register_workspace_window_token_auth(app: Flask) -> None:
    """Autentica a primeira carga das janelas nativas de trabalho via token assinado."""
    from datetime import datetime

    from flask import session
    from flask_login import current_user, login_user

    from .services.auth import get_workspace_window_user

    @app.before_request
    def authenticate_workspace_window_request():
        token = str(request.args.get("workspace_token") or request.headers.get("X-Galint-Workspace-Token") or "").strip()
        if not token:
            return None

        usuario = get_workspace_window_user(token)
        if usuario is None:
            return None

        current_user_id = current_user.get_id() if getattr(current_user, "is_authenticated", False) else None
        if current_user_id != usuario.matricula:
            login_user(usuario, remember=False, force=True)

        session["galint_is_admin"] = bool(getattr(usuario, "is_admin", 0))
        session["galint_user_id"] = str(getattr(usuario, "matricula", ""))

        now = datetime.utcnow().isoformat()
        session.setdefault("login_at", now)
        session.setdefault("last_activity", now)
        session.permanent = True
        return None


def _request_expects_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    if request.is_json:
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        best = request.accept_mimetypes.best_match(["application/json", "text/html"])
        return best == "application/json"
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return best == "application/json" and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]


def _build_error_context(exc: Exception, status_code: int) -> dict[str, object]:
    # Processo publicado (run_publico.py, 01/12/2026): na internet, o erro 500 não mostra o traceback nem a mensagem
    # interna (caminhos, SQL); o detalhe fica no log. Na rede local continua como antes.
    if current_app.config.get("GALINT_PUBLICO") and status_code >= 500:
        return {
            "status_code": status_code,
            "error_title": "Erro no servidor",
            "error_message": "Ocorreu uma falha inesperada. Tente de novo; se continuar, avise o almoxarifado.",
            "exception_type": "",
            "request_path": request.path,
            "request_method": request.method,
            "traceback_text": "",
            "show_traceback": False,
        }
    trace_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    return {
        "status_code": status_code,
        "error_title": "Erro de programação" if status_code >= 500 else "Falha na requisição",
        "error_message": str(exc) or "Ocorreu uma falha inesperada durante o processamento.",
        "exception_type": type(exc).__name__,
        "request_path": request.path,
        "request_method": request.method,
        "traceback_text": "".join(trace_lines).strip(),
        "show_traceback": status_code >= 500,
    }


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(HTTPException)
    def _handle_http_exception(exc: HTTPException):
        status_code = exc.code or 500
        if _request_expects_json():
            return jsonify({
                "success": False,
                "error": exc.name,
                "message": exc.description,
                "status_code": status_code,
            }), status_code
        return render_template("errors/exception.html", **_build_error_context(exc, status_code)), status_code

    @app.errorhandler(Exception)
    def _handle_unexpected_exception(exc: Exception):
        app.logger.exception("Unhandled application exception")
        if _request_expects_json():
            return jsonify({
                "success": False,
                "error": "Erro interno" if app.config.get("GALINT_PUBLICO") else type(exc).__name__,
                "message": "Erro interno do servidor." if app.config.get("GALINT_PUBLICO") else (str(exc) or "Erro interno do servidor."),
                "status_code": 500,
            }), 500
        return render_template("errors/exception.html", **_build_error_context(exc, 500)), 500


def _initialize_scheduler(app: Flask) -> None:
    """Inicializa o agendador de tarefas do Telegram."""
    try:
        if _background_services_disabled():
            return

        # Evitar duplicidade no reloader do Flask (debug)
        # Se use_reloader=False, WERKZEUG_RUN_MAIN não é setado, então iniciamos normalmente.
        try:
            if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") is not None and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
                app.logger.info(
                    "Scheduler ignorado no processo do reloader (WERKZEUG_RUN_MAIN!=true)"
                )
                return
        except Exception:
            pass

        from .services.scheduler_service import SchedulerService
        
        scheduler = SchedulerService()
        scheduler.schedule_telegram_alerts(app)
        scheduler.schedule_nfe_distribution(app)
        # watchdog para manter Telegram operacional (status + reinício de polling)
        try:
            scheduler.schedule_telegram_watchdog(app)
        except Exception:
            pass
        # Worker de contingência (Outbox) para garantir entrega eventual.
        try:
            scheduler.schedule_telegram_outbox_worker(app)
        except Exception:
            pass

        # Compatibilidade: retry antigo (tabela telegram_notifications) só quando Outbox estiver desabilitado.
        try:
            outbox_enabled = os.environ.get("GALINT_TELEGRAM_OUTBOX_ENABLED", "true").strip().lower() in ("1", "true", "yes")
            if not outbox_enabled:
                scheduler.schedule_telegram_retry_failed_notifications(app)
        except Exception:
            pass
        # Agendar limpeza diária de históricos (6 meses)
        try:
            scheduler.schedule_cleanup_old_history(app, days=180)
        except Exception:
            pass

        # Agendar limpeza de relatórios antigos (7 dias) às 12:00
        try:
            scheduler.schedule_report_cleanup(app, days=7)
        except Exception:
            pass
        
        # Bom dia (07:50) e fim de expediente (17:00) nos Avisos, todos os dias (02/12/2026, services/avisos_diarios.py).
        # O fim de expediente pelo Telegram só quando o Telegram estiver ativo, para não sair em dobro.
        try:
            scheduler.schedule_avisos_diarios(app)
        except Exception:
            app.logger.exception("Falha ao agendar os avisos diários")
        try:
            from .services.telegram_standby import telegram_em_espera

            if not telegram_em_espera():
                scheduler.schedule_end_of_workday_message(app)
        except Exception:
            pass
        
        # Salvar no app context para shutdown posterior
        app.extensions = getattr(app, "extensions", {})
        app.extensions["scheduler"] = scheduler
        
        # Registrar shutdown handler
        import atexit
        atexit.register(lambda: scheduler.shutdown())
    except Exception as e:
        import logging
        logging.warning(f"Falha ao inicializar scheduler: {e}")
