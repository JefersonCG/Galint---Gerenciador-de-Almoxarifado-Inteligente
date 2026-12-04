"""GALINT publicado (galint-almoxarifado.com.br), 01/12/2026. Roteiro: docs/implantacao/PUBLICACAO.md.

Mesmo sistema e mesmo banco do GALINT da rede local (porta 5000), num segundo processo só em 127.0.0.1:5010, que o
Cloudflare Tunnel (serviço CloudflaredGalint) publica no domínio. Como o Pipocas (run.py --publico):
- configuração de produção (sem DEBUG), cookie seguro e próprio (galint_publico);
- https informado pela Cloudflare (X-Forwarded-Proto, aceito só de 127.0.0.1) e IP real (CF-Connecting-IP) no limite de
  tentativas de login (services/login_tentativas.py);
- sem os serviços de fundo (agendador, backup, Telegram): eles rodam uma vez só, no processo da rede local;
- filtros de galint_flask/publico.py: só o domínio e o www, http → https e o que só vale no computador bloqueado.

Uso: .venv\\Scripts\\python.exe -u run_publico.py   (lido do .env: GALINT_PUBLIC_URL=https://galint-almoxarifado.com.br)
Ligado e desligado junto com o GALINT pelo botão (toggle/GalintControle.ps1) e pelo start_production.ps1.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

PORTA = 5010


def _dominio() -> str:
    endereco = (os.environ.get("GALINT_PUBLIC_URL") or "").strip().rstrip("/")
    partes = urlsplit(endereco)
    if partes.scheme != "https" or not partes.hostname or partes.path:
        sys.exit("Defina no .env GALINT_PUBLIC_URL com o endereço https, sem barra no fim "
                 "(ex.: GALINT_PUBLIC_URL=https://galint-almoxarifado.com.br).")
    return partes.hostname.lower()


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().with_name(".env"), override=False)
    dominio = _dominio()
    # Antes do create_app: estas variáveis são lidas na partida.
    os.environ["GALINT_DISABLE_BACKGROUND_SERVICES"] = "true"
    os.environ["GALINT_TELEGRAM_STARTUP_GREETING"] = "false"
    os.environ["GALINT_TELEGRAM_POLLING"] = "false"
    os.environ.setdefault("GALINT_IP_HEADER", "CF-Connecting-IP")
    os.environ["GALINT_FLASK_CONFIG"] = "production"

    from waitress import serve

    from galint_flask import create_app
    from galint_flask.publico import GalintPublico

    app = create_app("production")
    app.config.update(
        GALINT_PUBLICO=True,
        DEBUG=False,
        PREFERRED_URL_SCHEME="https",
        SESSION_COOKIE_NAME="galint_publico",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_NAME="galint_publico_lembrar",
        REMEMBER_COOKIE_SECURE=True,
    )
    app.wsgi_app = GalintPublico(app.wsgi_app, dominio)
    print(f"GALINT publicado: https://{dominio} -> http://127.0.0.1:{PORTA}", flush=True)
    serve(app, host="127.0.0.1", port=PORTA, threads=24, trusted_proxy="127.0.0.1",
          trusted_proxy_headers={"x-forwarded-proto"}, clear_untrusted_proxy_headers=True)


if __name__ == "__main__":
    main()
