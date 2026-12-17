"""Quem chegou numa rota de dados pela barra de endereços do navegador.

16/12/2026: abrir /api/custody/active numa aba (histórico, aba restaurada, atalho antigo) despejava a lista de
ferramentas em JSON cru na tela. Rota de dados é para o script da página, não para o olho de ninguém: quem chega
navegando vai para a página que mostra aquilo.
"""
from __future__ import annotations

from flask import Request


def abriu_no_navegador(request: Request) -> bool:
    """True quando a requisição é a navegação de uma aba, e não um fetch da página nem o app.

    O navegador marca a navegação de documento em Sec-Fetch-Dest. Onde esse cabeçalho não vem, sobra o Accept: a
    aba pede HTML e não pede JSON, enquanto fetch e app pedem JSON (ou */*, que aceita os dois).
    """
    destino = (request.headers.get("Sec-Fetch-Dest") or "").strip().lower()
    if destino:
        return destino == "document"

    aceita = request.accept_mimetypes
    return bool(aceita.accept_html) and not bool(aceita.accept_json)


def pagina_de_origem(request: Request) -> str:
    """O endereço para onde a pessoa volta depois de entrar — vazio quando não há página de origem.

    17/12/2026, print do usuário (HTTP 405 "MethodNotAllowed", GET /auth/session-activity): o endereço de um
    fetch não é página. O keepalive da sessão é um POST que só o script faz; sem sessão valendo ele virava o
    `next` da entrada, e o navegador abria aquele endereço por GET depois que a pessoa entrava — tela de erro no
    lugar do trabalho. Na navegação de uma aba o endereço é a própria página; num fetch, a página é o Referer.
    """
    if abriu_no_navegador(request):
        return request.url
    return (request.headers.get("Referer") or "").strip()
