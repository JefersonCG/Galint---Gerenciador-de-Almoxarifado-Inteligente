"""Em que a retirada de um item sai: só na embalagem, só na unidade base ou nos dois (24/12/2026).

Pedido do usuário, com três prints da Retirada do app e os botões riscados de vermelho: "quero que remova os
botões marcados com X vermelho. estão retirando errado". O SACO LIXO 100 LITROS e o PAPEL TOALHA INTERFOLHAS
só saem em pacote; o PAPEL HIGIÊNICO XANDY só sai em unidade (rolo), nunca na caixa. Erro que originou: o saldo
deles já mostrava "34 pacotes + 60 unidades" e "240 pacotes + 738 unidades", porque o app oferecia "Pacote" e
"Unidade" em todo item com embalagem e saíram folhas e sacos soltos.

Nada se deduz do nome nem da conta: a escolha é do usuário, no Editar item (campo `itens.sai_em`).
"""
from __future__ import annotations

from typing import Any

SAI_EM_EMBALAGEM = "embalagem"
SAI_EM_UNIDADE = "unidade"
SAI_EM_OPCOES = (SAI_EM_EMBALAGEM, SAI_EM_UNIDADE)


def normalizar_sai_em(valor: Any) -> str | None:
    """'embalagem' | 'unidade' | None (os dois). Qualquer outra coisa vale como os dois."""
    texto = str(valor or "").strip().lower()
    return texto if texto in SAI_EM_OPCOES else None


def _numero(valor: float) -> str:
    texto = f"{valor:,.3f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _plural(palavra: str, quantidade: float) -> str:
    palavra = palavra.strip().upper()
    if abs(quantidade - 1) < 1e-9 or not palavra or palavra[-1] not in "AEIOU":
        return palavra
    return palavra + "S"


def mensagem_sai_so_em_embalagem(item: Any, fator: float) -> str:
    """Aviso com o motivo: "SACO LIXO 100 LITROS SAI SÓ EM PACOTE: 1 PACOTE = 100 UNIDADES."."""
    embalagem = str(getattr(item, "tipo_embalagem_novo", "") or "embalagem").strip().upper()
    unidade = str(getattr(item, "unidade", "") or "unidade")
    descricao = str(getattr(item, "descricao", "") or "").strip().upper()
    return f"{descricao} SAI SÓ EM {embalagem}: 1 {embalagem} = {_numero(fator)} {_plural(unidade, fator)}."
