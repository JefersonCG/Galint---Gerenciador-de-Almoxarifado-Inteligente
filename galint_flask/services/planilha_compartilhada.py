"""Planilha do pedido de compra pelo WhatsApp (03/12/2026).

Pedido do usuário (print do botão Exportar XLS da Projeção de Compras): "preciso que ao clicar me dê 2 opções: salvar
no computador e mandar direto para WhatsApp. Outra coisa, quero que o nome do arquivo fique assim em maiúsculo:
MATERIAIS COMPRA-dd.mm.aa".

O navegador não consegue anexar um .xlsx no WhatsApp (o compartilhamento do Chrome só aceita imagem, PDF, texto e
mídia). Então a planilha fica guardada aqui e vai um link pelo endereço publicado (GALINT_PUBLIC_URL), que quem recebe
abre de qualquer lugar. Como o cartão em imagem (services/cartao_movimento.py): o nome do arquivo (32 hex aleatórios)
é a senha do link, e a planilha some sozinha depois de 7 dias.
"""
from __future__ import annotations

import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

from flask import current_app, request

GUARDAR_POR_SEGUNDOS = 7 * 24 * 3600
_TOKEN = re.compile(r"^[0-9a-f]{32}$")


def nome_da_compra(quando: datetime) -> str:
    """MATERIAIS COMPRA-03.12.26 (sem a extensão)."""
    return f"MATERIAIS COMPRA-{quando:%d.%m.%y}"


def _pasta() -> Path:
    pasta = Path(current_app.instance_path) / "planilhas_compartilhadas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def guardar(conteudo: bytes, nome: str) -> str:
    """Guarda a planilha e devolve o token. As de mais de 7 dias são apagadas."""
    pasta = _pasta()
    limite = time.time() - GUARDAR_POR_SEGUNDOS
    for antigo in list(pasta.glob("*.xlsx")) + list(pasta.glob("*.nome")):
        try:
            if antigo.stat().st_mtime < limite:
                antigo.unlink()
        except OSError:
            pass
    token = uuid.uuid4().hex
    (pasta / f"{token}.xlsx").write_bytes(conteudo)
    (pasta / f"{token}.nome").write_text(nome, encoding="utf-8")
    return token


def abrir(token: str) -> tuple[Path, str] | None:
    """(arquivo, nome com .xlsx) ou None quando o token não existe, venceu ou não tem o formato."""
    if not _TOKEN.match(str(token or "")):
        return None
    pasta = _pasta()
    arquivo = pasta / f"{token}.xlsx"
    if not arquivo.is_file() or arquivo.stat().st_mtime < time.time() - GUARDAR_POR_SEGUNDOS:
        return None
    try:
        nome = (pasta / f"{token}.nome").read_text(encoding="utf-8").strip()
    except OSError:
        nome = ""
    return arquivo, f"{nome or 'MATERIAIS COMPRA'}.xlsx"


def endereco(caminho: str) -> str:
    """Link completo: pelo endereço publicado, para abrir fora da rede; sem ele, pelo endereço deste pedido."""
    base = (os.environ.get("GALINT_PUBLIC_URL") or "").strip().rstrip("/") or request.host_url.rstrip("/")
    return base + caminho
