"""Upload NF: entrada só com o nome e visita de cortesia "só ver" (09/12/2026).

Pedido do usuário (print da tela inicial e da aba Ler NF): "quando o usuário clicar em 'Upload NF' na página home do
GALINT ele vai abrir uma caixa de login somente com o nome, e após vai pedir para escolher os arquivos em PDF para
enviar para a 'Uploads NFs' ... ao finalizar ele abrirá a página de documentos fiscais, e poderá navegar sem fazer
alterações, tudo ficará clicável mas não editável. Quando sair perde essa conexão de cortesia."

Respostas dele: entra só quem tem "Pode enviar NF" no cadastro; vale pela internet e pela rede; navega pelo site
todo, só vendo. Regras daqui:
- o nome tem de bater com o cadastro (inteiro, ou as primeiras palavras quando só uma pessoa marcada começa assim);
- administrador não entra só com o nome (quem digitasse o nome dele veria o site como administrador);
- erros contam no limite de tentativas do login (services/login_tentativas.py): 5 em 15 min bloqueiam por 15 min;
- a visita dura 30 min, acaba no Sair e ao fechar o navegador (cookie de sessão, sem "lembrar");
- na visita só passam GET/HEAD/OPTIONS, o envio dos PDFs e o Sair; o resto volta com "SÓ PARA VER".
A sessão do app e a do site da pessoa não mudam (não mexe em active_session_id).
"""
from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta

from flask import Flask, flash, jsonify, redirect, request, session, url_for

from ..models import Usuario

DURACAO = timedelta(minutes=30)
LIMITE_POR_VISITA = 60  # PDFs por visita: cada um ocupa o leitor (OCR) do PC; o fim do mês cabe folgado
CHAVE = "galint_cortesia"
AVISO_SO_VER = "VISITA DE CORTESIA: SÓ PARA VER."
AVISO_FIM = "VISITA DE CORTESIA ENCERRADA."
# Rotas que a visita usa além de olhar: mandar os PDFs e sair.
LIBERADAS = {"nf_leitura.uploads_arquivo", "auth.logout", "auth.session_activity", "static"}
# Fechadas para a visita até para olhar: configurações do sistema, backups, admin e Telegram. Algumas rotas do Telegram
# gravam por GET (desvincular, ligar/desligar, disparar alerta) e só pedem login; a página dele mostra o bot.
FECHADAS_PREFIXOS = ("/configuracoes", "/backups", "/admin", "/telegram")
FECHADAS_ENDPOINTS = {
    "condominium.admin_service_provider_document_download",  # gravam por GET (módulos em espera)
    "condominium.admin_condominium_dossier",
    "condominium_portal.dashboard",
}
ABERTAS_NAS_FECHADAS = {"config.theme_css"}  # as cores do site


def normalizar_nome(texto: str | None) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.upper().split())


def quem_envia(nome: str | None) -> Usuario | None:
    """Pessoa marcada com "Pode enviar NF" que tem este nome (ou o começo dele, se só uma começa assim)."""
    digitado = normalizar_nome(nome)
    if len(digitado) < 3:
        return None
    marcados = Usuario.ativos().filter(Usuario.pode_enviar_nf == 1).all()
    for usuario in marcados:
        if normalizar_nome(usuario.nome) == digitado:
            return usuario
    palavras = digitado.split()
    comecam = [u for u in marcados if normalizar_nome(u.nome).split()[: len(palavras)] == palavras]
    return comecam[0] if len(comecam) == 1 else None


def eh_administrador(usuario: Usuario) -> bool:
    valor = getattr(usuario, "is_admin", 0)
    return bool(valor) and str(valor).strip().lower() not in {"0", "false", "nao", "não"}


def entrar(usuario: Usuario) -> None:
    from flask_login import login_user

    session.clear()
    login_user(usuario, remember=False, force=True)
    agora = datetime.utcnow()
    session[CHAVE] = {"matricula": usuario.matricula, "ate": (agora + DURACAO).isoformat()}
    session["galint_is_admin"] = False
    session["galint_user_id"] = str(usuario.matricula)
    session["login_at"] = agora.isoformat()
    session["last_activity"] = agora.isoformat()
    session.permanent = False


def ativa() -> bool:
    return bool(session.get(CHAVE))


def pode_mandar_mais() -> bool:
    return int((session.get(CHAVE) or {}).get("enviados") or 0) < LIMITE_POR_VISITA


def contar_envio() -> None:
    dados = dict(session.get(CHAVE) or {})
    if dados:
        dados["enviados"] = int(dados.get("enviados") or 0) + 1
        session[CHAVE] = dados


def _espera_json() -> bool:
    if request.path.startswith("/api/") or request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    melhor = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return melhor == "application/json" and request.accept_mimetypes[melhor] > request.accept_mimetypes["text/html"]


def _encerrar():
    from flask_login import logout_user

    logout_user()
    session.clear()
    if _espera_json():
        return jsonify({"success": False, "error": "SessionExpired", "message": AVISO_FIM,
                        "login_url": url_for("auth.login_form")}), 401
    flash(AVISO_FIM, "info")
    return redirect(url_for("auth.login_form"))


def _so_ver():
    """Gancho de cada requisição: a visita de cortesia olha tudo e não grava nada."""
    dados = session.get(CHAVE)
    if not dados:
        return None
    from flask_login import current_user

    if not getattr(current_user, "is_authenticated", False) or str(getattr(current_user, "matricula", "")) != str(dados.get("matricula")):
        session.pop(CHAVE, None)
        return None
    try:
        vencida = datetime.utcnow() >= datetime.fromisoformat(str(dados.get("ate")))
    except ValueError:
        vencida = True
    if vencida and request.endpoint != "static":
        return _encerrar()
    session.permanent = False  # fecha com o navegador (o "session-activity" do site liga o permanente)
    caminho = request.path or ""
    fechada = request.endpoint not in ABERTAS_NAS_FECHADAS and (
        request.endpoint in FECHADAS_ENDPOINTS
        or any(caminho == prefixo or caminho.startswith(prefixo + "/") for prefixo in FECHADAS_PREFIXOS)
    )
    if not fechada and (request.method in ("GET", "HEAD", "OPTIONS") or request.endpoint in LIBERADAS):
        return None
    if _espera_json():
        return jsonify({"success": False, "ok": False, "error": "SomenteLeitura", "message": AVISO_SO_VER,
                        "mensagem": AVISO_SO_VER}), 403
    flash(AVISO_SO_VER, "warning")
    volta = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else None
    return redirect(url_for("nf.nf_index") if fechada or not volta else volta)


def registrar(app: Flask) -> None:
    app.before_request(_so_ver)

    @app.context_processor
    def _cortesia_no_template():
        return {"visita_de_cortesia": ativa()}
