"""Avatares de quem não tem foto (09/12/2026).

Pedido do usuário (print do "Novo usuário" com o campo Foto marcado): "crie lugar para entrar imagens de avatares quando
o usuário não tiver foto, o avatar vai entrar quando for escolhido".

- Galeria: os padrões do sistema (static/img/avatares: os 12 avatares por setor que o usuário mandou, ver CREDITOS.txt)
  e os que o administrador acrescenta pelo cadastro (static/uploads/avatares, fora do git, como as fotos). Na galeria, o
  avatar do setor da pessoa vem primeiro.
- A escolha fica em Usuario.avatar (caminho dentro de /static). A foto de verdade continua mandando: o avatar só aparece
  quando a pessoa não tem foto (ToolCustodyService.get_employee_photo_path).
- Avatar acrescentado vira um quadrado de 256 px em WebP; apagar um avatar acrescentado faz quem o usava voltar às
  iniciais (o caminho guardado deixa de existir).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from flask import current_app

PADRAO = ("img", "avatares")
ACRESCENTADOS = ("uploads", "avatares")
EXTENSOES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
LADO = 256
MAXIMO_MB = 8
MAXIMO_POR_ENVIO = 30
# Nome de cada avatar padrão (o arquivo vem sem acento) e outros nomes do mesmo setor no cadastro.
NOMES = {
    "BOMBEIRO_HIDRAULICO": "BOMBEIRO HIDRÁULICO",
    "OFICIAL_DE_ELETRICA": "OFICIAL DE ELÉTRICA",
    "OFICIAL_DE_MANUTENCAO": "OFICIAL DE MANUTENÇÃO",
    "TECNICO_CFTV": "TÉCNICO CFTV",
}
OUTROS_SETORES = {
    "TERCEIRIZADOS": ("TERCERIZADOS", "SERVICOS GERAIS"),
    "OFICIAL_DE_MANUTENCAO": ("1/2 OFICIAL DE MANUTENCAO", "MEIO OFICIAL DE MANUTENCAO"),
}


def normalizar(texto: str | None) -> str:
    import unicodedata

    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.upper().replace("_", " ").split())


def _static() -> Path:
    return Path(current_app.root_path) / "static"


def _pasta(partes: tuple[str, ...], *, criar: bool = False) -> Path:
    pasta = _static().joinpath(*partes)
    if criar:
        pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def listar() -> list[dict[str, Any]]:
    """Avatares da galeria: os padrões primeiro, depois os acrescentados (o mais novo por último)."""
    saida: list[dict[str, Any]] = []
    for partes, proprio in ((PADRAO, False), (ACRESCENTADOS, True)):
        pasta = _pasta(partes)
        if not pasta.is_dir():
            continue
        arquivos = [p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSOES]
        arquivos.sort(key=(lambda p: p.stat().st_mtime) if proprio else (lambda p: p.name))
        for arquivo in arquivos:
            nome = "" if proprio else NOMES.get(arquivo.stem.upper(), arquivo.stem.replace("_", " ").upper())
            setores = [] if proprio else [normalizar(arquivo.stem), *OUTROS_SETORES.get(arquivo.stem.upper(), ())]
            saida.append({"caminho": "/".join([*partes, arquivo.name]), "acrescentado": proprio, "nome": nome,
                          "setores": setores})
    return saida


def valido(caminho: str | None) -> bool:
    """Caminho de um avatar que existe na galeria (nada fora das duas pastas)."""
    texto = str(caminho or "").strip().replace("\\", "/")
    if not texto:
        return False
    partes = tuple(texto.split("/"))
    if len(partes) != 3 or partes[:2] not in (PADRAO, ACRESCENTADOS) or partes[2] in {"", ".", ".."}:
        return False
    arquivo = _pasta(partes[:2]) / partes[2]
    return arquivo.suffix.lower() in EXTENSOES and arquivo.is_file()


def do_usuario(usuario: Any) -> str | None:
    caminho = str(getattr(usuario, "avatar", None) or "").strip()
    return caminho if caminho and valido(caminho) else None


def acrescentar(arquivos: list[Any]) -> tuple[list[str], list[str]]:
    """Grava as imagens enviadas como avatares (quadrado central de 256 px, WebP). Devolve (gravados, erros)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    gravados: list[str] = []
    erros: list[str] = []
    validos = [a for a in arquivos if a is not None and getattr(a, "filename", "")]
    if len(validos) > MAXIMO_POR_ENVIO:
        raise ValueError(f"MANDE ATÉ {MAXIMO_POR_ENVIO} IMAGENS POR VEZ.")
    pasta = _pasta(ACRESCENTADOS, criar=True)
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    for indice, arquivo in enumerate(validos, start=1):
        nome = str(arquivo.filename)
        if Path(nome).suffix.lower() not in EXTENSOES:
            erros.append(f"{nome}: SÓ PNG, JPG, WEBP OU GIF.")
            continue
        dados = arquivo.read()
        if len(dados) > MAXIMO_MB * 1024 * 1024:
            erros.append(f"{nome}: MAIOR QUE {MAXIMO_MB} MB.")
            continue
        try:
            from io import BytesIO

            imagem = Image.open(BytesIO(dados))
            imagem = ImageOps.exif_transpose(imagem).convert("RGBA")
        except (UnidentifiedImageError, OSError, ValueError):
            erros.append(f"{nome}: NÃO É UMA IMAGEM.")
            continue
        quadrado = ImageOps.fit(imagem, (LADO, LADO), method=Image.LANCZOS)
        fundo = Image.new("RGBA", quadrado.size, (255, 255, 255, 255))
        fundo.alpha_composite(quadrado)
        destino = pasta / f"avatar_{carimbo}_{indice:02d}.webp"
        fundo.convert("RGB").save(destino, "WEBP", quality=88)
        gravados.append("/".join([*ACRESCENTADOS, destino.name]))
    return gravados, erros


def remover(caminho: str) -> bool:
    """Apaga um avatar acrescentado (os padrões do sistema não saem)."""
    texto = str(caminho or "").strip().replace("\\", "/")
    partes = tuple(texto.split("/"))
    if len(partes) != 3 or partes[:2] != ACRESCENTADOS or not valido(texto):
        return False
    (_pasta(ACRESCENTADOS) / partes[2]).unlink(missing_ok=True)
    return True
