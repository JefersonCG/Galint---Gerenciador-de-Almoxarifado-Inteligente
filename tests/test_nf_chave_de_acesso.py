"""Chave de acesso de NF escaneada (23/12/2026).

Pedido do usuário (print da NF 128.056 da HIMATER, "Sem chave de acesso" com a chave nítida no scan): "o ocr e o
tesseract tem que ser melhorado! a chave de acesso está visivel e não foi lida?". De 14 a 23/12/2026, 10 envios de
"NF digitalizada.pdf" foram recusados assim. Aqui: a chave com a máscara do CNPJ, o código de barras da DANFE, a ordem
entre as origens da chave e a votação das releituras da linha da chave.
"""
import io

import pytest

from galint_flask.services import nf_ocr
from tests.danfe_sample import ACCESS_KEY


def _linhas(*textos):
    linhas = []
    for texto in textos:
        palavras, x = [], 0.0
        for token in texto.split(" "):
            palavras.append(nf_ocr.Word(text=token, x0=x, y0=0, x1=x + len(token), y1=1))
            x += len(token) + 1
        linhas.append(nf_ocr.Line(words=palavras, page=0, page_width=100.0))
    return linhas


def _com_mascara(chave: str) -> str:
    """A chave como a HIMATER imprime: 33-2612-30.250.781/0001-33-55-001-000.128.056-131.127.099-3."""
    c = chave
    return (
        f"{c[0:2]}-{c[2:6]}-{c[6:8]}.{c[8:11]}.{c[11:14]}/{c[14:18]}-{c[18:20]}-{c[20:22]}-{c[22:25]}-"
        f"{c[25:28]}.{c[28:31]}.{c[31:34]}-{c[34:37]}.{c[37:40]}.{c[40:43]}-{c[43]}"
    )


def test_chave_com_a_mascara_do_cnpj_e_lida():
    """Linhas reais do OCR das NFs 128.056 e 127.793 da HIMATER, que ficaram "Sem chave de acesso"."""
    himater_128056 = "| : : ' | 33-2612-30.250.781/000 1-33-55-001-000.128.056-131.127.099-3 !"
    assert nf_ocr.find_access_key(_linhas(himater_128056)) == "33261230250781000133550010001280561311270993"
    himater_127793 = "JACAREPAGUÁ, RIO DE JANEIRO, 33-2612-30.250.781/0001-33-55-001-000.127.793-173336.246-1"
    assert nf_ocr.find_access_key(_linhas(himater_127793)) == "33261230250781000133550010001277931733362461"
    assert nf_ocr.find_access_key(_linhas("CHAVE DE ACESSO DA NF-e", _com_mascara(ACCESS_KEY))) == ACCESS_KEY


def test_mascara_nao_monta_chave_com_datas_e_valores():
    """Os mesmos 44 dígitos em datas ou valores (com vírgula) não viram chave, como no "RELATÓRIO DOUGLAS" (09/12)."""
    k = ACCESS_KEY
    datas = " ".join(f"{k[i:i + 2]}/{k[i + 2:i + 4]}/{k[i + 4:i + 8]}" for i in range(0, 40, 8)) + f" {k[40:]}"
    assert nf_ocr.find_access_key(_linhas(datas)) is None
    valores = " ".join(f"{k[i:i + 3]}.{k[i + 3:i + 6]},{k[i + 6:i + 8]}" for i in range(0, 40, 8)) + f" {k[40:]}"
    assert nf_ocr.find_access_key(_linhas(valores)) is None


def _pagina_com_codigo_de_barras(chave: str, *, largura_px: int = 2480):
    """Página branca (A4 a 300 dpi) só com o Code 128 da chave, sem a chave escrita."""
    import barcode
    from barcode.writer import ImageWriter
    from PIL import Image

    imagem_barras = io.BytesIO()
    barcode.get_barcode_class("code128")(chave, writer=ImageWriter()).write(
        imagem_barras, options={"write_text": False, "module_width": 0.25, "module_height": 12, "quiet_zone": 4, "dpi": 300}
    )
    barras = Image.open(io.BytesIO(imagem_barras.getvalue())).convert("L")
    pagina = Image.new("L", (largura_px, int(largura_px * 1.414)), 255)
    pagina.paste(barras, (largura_px - barras.width - 120, 160))
    return pagina


def _tem_leitor_de_codigo_de_barras():
    import importlib.util

    return any(importlib.util.find_spec(nome) for nome in ("pyzbar", "zxingcpp"))


@pytest.mark.skipif(not _tem_leitor_de_codigo_de_barras(), reason="sem pyzbar nem zxing-cpp nesta máquina")
def test_chave_vem_do_codigo_de_barras_da_danfe():
    chave, _ = nf_ocr.chave_pelo_codigo_de_barras(_pagina_com_codigo_de_barras(ACCESS_KEY))
    assert chave == ACCESS_KEY


def test_pagina_sem_codigo_de_barras_nao_inventa_chave():
    from PIL import Image

    chave, _ = nf_ocr.chave_pelo_codigo_de_barras(Image.new("L", (1240, 1754), 255))
    assert chave is None


def _pagina(lines, *, chave=None, origem=None):
    return nf_ocr.PageText(lines=lines, source="ocr", width=100.0, height=100.0, chave=chave, chave_origem=origem)


def test_ordem_das_origens_da_chave():
    """O código de barras vale mais que o texto lido; a 2ª leitura da linha só entra quando o texto não tem chave."""
    outra = ACCESS_KEY[:25] + "000099999" + ACCESS_KEY[34:43]
    outra += str(nf_ocr.access_key_check_digit(outra))
    assert nf_ocr.is_valid_access_key(outra)
    grupos = " ".join(outra[i:i + 4] for i in range(0, 44, 4))

    pelo_codigo = nf_ocr.parse_danfe([_pagina(_linhas(grupos), chave=ACCESS_KEY, origem="codigo_de_barras")])
    assert (pelo_codigo["cabecalho"]["chave"], pelo_codigo["cabecalho"]["chave_origem"]) == (ACCESS_KEY, "codigo_de_barras")
    assert pelo_codigo["cabecalho"]["numero"] == "12345"

    pelo_texto = nf_ocr.parse_danfe([_pagina(_linhas(grupos), chave=ACCESS_KEY, origem="linha_da_chave")])
    assert (pelo_texto["cabecalho"]["chave"], pelo_texto["cabecalho"]["chave_origem"]) == (outra, "texto")

    pela_linha = nf_ocr.parse_danfe([_pagina(_linhas("DANFE"), chave=ACCESS_KEY, origem="linha_da_chave")])
    assert (pela_linha["cabecalho"]["chave"], pela_linha["cabecalho"]["chave_origem"]) == (ACCESS_KEY, "linha_da_chave")
    assert not any("Chave de acesso não lida" in aviso for aviso in pela_linha["avisos"])


def test_paginas_de_varias_nfs_se_separam_pela_chave_do_codigo_de_barras():
    from tests.danfe_sample import chave_da_nf

    segunda = chave_da_nf(12346)
    paginas = [
        _pagina(_linhas("DANFE"), chave=ACCESS_KEY, origem="codigo_de_barras"),
        _pagina(_linhas("CONTINUAÇÃO")),
        _pagina(_linhas("DANFE"), chave=segunda, origem="codigo_de_barras"),
    ]
    assert nf_ocr.page_groups_by_access_key(paginas) == [[0, 1], [2]]


def test_votacao_das_releituras_da_linha_da_chave():
    """Cada tamanho de recorte erra um dígito diferente ("1746" no lugar de "1748" na L.L.E.): o dígito mais lido em cada
    posição dá a chave, que ainda passa pelo dígito verificador."""
    def troca(chave, posicao):
        return chave[:posicao] + str((int(chave[posicao]) + 3) % 10) + chave[posicao + 1:]

    lidas = [troca(ACCESS_KEY, 5), troca(ACCESS_KEY, 30), troca(ACCESS_KEY, 41)]
    assert not any(nf_ocr.is_valid_access_key(lida) for lida in lidas)
    assert nf_ocr._chave_por_votacao(lidas) == ACCESS_KEY
    assert nf_ocr._chave_por_votacao(lidas[:2]) is None  # com menos de 3 leituras não vota
