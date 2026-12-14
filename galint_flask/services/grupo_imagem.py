"""Imagem (logo) por setor para o cabeçalho do grupo na Equipe (13/12/2026).

Pedido do usuário: "no grupo de terceirizados da KLES quero colocar uma imagem da empresa direto da internet, igual ao
que temos para itens". Sem nada novo no banco: a imagem é um arquivo em static/uploads/grupos/<slug>.webp, resolvido
pelo setor. Quando existe, vale no lugar do avatar automático do setor (services/avatares.py). O download por URL usa o
mesmo cuidado de segurança dos itens (ItemFotoService._ensure_url_safe: só host público, http/https, limite de tamanho).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from io import BytesIO
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps
import requests

from .item_foto_service import ItemFotoService

logger = logging.getLogger(__name__)

PASTA_REL = "uploads/grupos"
LADO = 256
PADDING = 16
MAX_KB = 120
EXTS = (".webp", ".png", ".jpg", ".jpeg")


def _slug(setor) -> str:
    """"TERCERIZADOS - KLES" -> "tercerizados-kles": nome de arquivo seguro, sem acento nem espaço."""
    texto = unicodedata.normalize("NFKD", str(setor or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-zA-Z0-9]+", "-", texto).strip("-").lower()


def _pasta() -> Path:
    pasta = Path(current_app.root_path) / "static" / "uploads" / "grupos"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def caminho_relativo(setor) -> str | None:
    """Caminho estático (uploads/grupos/<slug>.<ext>) da imagem do setor, se houver; senão None."""
    slug = _slug(setor)
    if not slug:
        return None
    pasta = Path(current_app.root_path) / "static" / "uploads" / "grupos"
    for ext in EXTS:
        arquivo = pasta / f"{slug}{ext}"
        if arquivo.is_file():
            return f"{PASTA_REL}/{arquivo.name}"
    return None


def _processar_e_salvar(raw: bytes, setor) -> str:
    slug = _slug(setor)
    if not slug:
        raise ValueError("Setor inválido.")
    if not raw:
        raise ValueError("Imagem vazia ou inválida.")
    try:
        imagem = ImageOps.exif_transpose(Image.open(BytesIO(raw)))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Arquivo não reconhecido como imagem.") from exc
    imagem = imagem.convert("RGBA") if imagem.mode in ("RGBA", "LA", "P") else imagem.convert("RGB").convert("RGBA")
    conteudo = max(LADO - PADDING * 2, 1)
    reduzida = ImageOps.contain(imagem, (conteudo, conteudo), Image.Resampling.LANCZOS)
    tela = Image.new("RGB", (LADO, LADO), (255, 255, 255))
    tela.paste(reduzida.convert("RGB"), ((LADO - reduzida.width) // 2, (LADO - reduzida.height) // 2), reduzida)
    pasta = _pasta()
    for ext in EXTS:  # tira versões anteriores (qualquer extensão)
        try:
            (pasta / f"{slug}{ext}").unlink()
        except OSError:
            pass
    destino = pasta / f"{slug}.webp"
    qualidade = 80
    while True:
        buffer = BytesIO()
        tela.save(buffer, format="WEBP", quality=qualidade, method=6)
        if buffer.tell() <= MAX_KB * 1024 or qualidade <= 40:
            destino.write_bytes(buffer.getvalue())
            break
        qualidade -= 10
    return f"{PASTA_REL}/{destino.name}"


def salvar_de_url(setor, url: str) -> str:
    """Baixa a imagem da URL (com as travas de segurança dos itens) e salva para o setor."""
    if not url:
        raise ValueError("URL da imagem não informada.")
    ItemFotoService._ensure_url_safe(url)
    headers = {"User-Agent": "GALINT/1.0 (+https://galint.local)"}
    try:
        resp = requests.get(url, stream=True, timeout=ItemFotoService.DOWNLOAD_TIMEOUT, headers=headers)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Não foi possível baixar a imagem.") from exc
    if resp.status_code >= 400:
        raise ValueError(f"Falha ao baixar imagem (HTTP {resp.status_code}).")
    tipo = (resp.headers.get("Content-Type") or "").lower()
    if tipo and not tipo.startswith("image/"):
        raise ValueError("URL não aponta para uma imagem válida.")
    max_bytes = int(ItemFotoService.DOWNLOAD_MAX_MB * 1024 * 1024)
    dados = BytesIO()
    baixado = 0
    for chunk in resp.iter_content(chunk_size=8192):
        if not chunk:
            continue
        baixado += len(chunk)
        if baixado > max_bytes:
            raise ValueError("Imagem muito grande.")
        dados.write(chunk)
    return _processar_e_salvar(dados.getvalue(), setor)


def salvar_de_arquivo(setor, file) -> str:
    if file is None or not getattr(file, "filename", ""):
        raise ValueError("Arquivo não enviado.")
    return _processar_e_salvar(file.read(), setor)


def remover(setor) -> bool:
    slug = _slug(setor)
    if not slug:
        return False
    pasta = _pasta()
    removido = False
    for ext in EXTS:
        arquivo = pasta / f"{slug}{ext}"
        if arquivo.is_file():
            try:
                arquivo.unlink()
                removido = True
            except OSError:
                pass
    return removido
