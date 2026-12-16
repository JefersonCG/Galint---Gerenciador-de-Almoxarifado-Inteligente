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
