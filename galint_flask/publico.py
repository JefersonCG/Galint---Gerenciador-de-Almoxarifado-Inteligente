"""GALINT publicado na internet (run_publico.py), 01/12/2026.

Pedido do usuário: "deixe o GALINT pronto para ser publicado e operar como o Pipocas". Mesmo modelo do Pipocas
(PipoKas-do-Biel/pipoca/publico.py e run.py --publico): o domínio próprio (galint-almoxarifado.com.br) chega pela
Cloudflare e pelo Cloudflare Tunnel a um SEGUNDO processo do mesmo sistema, com o mesmo banco, só em 127.0.0.1:5010.
O GALINT da rede local (0.0.0.0:5000) não muda.

Atrás do túnel, todo acesso chega como se viesse do próprio computador. Por isso este processo:
- atende só o domínio e o www (o www vai para o domínio); outro nome recebe 404;
- manda para https quem chega pela Cloudflare com http (senão a senha viajaria aberta até a Cloudflare e o cookie
  seguro não valeria);
- bloqueia (404) o que só vale no computador: o webhook do Telegram, restaurar backup, converter e implantar banco e a
  foto pela matrícula na tela de login (na internet, ela mostraria quem é quem antes do login).
"""
from __future__ import annotations

from urllib.parse import quote

PREFIXOS_SO_LOCAIS = (
    "/telegram/webhook",
    "/configuracoes/telegram/webhook",
    "/configuracoes/restaurar",
    "/configuracoes/conversionengine",
    "/auth/login-photo",
)
NOMES_LOCAIS = frozenset({"127.0.0.1", "localhost"})  # conferência local (scripts/instalar-tunel.ps1 -Conferir)


def _host(environ) -> str:
    return environ.get("HTTP_HOST", "").split(":")[0].strip().lower()


def _caminho(environ) -> str:
    # PATH_INFO chega decodificado em latin-1 (WSGI); volta para UTF-8 antes de codificar na URL.
    return environ.get("PATH_INFO", "/").encode("latin-1").decode("utf-8", "replace")


def _responder(start_response, status: str, texto: str = "", cabecalhos: list | None = None):
    corpo = texto.encode("utf-8")
    start_response(status, [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(corpo)))] + (cabecalhos or []))
    return [corpo]


class GalintPublico:
    """Filtro WSGI do processo publicado (veja o começo do arquivo)."""

    def __init__(self, wsgi_app, dominio: str):
        self.wsgi_app = wsgi_app
        self.dominio = dominio.strip().lower()
        self.www = f"www.{self.dominio}"

    def __call__(self, environ, start_response):
        host = _host(environ)
        caminho = _caminho(environ)
        consulta = environ.get("QUERY_STRING", "")
        if host not in (self.dominio, self.www) and host not in NOMES_LOCAIS:
            return _responder(start_response, "404 Not Found", "Endereço desconhecido.")
        pela_cloudflare = bool(environ.get("HTTP_CF_CONNECTING_IP"))
        if host == self.www or (pela_cloudflare and environ.get("wsgi.url_scheme") == "http"):
            destino = f"https://{self.dominio}{quote(caminho, safe='/')}" + (f"?{consulta}" if consulta else "")
            return _responder(start_response, "301 Moved Permanently", "", [("Location", destino)])
        if any(caminho == prefixo or caminho.startswith(prefixo.rstrip("/") + "/") for prefixo in PREFIXOS_SO_LOCAIS):
            return _responder(start_response, "404 Not Found", "Não disponível pela internet.")
        return self.wsgi_app(environ, start_response)
