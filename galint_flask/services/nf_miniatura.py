"""Miniatura da 1ª página da NF enviada (09/12/2026).

Pedido do usuário (print da página Uploads NFs): "coloque aqui a imagem das NF digitalizadas e clicaveis. e remove o
botão Ver NF, pois a miniatura da imagem da NF já fará isso".

A 1ª página do PDF ou a própria foto vira um WebP de 240 px de largura em instance/nf_leituras/miniaturas/<id>.webp,
refeito só se o arquivo da NF for mais novo. Fica fora do static: a miniatura só aparece para quem pode ver o arquivo (a
mesma regra da rota "arquivo").

- O PDF é desenhado num processo separado (pypdfium2, o mesmo do Ler NF): o PDFium não aceita duas threads ao mesmo
  tempo e o OCR da fila já o usa. Um PDF que derrube o PDFium derruba só esse processo, não o GALINT.
- Cada miniatura leva cerca de 1 s. A página pede várias juntas e o waitress tem poucas threads, então elas são feitas
  uma por vez numa fila própria. A rota responde na hora com ESPERANDO (HTTP 503) e a página pergunta de novo.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps

from ..models import NFLeitura
from . import nf_leitura_service, nf_ocr

logger = logging.getLogger(__name__)

LARGURA = 240
QUALIDADE = 82
ESPERA_SEGUNDOS = 60
ESPERANDO = "esperando"

_FILA: ThreadPoolExecutor | None = None
_TRAVA = threading.Lock()
_NA_FILA: set[int] = set()
_FALHARAM: set[tuple[int, float]] = set()  # (leitura, data do arquivo) que não abriram: não tenta a cada abertura

# Roda com "python -I -c": recebe o PDF, o arquivo de saída, a largura e a qualidade.
_DESENHAR_PDF = r"""
import sys
import pypdfium2 as pdfium
from PIL import Image
origem, destino, largura = sys.argv[1], sys.argv[2], int(sys.argv[3])
documento = pdfium.PdfDocument(origem)
pagina = documento[0]
imagem = pagina.render(scale=max(0.2, (largura * 2) / (pagina.get_width() or 595))).to_pil().convert("RGB")
imagem.thumbnail((largura, largura * 2), Image.LANCZOS)
imagem.save(destino, "WEBP", quality=int(sys.argv[4]))
"""


def _fila() -> ThreadPoolExecutor:
    global _FILA
    with _TRAVA:
        if _FILA is None:
            _FILA = ThreadPoolExecutor(max_workers=1, thread_name_prefix="galint-nf-miniatura")
        return _FILA


def _e_pdf(origem: Path) -> bool:
    with origem.open("rb") as arquivo:
        return arquivo.read(5) == b"%PDF-" or origem.suffix.lower() in nf_ocr.PDF_SUFFIXES


def _desenhar_pdf(origem: Path, destino: Path) -> None:
    subprocess.run(
        [sys.executable, "-I", "-c", _DESENHAR_PDF, str(origem), str(destino), str(LARGURA), str(QUALIDADE)],
        check=True,
        capture_output=True,
        timeout=ESPERA_SEGUNDOS,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _desenhar_foto(origem: Path, destino: Path) -> None:
    with Image.open(origem) as foto:
        imagem = ImageOps.exif_transpose(foto).convert("RGB")
    imagem.thumbnail((LARGURA, LARGURA * 2), Image.LANCZOS)
    imagem.save(destino, "WEBP", quality=QUALIDADE)


def _fazer(reading_id: int, origem: Path, destino: Path, marca: tuple[int, float]) -> None:
    # O GALINT da rede (5000) e o da internet (5010) gravam na mesma pasta: cada processo no seu temporário.
    temporario = destino.with_name(f"{destino.stem}.{os.getpid()}.tmp.webp")
    try:
        if _e_pdf(origem):
            _desenhar_pdf(origem, temporario)
        else:
            _desenhar_foto(origem, temporario)
        temporario.replace(destino)
    except Exception as exc:  # noqa: BLE001 - PDF quebrado ou foto ilegível: fica o ícone do PDF
        detalhe = (getattr(exc, "stderr", b"") or b"")[-400:].decode("utf-8", "replace")
        logger.warning("Miniatura da NF %s: %s %s", reading_id, exc, detalhe)
        temporario.unlink(missing_ok=True)
        _FALHARAM.add(marca)
    finally:
        with _TRAVA:
            _NA_FILA.discard(reading_id)


def caminho(reading: NFLeitura) -> Path | str | None:
    """A miniatura pronta; ESPERANDO enquanto a fila a faz; None sem arquivo ou se ele não abre."""
    origem = nf_leitura_service.reading_file_path(reading)
    if not origem.is_file():
        return None
    pasta = Path(current_app.instance_path) / "nf_leituras" / "miniaturas"
    destino = pasta / f"{int(reading.id)}.webp"
    if destino.is_file() and destino.stat().st_mtime >= origem.stat().st_mtime:
        return destino
    marca = (int(reading.id), origem.stat().st_mtime)
    if marca in _FALHARAM:
        return None
    pasta.mkdir(parents=True, exist_ok=True)
    fila = _fila()
    with _TRAVA:
        if marca[0] not in _NA_FILA:
            _NA_FILA.add(marca[0])
            fila.submit(_fazer, marca[0], origem, destino, marca)
    return ESPERANDO
