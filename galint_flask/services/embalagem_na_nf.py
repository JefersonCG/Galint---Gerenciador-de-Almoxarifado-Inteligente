"""Quantas unidades vêm em cada embalagem, lido na descrição da NF (23/12/2026).

Como apareceu: na busca do estoque, a BUCHA 10 da SFOR mostrava "Saldo 604 unidades · R$ 15.093,96 · R$ 24,99 /
unidade". A NF 115725 (OBRAMAX) trazia "BUCHA PLASTICA CABA 10MM 250PC GRANEL", 2 UN a R$ 24,99: dois pacotes de 250.
O item não tem embalagem cadastrada, então o Ler NF leu "2 UN" como 2 buchas a R$ 24,99 cada, e o preço do pacote
virou o preço de uma bucha. O mesmo com a BUCHA 8 ("500PC", R$ 31,90) e a BUCHA 6 ("1000PC", R$ 33,90). O valor do
estoque, das saídas, das devoluções e dos cartões saía multiplicado por 250, 500 e 1.000. Pedido do usuário: "o valor
está multiplicando o valor da caixa pelas unidades. Isso está errado!... é um pedido de urgência".

Aqui só a leitura do número; quem decide usar é o lançamento da NF (nf_leitura_service.lancar_leitura), e na tela de
conferência o número aparece na linha para o administrador confirmar, trocar ou apagar.

Só contagem: "500PC", "25 PCS", "1000UN", "24 UNIDADES", "C/100", "COM 50 UN", "CX 100", "PCT 50". Medida não conta
("ROLO 100M", "CAIXA 1000 L", "CX 4X2"), nem código de modelo ("HZ-A31PC", "CT300"). Jogo e kit ficam de fora: um
"JOGO CHAVE 6PCS" é vendido e contado como um jogo. Abaixo de 10 por embalagem também fica de fora: aí o mais comum é
peça de um conjunto, não pacote.
"""
from __future__ import annotations

import re

MINIMO = 10

_CONTAGEM = r"(?:PC|PCS|PÇ|PÇS|PCAS|PÇAS|PECAS|PEÇAS|UN|UND|UNDS|UNID|UNIDS|UNIDADES)"
_MEDIDA = r"(?:MM|CM|M|MT|MTS|METRO|METROS|KG|G|GR|L|LT|LTS|LITRO|LITROS|ML|W|V|A|POL)"
# "500PC", "25 PCS", "1000UN": o número não pode estar colado em letra, dígito ou separador ("A31PC", "4,2X13").
_SUFIXO = re.compile(rf"(?<![A-Z0-9,./\-])(\d{{1,5}})\s*{_CONTAGEM}\b")
# "C/100", "C/ 50", "COM 100": seguido de nada que seja medida ou dimensão.
_COM = re.compile(rf"(?:\bC\s*/|\bCOM\b)\s*(\d{{1,5}})\b(?!\s*[,.X]\s*\d)(?!\s*{_MEDIDA}\b)")
# "CX 100", "PCT 50", "PACOTE C/ 100": a palavra da embalagem e o número.
_EMBALAGEM = re.compile(rf"\b(?:CX|CAIXA|PCT|PCTE|PACOTE)\.?\s*(?:C\s*/|COM)?\s*(\d{{1,5}})\b(?!\s*[,.X]\s*\d)(?!\s*{_MEDIDA}\b)")
_CONJUNTO = re.compile(r"\b(?:JOGO|JG|KIT|CONJUNTO|CJ|ESTOJO)\b")


def por_embalagem_na_descricao(descricao: object) -> int | None:
    """Unidades por embalagem escritas na descrição da NF, ou None quando não há número confiável."""
    texto = str(descricao or "").upper()
    if not texto or _CONJUNTO.search(texto):
        return None
    for padrao in (_SUFIXO, _COM, _EMBALAGEM):
        achado = padrao.search(texto)
        if achado:
            numero = int(achado.group(1))
            return numero if numero >= MINIMO else None
    return None
