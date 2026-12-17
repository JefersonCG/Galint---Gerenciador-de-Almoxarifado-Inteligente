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


def _bandas_de_barras(cinza, largura_analise: int = 1000):
    """Onde estão os códigos de barras na foto, pelas COLUNAS pretas altas e contínuas.

    O que distingue o código de barras do texto e das linhas da tabela: dezenas de colunas pretas inteiras,
    altas e terminando todas na mesma altura. Letra tem traço curto e irregular; borda de tabela é uma coluna
    só. (A primeira versão contava transições claro/escuro por linha e trazia o cabeçalho da nota como se
    fosse código de barras — a tira saía no lugar errado e nada era lido.)

    A conta é feita numa cópia pequena (1.000 px) e devolvida em proporção (0 a 1) da imagem, para servir em
    qualquer tamanho. Devolve [(y0, y1, x0, x1), ...], de cima para baixo.
    """
    try:
        import numpy as np
    except Exception:  # pragma: no cover - sem numpy a leitura segue pelo caminho antigo
        return []

    pequena = cinza
    if pequena.width > largura_analise:
        pequena = pequena.resize((largura_analise, max(1, int(pequena.height * largura_analise / pequena.width))))
    matriz = np.asarray(pequena, dtype=np.int16)
    if matriz.ndim != 2 or matriz.shape[0] < 10 or matriz.shape[1] < 40:
        return []

    altura, largura = matriz.shape
    escuro = matriz < max(60, int(np.median(matriz) * 0.72))

    # Maior trecho preto contínuo de cada coluna, e em que altura ele termina.
    corrida = np.zeros(largura, dtype=np.int32)
    maior = np.zeros(largura, dtype=np.int32)
    fim = np.zeros(largura, dtype=np.int32)
    for y in range(altura):
        corrida = (corrida + 1) * escuro[y]
        troca = corrida > maior
        maior = np.where(troca, corrida, maior)
        fim = np.where(troca, y, fim)

    minima = max(8, int(altura * 0.010))
    colunas = np.nonzero(maior >= minima)[0]
    if colunas.size < 30:
        return []

    # Agrupa as colunas pela altura em que a barra termina: as do mesmo código de barras terminam juntas.
    ordem = np.argsort(fim[colunas], kind="stable")
    colunas = colunas[ordem]
    fins = fim[colunas]
    tolerancia = max(3, minima // 2)
    resultado = []
    inicio_grupo = 0
    for i in range(1, colunas.size + 1):
        if i < colunas.size and int(fins[i]) - int(fins[i - 1]) <= tolerancia:
            continue
        grupo = np.sort(colunas[inicio_grupo:i])
        inicio_grupo = i
        if grupo.size < 30:
            continue
        # Dentro da mesma altura ainda pode haver coisas separadas (a logo preta da nota termina junto com as
        # barras): cada bloco de colunas vizinhas é um candidato à parte, senão a tira sairia do tamanho da
        # página inteira e o Tesseract leria o endereço do emitente em vez da chave.
        vao = max(6, int(largura * 0.02))
        cortes = np.nonzero(np.diff(grupo) > vao)[0]
        for bloco in np.split(grupo, cortes + 1):
            if bloco.size < 30:
                continue
            x0, x1 = int(bloco.min()), int(bloco.max() + 1)
            if x1 - x0 < largura * 0.15 or bloco.size < (x1 - x0) * 0.25:
                continue
            y1 = int(np.median(fim[bloco]))
            y0 = max(0, y1 - int(np.median(maior[bloco])))
            resultado.append((y0 / altura, y1 / altura, x0 / largura, x1 / largura))
    return sorted(resultado, key=lambda banda: banda[0])


def _limiar_otsu(imagem) -> int:
    """Limiar que melhor separa tinta de papel (Otsu). Sem numpy, devolve o meio da escala."""
    try:
        import numpy as np
    except Exception:  # pragma: no cover
        return 128
    matriz = np.asarray(imagem.convert("L"), dtype=np.uint8)
    hist = np.bincount(matriz.ravel(), minlength=256).astype(float)
    acumulado = np.cumsum(hist)[:-1]
    soma = np.cumsum(hist * np.arange(256))
    atras = acumulado
    frente = matriz.size - acumulado
    with np.errstate(invalid="ignore", divide="ignore"):
        media_atras = np.where(atras > 0, soma[:-1] / np.maximum(atras, 1), 0.0)
        media_frente = np.where(frente > 0, (soma[-1] - soma[:-1]) / np.maximum(frente, 1), 0.0)
    entre = atras * frente * (media_atras - media_frente) ** 2
    entre = np.where((atras > 0) & (frente > 0), entre, -1.0)
    return int(np.argmax(entre))


def _versoes_para_ler(tira):
    """A mesma tira em algumas versões, da que mais acerta para a que menos acerta.

    Na tira da chave, o Tesseract lido "como está" trocava um 0 por 9 e o dígito verificador — com razão —
    recusava a chave inteira. Tirar o ruído do papel (mediana) e deixar só preto e branco (Otsu) resolveu:
    nesta ordem, a primeira versão já costuma sair com os 44 dígitos certos.
    """
    from PIL import ImageFilter, ImageOps

    limiar = _limiar_otsu(tira)
    binaria = lambda img: img.point(lambda v: 0 if v < limiar else 255)  # noqa: E731
    versoes = []
    try:
        versoes.append(binaria(tira.filter(ImageFilter.MedianFilter(3))))
        versoes.append(binaria(tira))
        # Papel ruim engorda a tinta e o 5 vira 8. Afinar (MaxFilter) e realçar a borda (UnsharpMask) erram em
        # posições diferentes, e é dessa diferença que _chave_por_consenso tira a leitura certa.
        versoes.append(binaria(tira.filter(ImageFilter.UnsharpMask(radius=4, percent=200))))
        menor = tira.resize((max(1, tira.width // 2), max(1, tira.height // 2)))
        versoes.append(binaria(menor.filter(ImageFilter.MaxFilter(3))))
        versoes.append(binaria(tira.filter(ImageFilter.MaxFilter(5))))
    except Exception:  # pragma: no cover - filtro exige tamanho mínimo
        pass
    versoes.append(ImageOps.autocontrast(tira, cutoff=3))
    versoes.append(tira)
    return versoes


def _chave_por_consenso(leituras: list[str]) -> str | None:
    """Última tentativa: juntar leituras de 44 dígitos que não passaram no dígito verificador.

    Numa fonte pesada o Tesseract troca um dígito só — e cada versão da imagem troca um dígito DIFERENTE (uma
    lê 3873 onde era 3573, outra lê 1769 onde era 1269). Onde as leituras divergem, monta-se a combinação das
    possibilidades e só se aceita quando UMA delas passa no dígito verificador: duas candidatas válidas
    significam dúvida, e aí nada é entregue — chave errada seria pior do que não ler.
    """
    from itertools import product

    candidatas = []
    for leitura in leituras:
        if len(leitura) == 44 and leitura not in candidatas:
            candidatas.append(leitura)
    if len(candidatas) < 2:
        return None

    opcoes = []
    for posicao in range(44):
        valores = sorted({candidata[posicao] for candidata in candidatas})
        if len(valores) > 2:  # três leituras diferentes no mesmo dígito: leitura ruim demais
            return None
        opcoes.append(valores)
    divergentes = sum(1 for valores in opcoes if len(valores) > 1)
    if not 1 <= divergentes <= 3:
        return None

    validas = [
        "".join(combinacao)
        for combinacao in product(*opcoes)
        if nf_ocr.is_valid_access_key("".join(combinacao))
    ]
    return validas[0] if len(validas) == 1 else None


def _tiras_da_chave(imagem):
    """As tiras logo abaixo e logo acima de cada código de barras, ampliadas para o Tesseract.

    Pedido do usuário em 17/12/2026, com o print da Conferência e um retângulo vermelho em volta da linha da
    chave: "tem que ler exatamente a sequência de números que está dentro do retângulo vermelho... deve estar
    lendo todos os números ao redor". A foto do celular pega a nota inteira, e lendo tudo a leitura passava de
    100 s e às vezes nem saía. A chave fica colada no código de barras, então é só ali que se procura.
    """
    tiras = []
    for y0r, y1r, x0r, x1r in _bandas_de_barras(imagem)[:3]:
        altura_banda = (y1r - y0r) * imagem.height
        y0 = int(y0r * imagem.height)
        y1 = int(y1r * imagem.height)
        # A chave impressa costuma ser MAIS LARGA que as barras: com folga curta o último grupo ficava de fora
        # e a leitura vinha com 33 dígitos — chave nenhuma. Os números das colunas vizinhas que entram junto
        # são descartados depois, pela soma exata de 44 dígitos.
        folga_x = max(10.0, (x1r - x0r) * imagem.width * 0.15)
        x0 = max(0, int(x0r * imagem.width - folga_x))
        x1 = min(imagem.width, int(x1r * imagem.width + folga_x))
        # Abaixo das barras ainda vem o rótulo "CHAVE DE ACESSO" e só depois os 44 dígitos: a tira precisa de
        # folga para os dois. Acima fica o caso das notas que imprimem a chave em cima do código.
        alcance = max(30.0, altura_banda * 2.2)
        for topo, base in (
            (y1 + 1, y1 + alcance),              # o comum: chave impressa embaixo das barras
            (y0 - alcance, max(0, y0 - 1)),      # algumas notas trazem a chave em cima
        ):
            tira = imagem.crop((x0, max(0, int(topo)), x1, min(imagem.height, int(base))))
            if tira.width < 60 or tira.height < 10:
                continue
            escala = min(4.0, 4200 / float(tira.width))
            if escala > 1.05:
                tira = tira.resize((int(tira.width * escala), int(tira.height * escala)))
            tiras.append(tira)
    return tiras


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
    melhor: dict[str, Any] = {"chave": None, "codigos": [], "texto": ""}

    # Primeiro a tira colada no código de barras: é onde a chave está impressa. Resolve em poucos segundos e
    # não vê o resto da nota — foi o que o usuário pediu ao marcar a linha da chave de vermelho no print.
    if alvo in ("chave", "tudo"):
        reta = _endireitar(preparada)
        for tira in _tiras_da_chave(reta):
            leituras = []
            for versao in _versoes_para_ler(tira):
                linhas = _passada(versao, 6)
                perto = _do_que_foi_lido(linhas)
                if perto["chave"]:
                    return perto
                leituras.extend(
                    "".join(grupos) for grupos in _digitos_por_linha(linhas) if len("".join(grupos)) == 44
                )
                if not melhor["texto"] and perto["texto"]:
                    melhor = perto
            consenso = _chave_por_consenso(leituras)
            if consenso:
                return {"chave": consenso, "codigos": [], "texto": " ".join(leituras)}

    # As barras do próprio código de barras são traços escuros e viram lixo no OCR (e estragam a conta do
    # ângulo). remove_table_lines, que no Ler NF apaga as bordas da tabela do DANFE, apaga as barras também.
    sem_barras = _endireitar(nf_ocr.remove_table_lines(preparada))
    variantes = [sem_barras, _endireitar(preparada)]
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
