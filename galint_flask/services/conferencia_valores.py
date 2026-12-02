"""Conferência de valores do Financeiro (02/12/2026): itens com preço ou quantidade que não batem.

Pedido do usuário: "quero que aponte todos os itens que estão com discrepância nos valores... tipo as abraçadeiras
de nylon 1 pacote é 30,98 e o sistema está multiplicando 30,98 por 100 unidades por pacote. está errado."

Erro que originou: o Consumido de 2026 era R$ 1.760.143. A MANGUEIRA LED "ROLO C/100M" tinha a NF lançada por rolo
(R$ 929,90) e as saídas em metros; o sistema fazia 700 m × R$ 929,90 = R$ 650.930 (o certo é ~R$ 6.509). A pilha AA
(cartela a R$ 49,50 contra R$ 0,82 a unidade) e abraçadeiras (pacote como unidade) tinham o mesmo defeito.

Gravidades (1 = mais grave):
1. Preço da embalagem usado por unidade: o preço médio das NFs é 5× (ou mais) o preço de compra por unidade do
   cadastro, ou saiu 10× mais do que entrou. O "corrigido" usa o preço por unidade do cadastro.
2. Provável preço de pacote: item contado por unidade ou peça, preço ≥ R$ 20 e retirada típica ≥ 20, ou descrição
   de pacote/caixa com preço sem NF.
3. Verificar: compra × reposição muito diferentes, cadastro muito acima da NF, consumo acima de 3× o comprado, ou
   retirada típica ≥ 20 com preço ≥ R$ 5 por unidade.
Kg, litro e metro ficam fora da gravidade 2 (cloro 10 kg e textura 23 kg têm preço por kg e saíam como falso alarme).
"""
from __future__ import annotations

import re
from typing import Any

PACOTE = re.compile(r"\b(PCT|PACOTE|PCTE|CX|CAIXA C/|C/\s*\d+|COM\s+\d+\s*(UN|UND|UNID|UNIDADES|PCS)|CARTELA|CENTO|D[UÚ]ZIA)\b", re.I)
UNIDADES_CONTADAS = {"un", "und", "unid", "unidade", "unidades", "peca", "peça", "pc", "pç", "pcs", "par"}
GRAVIDADES = {
    1: "Preço da embalagem por unidade",
    2: "Provável preço de pacote",
    3: "Verificar",
}


def _f(valor: Any) -> float | None:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def _por_pacote(descricao: str) -> int | None:
    achado = re.search(r"C/\s*(\d+)|(\d+)\s*(?:UN|UND|UNID|PCS)\b", descricao or "", re.I)
    if not achado:
        return None
    numero = int(next(g for g in achado.groups() if g))
    return numero if numero > 1 else None


def avaliar(item: dict[str, Any]) -> dict[str, Any] | None:
    descricao = str(item.get("descricao") or "")
    unidade = str(item.get("unidade") or "").strip().lower()
    preco_nf = _f(item.get("preco_nf_medio"))
    compra = _f(item.get("preco_compra_unitario_base"))
    reposicao = _f(item.get("preco_reposicao_unitario_base"))
    usado = _f(item.get("preco_consumo_unitario"))
    saiu = float(item.get("consumo_quantidade_exercicio") or 0.0)
    entrou = float(item.get("compra_quantidade_exercicio") or 0.0)
    valor = float(item.get("consumo_valor_exercicio") or 0.0)
    investido = float(item.get("investido_exercicio") or 0.0)
    tipica = float(item.get("retirada_tipica") or 0.0)
    contado = unidade in UNIDADES_CONTADAS

    gravidade = 0
    motivos: list[str] = []
    corrigido: float | None = None

    if preco_nf and compra and preco_nf / compra >= 5:
        gravidade = 1
        motivos.append(f"NF R$ {preco_nf:.2f} × cadastro R$ {compra:.2f} por {unidade or 'unidade'}")
        corrigido = round(saiu * compra, 2)
    if preco_nf and preco_nf >= 5 and entrou > 0 and saiu >= 10 * entrou:
        gravidade = 1
        motivos.append(f"saiu {saiu:g} e entrou {entrou:g} (NF em embalagem, saída em {unidade or 'unidade'})")
    if not gravidade and usado and contado and ((usado >= 20 and tipica >= 20) or (PACOTE.search(descricao) and not preco_nf and tipica >= 2)):
        gravidade = 2
        motivos.append(f"retira {tipica:g} por vez a R$ {usado:.2f} cada")
        pacote = _por_pacote(descricao)
        if pacote:
            corrigido = round(saiu * usado / pacote, 2)
    if not gravidade:
        if compra and reposicao and (compra / reposicao >= 8 or reposicao / compra >= 8):
            motivos.append(f"compra R$ {compra:.2f} × reposição R$ {reposicao:.2f}")
        if preco_nf and compra and compra / preco_nf >= 5:
            motivos.append(f"cadastro R$ {compra:.2f} × NF R$ {preco_nf:.2f}")
        if investido > 0 and valor > 3 * investido and valor - investido > 500:
            motivos.append(f"consumo R$ {valor:.0f} > 3× o comprado R$ {investido:.0f}")
        if usado and contado and usado >= 5 and tipica >= 20:
            motivos.append(f"retira {tipica:g} por vez a R$ {usado:.2f} cada")
        if motivos:
            gravidade = 3
    if not gravidade:
        return None
    return {
        "gravidade": gravidade,
        "gravidade_label": GRAVIDADES[gravidade],
        "codigo": item.get("codigo"),
        "descricao": descricao,
        "categoria": item.get("categoria") or "",
        "unidade": item.get("unidade") or "",
        "preco_usado": usado,
        "preco_nf": preco_nf,
        "preco_compra": compra,
        "preco_reposicao": reposicao,
        "retirada_tipica": tipica,
        "saiu": saiu,
        "entrou": entrou,
        "valor_sistema": round(valor, 2),
        "valor_corrigido": corrigido,
        "motivos": "; ".join(motivos),
    }


def itens_com_discrepancia(items: list[dict[str, Any]]) -> dict[str, Any]:
    linhas = [linha for linha in (avaliar(item) for item in items) if linha]
    linhas.sort(key=lambda l: (l["gravidade"], -l["valor_sistema"]))
    resumo = []
    for gravidade, rotulo in GRAVIDADES.items():
        grupo = [l for l in linhas if l["gravidade"] == gravidade]
        a_mais = sum(l["valor_sistema"] - l["valor_corrigido"] for l in grupo if l["valor_corrigido"] is not None)
        resumo.append({"gravidade": gravidade, "label": rotulo, "itens": len(grupo),
                       "valor": round(sum(l["valor_sistema"] for l in grupo), 2), "a_mais": round(a_mais, 2)})
    return {"linhas": linhas, "resumo": resumo, "total": len(linhas)}
