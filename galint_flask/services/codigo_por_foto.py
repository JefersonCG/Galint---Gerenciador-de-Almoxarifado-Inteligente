"""Lê os NÚMEROS da foto quando o código de barras não sai (17/12/2026).

Pedido do usuário, com dois prints do app: "Nenhum código lido" numa NF cujo código de barras estava cortado,
e a chave de acesso logo abaixo dele, legível — "se estivesse ligado e reconhecido os números e feito a
pesquisa para identificar por OCR não teríamos tantos problemas".

O código de barras do DANFE é só a chave de acesso, que vem impressa em números na linha "CHAVE DE ACESSO".
Quando a barra está cortada, suja ou fora de foco, o número continua lá. O mesmo vale para o código do item:
o EAN embaixo das barras. Esta leitura roda no servidor, onde o Tesseract já está instalado para o Ler NF —
o app só manda a foto.

Diferente de services/nf_ocr.ocr_image (que faz várias passadas e monta o DANFE inteiro), aqui a conta é só
achar sequências de dígitos válidas: uma passada de Tesseract resolve a maioria, e a segunda (texto esparso)
cobre a foto torta ou com pouco texto em volta.
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any

from . import nf_ocr

# Uma passada normal e, se nada sair, a de texto esparso (número solto no meio da foto).
TENTATIVAS = (6, 11)
TAMANHO_MAXIMO_MB = 12
# Largura de trabalho. O Ler NF amplia para 3.300 px porque precisa da letra de 6,5 pt dos itens; aqui só
# interessam dígitos grandes (chave e EAN), e em 2.000 px cada passada do Tesseract cai de ~9 s para ~2 s.
LARGURA = 2000


def _preparar(imagem):
    from PIL import ImageOps

    imagem = ImageOps.exif_transpose(imagem)
    if imagem.mode != "L":
        imagem = imagem.convert("L")
    if imagem.width != LARGURA:
        imagem = imagem.resize((LARGURA, max(1, int(imagem.height * LARGURA / imagem.width))))
    return ImageOps.autocontrast(imagem, cutoff=1)


def _passada(imagem, psm: int) -> list:
    """Tesseract numa imagem só, aceitando apenas dígitos: é o que esta leitura procura, e com a lista de
    caracteres fechada o reconhecimento erra menos (letra não vira número nem o contrário)."""
    import os
    import tempfile

    with tempfile.TemporaryDirectory(prefix="galint-codigo-") as tmp:
        caminho = os.path.join(tmp, "foto.png")
        imagem.save(caminho)
        tsv = nf_ocr._run_tesseract([
            caminho, "stdout", "-l", nf_ocr._language(), "--psm", str(psm),
            "-c", "preserve_interword_spaces=1",
            "-c", "tessedit_char_whitelist=0123456789 ",
            "tsv",
        ])
    linhas, _ = nf_ocr._lines_from_tsv(tsv, 0, float(imagem.width))
    if psm != 6:
        linhas = nf_ocr.group_words_into_lines([p for linha in linhas for p in linha.words], 0, float(imagem.width))
    return linhas


def _endireitar(imagem):
    """Tira a inclinação da foto (até 8 graus): o Tesseract não lê linha torta e a chave se perdia.

    Foto de celular quase nunca sai reta. O OSD do Tesseract (nf_ocr._detect_rotation) só resolve 90/180/270;
    aqui vale o tortinho de 2 a 8 graus. O ângulo certo é o que deixa as linhas de texto mais definidas: nele,
    a conta de pixels escuros por linha muda bruscamente de uma linha para a outra. Sem numpy, segue sem mexer.
    """
    try:
        import numpy as np
    except Exception:  # pragma: no cover
        return imagem

    cinza = imagem.convert("L")
    if cinza.width > 900:
        cinza = cinza.resize((900, max(1, int(cinza.height * 900 / cinza.width))))

    def nitidez(grau: float) -> float:
        teste = cinza.rotate(grau, expand=False, fillcolor=255) if grau else cinza
        escuro = (np.asarray(teste) < 160).sum(axis=1).astype(float)
        return float(((escuro[1:] - escuro[:-1]) ** 2).sum())

    graus = [passo / 2 for passo in range(-16, 17)]
    melhor = max(graus, key=nitidez)
    return imagem.rotate(melhor, expand=True, fillcolor=255) if abs(melhor) >= 0.5 else imagem


def _digitos_por_linha(linhas) -> list[list[str]]:
    """Sequências de dígitos, agrupadas pela linha em que foram lidas (correção de O→0 e I→1 do Ler NF).

    Guardar a linha importa: dentro de uma linha, pedaços vizinhos são a mesma sequência partida ("3326 1205
    ... 77 2 0196"), e emendar é certo. Entre linhas diferentes, emendar inventa número — foi assim que uma NF
    real virou uma chave de 44 dígitos que passava no dígito verificador e apontava para outra nota.
    """
    resultado: list[list[str]] = []
    for linha in linhas:
        palavras = [nf_ocr.fix_digits(palavra.text) for palavra in linha.words] or linha.text.split()
        grupos: list[str] = []
        for palavra in palavras:
            # Pontuação separa: "204,214" são dois números, "3326" é um grupo da chave.
            for pedaco in re.split(r"\D+", palavra):
                if pedaco:
                    grupos.append(pedaco)
        resultado.append(grupos)
    return resultado


def _digitos_das_linhas(linhas) -> list[str]:
    """As corridas de 8 dígitos ou mais, sem a divisão por linha (para os códigos de item e o texto lido)."""
    return [corrida for linha in _digitos_por_linha(linhas) for corrida in linha if len(corrida) >= 8]


def _codigos_de_item(corridas: list[str]) -> list[str]:
    """EAN/GTIN com dígito verificador certo.

    Vale a sequência inteira; só quando ela é curta (até 16 dígitos, ou seja, um EAN com um ou dois dígitos
    colados pelo OCR) vale também a janela de dentro. Varrer janelas de qualquer tamanho fabricava códigos:
    dentro de "123456789012" existe um "34567890" que passa no verificador e não é item nenhum.
    """
    achados: list[str] = []
    for corrida in corridas:
        if nf_ocr.is_valid_gtin(corrida) and corrida not in achados:
            achados.append(corrida)
            continue
        if len(corrida) > 16:
            continue
        for tamanho in (14, 13, 12, 8):
            for inicio in range(0, len(corrida) - tamanho + 1):
                janela = corrida[inicio:inicio + tamanho]
                if nf_ocr.is_valid_gtin(janela) and janela not in achados:
                    achados.append(janela)
    return achados


def _reler_a_linha_mais_numerica(imagem, linhas):
    """Recorta a linha com mais dígitos e devolve ela ampliada, para uma leitura de perto.

    Na primeira passada a chave sai quase certa, com um ou dois dígitos a menos ("...571960843959" lido como
    "...5719609439"): na foto inteira, cada dígito tem poucos pixels. Relendo só aquela linha, ampliada, os
    44 dígitos saem inteiros. É o que a pessoa faz quando aproxima a câmera.
    """
    melhor = None
    for linha in linhas:
        digitos = sum(caractere.isdigit() for caractere in linha.text)
        if digitos >= 30 and (melhor is None or digitos > melhor[0]):
            melhor = (digitos, linha)
    if melhor is None or not melhor[1].words:
        return None

    palavras = melhor[1].words
    x0 = min(palavra.x0 for palavra in palavras)
    x1 = max(palavra.x1 for palavra in palavras)
    y0 = min(palavra.y0 for palavra in palavras)
    y1 = max(palavra.y1 for palavra in palavras)
    # A faixa vai de ponta a ponta da foto: cortando pela caixa das palavras, o último grupo da chave ficava
    # de fora e a leitura vinha com 42 dígitos — chave nenhuma. Em cima e embaixo basta meia altura de linha.
    folga_y = max(4.0, (y1 - y0) * 0.5)
    recorte = imagem.crop((
        0, max(0, int(y0 - folga_y)),
        imagem.width, min(imagem.height, int(y1 + folga_y)),
    ))
    if recorte.width < 20 or recorte.height < 8:
        return None
    # Faixa fina: dá para ampliar bem sem deixar o Tesseract lento.
    escala = min(3.0, 5000 / float(recorte.width))
    if escala > 1.05:
        recorte = recorte.resize((int(recorte.width * escala), int(recorte.height * escala)))
    return recorte


def ler_codigos(dados: bytes, alvo: str = "tudo") -> dict[str, Any]:
    """Devolve {'chave': <44 dígitos ou None>, 'codigos': [EAN...], 'texto': <o que foi lido>}.

    `alvo` diz o que a tela está procurando — "chave" (NF), "item" (código de barras do produto) ou "tudo".
    Serve para parar na primeira passada que resolve: procurando a chave, um EAN achado no meio do caminho
    não encerra a busca (o protocolo de autorização do DANFE tem 15 dígitos e passa por GTIN).

    Levanta ValueError quando a foto não serve e OcrUnavailableError quando o Tesseract não está instalado.
    """
    if not dados:
        raise ValueError("FOTO VAZIA.")
    if len(dados) > TAMANHO_MAXIMO_MB * 1024 * 1024:
        raise ValueError(f"FOTO MAIOR QUE {TAMANHO_MAXIMO_MB} MB.")
    if nf_ocr.find_tesseract() is None:
        raise nf_ocr.OcrUnavailableError("LEITURA DE NÚMEROS INDISPONÍVEL NESTE SERVIDOR.")

    from PIL import Image

    try:
        imagem = Image.open(BytesIO(dados))
        imagem.load()
    except Exception as erro:  # arquivo que não é imagem
        raise ValueError("ESSE ARQUIVO NÃO É UMA FOTO.") from erro

    preparada = _preparar(imagem)
    # As barras do próprio código de barras são traços escuros e viram lixo no OCR (e estragam a conta do
    # ângulo). remove_table_lines, que no Ler NF apaga as bordas da tabela do DANFE, apaga as barras também.
    sem_barras = _endireitar(nf_ocr.remove_table_lines(preparada))
    variantes = [sem_barras, _endireitar(preparada)]

    melhor: dict[str, Any] = {"chave": None, "codigos": [], "texto": ""}
    for variante in variantes:
        for psm in TENTATIVAS:
            linhas = _passada(variante, psm)
            lido = _do_que_foi_lido(linhas)
            if not lido["chave"] and alvo in ("chave", "tudo"):
                # Segunda olhada, de perto, na linha mais numérica da foto.
                recorte = _reler_a_linha_mais_numerica(variante, linhas)
                for modo in ((7, 6) if recorte is not None else ()):
                    de_perto = _do_que_foi_lido(_passada(recorte, modo))
                    if de_perto["chave"]:
                        de_perto["codigos"] = de_perto["codigos"] or lido["codigos"]
                        lido = de_perto
                        break
            if lido["chave"] and alvo in ("chave", "tudo"):
                return lido
            if lido["codigos"] and alvo == "item":
                return lido
            if not melhor["chave"] and not melhor["codigos"] and (lido["chave"] or lido["codigos"]):
                melhor = lido
            elif not melhor["texto"]:
                melhor = lido

    return melhor


def _do_que_foi_lido(linhas) -> dict[str, Any]:
    por_linha = _digitos_por_linha(linhas)
    corridas = [corrida for linha in por_linha for corrida in linha if len(corrida) >= 8]
    return {
        "chave": nf_ocr.find_access_key(linhas) or _chave_das_linhas(por_linha),
        "codigos": _codigos_de_item(corridas),
        "texto": " ".join(corridas),
    }


def _chave_das_linhas(por_linha: list[list[str]]) -> str | None:
    """A chave impressa em 11 grupos de 4, lida de UMA linha só.

    O dígito verificador sozinho não serve de prova: ele deixa passar cerca de uma em cada onze sequências, e
    uma foto rende dezenas delas. Por isso a chave tem de sair de grupos inteiros de uma linha só, somando
    exatamente 44 dígitos — e não de um amontoado de números da nota, nem de pedaços de linhas diferentes.
    """
    for grupos in por_linha:
        # Grupos vizinhos DA MESMA LINHA que somem EXATAMENTE 44 dígitos: é assim que a chave é impressa
        # (11 grupos de 4, ou um bloco só). A linha quase sempre traz números de outra coluna junto
        # ("204 214  3326 1205 ..."), e a soma exata descarta esses sem descartar a chave.
        for inicio in range(len(grupos)):
            junto = ""
            for grupo in grupos[inicio:]:
                junto += grupo
                if len(junto) > 44:
                    break
                if len(junto) == 44 and nf_ocr.is_valid_access_key(junto):
                    return junto
    return None
