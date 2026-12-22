"""Avatares de quem não tem foto (09/12/2026).

Pedido do usuário (print do "Novo usuário" com o campo Foto marcado): "crie lugar para entrar imagens de avatares quando
o usuário não tiver foto, o avatar vai entrar quando for escolhido".

- Galeria: os padrões do sistema (static/img/avatares: os 12 avatares por setor que o usuário mandou, ver CREDITOS.txt)
  e os que o administrador acrescenta pelo cadastro (static/uploads/avatares, fora do git, como as fotos). Na galeria, o
  avatar do setor da pessoa vem primeiro.
- A escolha fica em Usuario.avatar (caminho dentro de /static). A foto de verdade continua mandando: o avatar só aparece
  quando a pessoa não tem foto (ToolCustodyService.get_employee_photo_path).
- Avatar acrescentado vira um quadrado de 256 px em WebP; apagar um avatar acrescentado faz quem o usava voltar ao
  automático (o caminho guardado deixa de existir).

09/12/2026, depois (print do JENIFER com "J" no círculo): "é para entrar o avatar aqui... coloca em todos os seus
respectivos avatares. e deixa os avatares em um tamanho amigável".
- Sem avatar escolhido, vale o do setor da pessoa (automatico): setor, depois cargo; administrador sem setor conhecido
  fica com o do ALMOXARIFADO. Nada é gravado no banco: pessoa nova e troca de setor já saem certas.
- Os 12 padrões foram recortados no busto (cabeça e ombros, 320 px do original de 512, do topo): no círculo pequeno a
  figura inteira deixava o rosto minúsculo. Depois, no mesmo dia: "as imagens podem ser maiores e que mostre as
  ferramentas que os avatares estiverem. para assimilarem": o recorte voltou a pegar as mãos com as ferramentas (480 px
  do topo do original, guardados em 320 px) e os círculos cresceram (cartão 150 px, colaborador 88, Equipe 52).
- Ainda em 09/12/2026, "temos uma pasta zipada com novos 'avatares v3' ... coloca eles dentro do sistema": os v3 têm dois
  por setor. O 1º fica com o nome de sempre (SUPERVISOR.png), para não perder a escolha de quem já tinha um; o 2º vira
  SUPERVISOR_2.png. O automático é o 1º; o 2º aparece logo ao lado na galeria. Os v3 vão inteiros (já vêm enquadrados
  com as ferramentas), em 320 px e 256 cores.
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
# 14/12/2026: os avatares em alta resolução (2048 px, PNG) passavam de 8 MB e eram recusados mesmo o resultado sendo um
# WebP de 256 px minúsculo ("GUARDIÃO NEGRO.png: MAIOR QUE 8 MB"). O teto só evita arquivos absurdos; subido para 25 MB.
MAXIMO_MB = 25
MAXIMO_POR_ENVIO = 30
# Nome de cada avatar padrão (o arquivo vem sem acento) e outros nomes do mesmo setor no cadastro.
NOMES = {
    "BOMBEIRO_HIDRAULICO": "BOMBEIRO HIDRÁULICO",
    "OFICIAL_DE_ELETRICA": "OFICIAL DE ELÉTRICA",
    "OFICIAL_DE_MANUTENCAO": "OFICIAL DE MANUTENÇÃO",
    "TECNICO_CFTV": "TÉCNICO CFTV",
    "GUARDIAO": "GUARDIÃO DE PISCINA",
}
OUTROS_SETORES = {
    "TERCEIRIZADOS": ("TERCERIZADOS", "SERVICOS GERAIS"),
    "OFICIAL_DE_MANUTENCAO": ("1/2 OFICIAL DE MANUTENCAO", "MEIO OFICIAL DE MANUTENCAO"),
    "JARDIM": ("JARDINAGEM", "JARDINEIRO", "JARDINEIROS", "JARDINEIRO TERCEIRIZADO", "JARDINEIROS TERCEIRIZADOS"),
    # 14/12/2026: guardião de piscina (salva-vidas), negro e caucasiano; casa o setor escrito de um jeito ou de outro.
    "GUARDIAO": ("GUARDIAO DE PISCINA", "SALVA VIDAS", "SALVA-VIDAS"),
}
SEGUNDO = "_2"  # SUPERVISOR_2.png: o 2º avatar do setor (v3)


def _base(stem: str) -> str:
    """SUPERVISOR_2 -> SUPERVISOR (o 2º avatar vale para o mesmo setor do 1º)."""
    texto = stem.upper()
    return texto[: -len(SEGUNDO)] if texto.endswith(SEGUNDO) and len(texto) > len(SEGUNDO) else texto
DO_ADMINISTRADOR = "ALMOXARIFADO"  # administrador sem setor que bata com um avatar (contas "Administrador", "Admin Test")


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
            base = _base(arquivo.stem)
            nome = "" if proprio else NOMES.get(base, base.replace("_", " "))
            setores = [] if proprio else [normalizar(base), *OUTROS_SETORES.get(base, ())]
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


def automatico(setor: Any = None, cargo: Any = None, admin: Any = False) -> str | None:
    """O avatar padrão do setor (depois o do cargo; administrador sem nenhum dos dois: ALMOXARIFADO)."""
    padroes = [a for a in listar() if not a["acrescentado"]]
    # 22/12/2026 ("os avatares tem que aparecerem nas imagens, não esqueça"): o setor com a empresa depois do traço
    # ("TERCERIZADOS - KLES") também vale pelo que vem antes dele ("TERCERIZADOS"); antes ficava sem avatar.
    chaves: list[str] = []
    for texto in (setor, cargo):
        chave = normalizar(texto)
        if chave:
            chaves.append(chave)
            if " - " in chave:
                chaves.append(chave.split(" - ", 1)[0].strip())
    for chave in chaves:
        for avatar in padroes:
            if chave in {normalizar(s) for s in avatar["setores"]}:
                return avatar["caminho"]
    if admin:
        for avatar in padroes:
            if Path(avatar["caminho"]).stem.upper() == DO_ADMINISTRADOR:
                return avatar["caminho"]
    return None


def do_usuario(usuario: Any) -> str | None:
    """O avatar escolhido no cadastro; sem escolha (ou apagado), o automático do setor."""
    if usuario is None:
        return None
    caminho = str(getattr(usuario, "avatar", None) or "").strip()
    if caminho and valido(caminho):
        return caminho
    return automatico(getattr(usuario, "setor", None), getattr(usuario, "cargo", None), getattr(usuario, "is_admin", False))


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
