"""Busca de itens para os autocompletes do sistema.

As telas de saída, saída fracionada e retirada de ferramenta tinham cada uma o
seu endpoint de busca, e cada endpoint repetia o mesmo trecho: chamar o
inventário, recarregar os modelos um a um para descobrir o valor de referência
e devolver o mesmo par de chaves ("items" e "itens"). Aqui existe uma rotina só,
com o carregamento dos modelos em lote — antes cada endpoint fazia uma consulta
por item, o que crescia junto com o número de resultados.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from ..models import Item
from .inventory import inventory_service
from .operation_visual_payload import operation_visual_payload_service

# Assinatura do enriquecedor opcional: recebe o payload do inventário e o modelo
# correspondente (quando existir) e devolve os campos extras daquela tela.
Enriquecedor = Callable[[dict[str, Any], Item | None], dict[str, Any]]


def _codigos(resultados: Iterable[dict[str, Any]]) -> list[str]:
    codigos = []
    for item in resultados:
        codigo = str(item.get("codigo") or "").strip()
        if codigo:
            codigos.append(codigo)
    return codigos


def packaging_proof_fields(modelo: Item | None) -> dict[str, Any]:
    """Unidade em que a quantidade da NF é lida e quanto vale 1 dela na unidade do item (24/11/2026).

    Para a "prova real" das telas de NF (pedido do usuário depois da NF 617377, em que 2.000 parafusos
    entraram como 2.000 caixas de 1.000): para item com embalagem, o servidor sempre lê a quantidade da
    NF em embalagens (infer_document_quantity_unit_for_item), com o fator de resolve_packaging_factor.
    As telas mostram a mesma conta que o servidor fará, em vez de recalcular por conta própria.
    """
    if modelo is None:
        return {}
    from .legacy_stock_normalizer import resolve_packaging_factor
    from .price_normalization import _infer_packaging_document_unit, infer_document_quantity_unit_for_item

    try:
        fator = float(resolve_packaging_factor(modelo) or 0.0)
        unidade_documental = infer_document_quantity_unit_for_item(modelo)
        converte = bool(_infer_packaging_document_unit(modelo))
    except Exception:
        return {}
    return {
        "fator_embalagem": fator if fator > 0 else None,
        "unidade_documental": unidade_documental or None,
        # True quando o servidor lê a quantidade da NF em embalagens e multiplica pelo fator.
        "converte_embalagem": converte,
    }


def carregar_modelos(codigos: list[str]) -> dict[str, Item]:
    """Carrega os itens em uma consulta só, evitando uma ida ao banco por linha."""
    if not codigos:
        return {}
    return {item.codigo_item: item for item in Item.query.filter(Item.codigo_item.in_(codigos)).all()}


def find_item_by_code_or_ean(value: str | None) -> Item | None:
    """Resolve o código interno do item ou um EAN cadastrado nele."""
    identifier = str(value or "").strip()
    if not identifier:
        return None

    item = Item.query.filter_by(codigo_item=identifier).first()
    if item is not None:
        return item

    if any(not (character.isdigit() or character in " -.") for character in identifier):
        return None
    digits = "".join(character for character in identifier if character.isdigit())
    if len(digits) not in {8, 12, 13, 14}:
        return None

    candidates = {digits}
    if len(digits) == 12:
        candidates.add(f"0{digits}")
    elif len(digits) in {13, 14} and digits.startswith("0"):
        candidates.add(digits[1:])

    matches = Item.query.filter(Item.ean.in_(candidates)).limit(2).all()
    return matches[0] if len(matches) == 1 else None


def juntar_grupos(resultados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Itens do mesmo grupo viram UMA linha, com o saldo das NFs somado (14/12/2026).

    Pedido do usuário: "o item está em grupo, o saldo dos 2 itens das NFs distintas tem que ser somado e
    mostrado como se fosse uma NF" — para não precisar dar saída duas vezes no mesmo material. A linha fica
    com o nome padrão do grupo, o saldo somado de todos os membros e `grupo_id`/`grupo_ordem`, que a saída
    usa para baixar do lote mais antigo primeiro.
    """
    if not resultados:
        return resultados
    try:
        from . import item_grupo_service
    except Exception:  # noqa: BLE001 - a busca não pode cair por causa do grupo
        return resultados
    try:
        info = item_grupo_service.groups_for_codes(_codigos(resultados))
    except Exception:  # noqa: BLE001
        from flask import current_app

        current_app.logger.exception("Busca da saída: falha ao juntar os grupos")
        return resultados
    grupos = info.get("grupos") or {}
    por_codigo = info.get("por_codigo") or {}
    if not grupos:
        return resultados

    juntados: list[dict[str, Any]] = []
    vistos: set[int] = set()
    for payload in resultados:
        grupo_id = por_codigo.get(str(payload.get("codigo") or "").strip())
        if grupo_id is None:
            juntados.append(payload)
            continue
        if grupo_id in vistos:
            continue  # outro membro do mesmo grupo: já está representado na linha somada
        vistos.add(grupo_id)
        grupo = grupos[grupo_id]
        total = float(grupo.get("saldo_total") or 0.0)
        linha = dict(payload)
        linha["descricao"] = grupo.get("nome") or linha.get("descricao")
        linha["saldo"] = total
        linha["saldo_unidades_total"] = total
        linha["grupo_id"] = grupo_id
        linha["grupo_nome"] = grupo.get("nome")
        linha["grupo_ordem"] = list(grupo.get("ordem") or [])
        linha["grupo_itens"] = len(grupo.get("membros") or [])
        # O saldo_display do item sozinho não vale mais para a linha somada: deixa a tela refazer pelo saldo.
        linha.pop("saldo_display", None)
        juntados.append(linha)
    return juntados


def search_items(
    query: str,
    *,
    limit: int = 20,
    only_available: bool = False,
    enrich: Enriquecedor | None = None,
) -> list[dict[str, Any]]:
    """Resultado de autocomplete já com valor de referência resolvido.

    `only_available=True` remove o que não pode sair agora (estoque zerado,
    ferramenta em uso ou em reparo). A tela de saída prefere trazer tudo e
    mostrar o indisponível em vermelho, então passa False.
    """
    texto = (query or "").strip()
    if not texto:
        return []

    resultados = inventory_service.search_items_for_autocomplete(texto, limit=limit)
    if only_available:
        resultados = [item for item in resultados if item.get("is_available") is not False]
    resultados = juntar_grupos(resultados)

    modelos = carregar_modelos(_codigos(resultados))

    enriquecidos: list[dict[str, Any]] = []
    for payload in resultados:
        codigo = str(payload.get("codigo") or "").strip()
        modelo = modelos.get(codigo)
        item = {
            **payload,
            "valor_referencia": operation_visual_payload_service.resolve_item_financial_reference(modelo),
            **packaging_proof_fields(modelo),
        }
        if enrich is not None:
            item.update(enrich(payload, modelo))
        enriquecidos.append(item)
    return enriquecidos


def autocomplete_response_payload(itens: list[dict[str, Any]]) -> dict[str, Any]:
    """Formato aceito pelos autocompletes: "items" para as telas novas e "itens" para as antigas."""
    return {"items": itens, "itens": itens}
