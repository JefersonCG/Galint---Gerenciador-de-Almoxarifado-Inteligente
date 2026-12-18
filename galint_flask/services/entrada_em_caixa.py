"""Entrada de NF lançada em caixa como se fosse unidade (achado de 18/12/2026).

Como apareceu: o BOCAL DE PORCELANA FOXLUX mostrava 2 em estoque e foram compradas mais 50 por causa disso,
mas na prateleira havia 32. A NF 2474603 (04/09/2026, FERRAGENS KING OURO) trazia 2 CAIXAS de 16 bocais a
R$ 93,40, e entrou no estoque como "2 unidades a R$ 46,70 cada". O item não tem embalagem cadastrada, então
na hora de lançar a nota só existia a opção "unidade". O saldo ficou 16 vezes menor que o real, e o preço de
compra do item — usado no valor do estoque e na projeção de compras — ficou 16 vezes maior.

Como se reconhece sem ter a nota na mão: o preço por unidade base daquela linha (valor total ÷ quantidade que
entrou) fica muito acima do que o mesmo item custa nas outras entradas, ou do preço pesquisado nas lojas. A
razão entre os dois é o tamanho provável da caixa (no bocal: R$ 46,70 ÷ R$ 2,92 = 16).

A correção não apaga nada: grava um ajuste com reference_type "correcao_entrada_em_caixa" e reference_id igual
à linha do documento, acerta a quantidade base e o preço por unidade daquela linha e, quando o preço de compra
do item veio dessa nota, acerta o preço do item também. A mesma linha nunca é corrigida duas vezes.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any, Iterable

from ..extensions import db
from ..models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem, Item, StockMovement

REFERENCIA = "correcao_entrada_em_caixa"  # stock_movements.reference_type (até 50)
FONTE = "entrada_em_caixa"  # operation_logs.source tem 20 caracteres
RAZAO_MINIMA = 2.5  # abaixo disso a diferença de preço é negociação, não embalagem
PRECO_MINIMO = 5.0  # linha barata não distingue caixa de unidade
# Tamanhos de caixa que o comércio usa. A razão entre os preços tem de cair perto de um deles.
CAIXAS = (2, 3, 4, 5, 6, 8, 10, 12, 15, 16, 20, 24, 25, 30, 40, 50, 100, 144, 200, 250, 500, 1000)
UNIDADES_SIMPLES = {"", "unidade", "unidades", "un", "peça", "peças", "peca", "pecas"}


def _numero(valor: object) -> float:
    try:
        return float(valor)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _preco_por_unidade(linha: DocumentoEntradaEstoqueItem) -> float | None:
    """Quanto custou cada unidade que o estoque recebeu nesta linha."""
    base = _numero(linha.quantidade_base) or _numero(linha.quantidade)
    if base <= 0:
        return None
    total = _numero(linha.valor_total) or (_numero(linha.valor_unitario) * _numero(linha.quantidade))
    return (total / base) if total > 0 else None


def _entrou_sem_converter(linha: DocumentoEntradaEstoqueItem) -> bool:
    """A linha entrou com o número da nota direto no saldo, sem multiplicar por embalagem nenhuma."""
    quantidade = _numero(linha.quantidade)
    base = _numero(linha.quantidade_base) if linha.quantidade_base is not None else quantidade
    unidade = str(linha.unidade_quantidade or "").strip().lower()
    return abs(base - quantidade) < 1e-9 and unidade in UNIDADES_SIMPLES


def caixa_provavel(razao: float) -> int | None:
    """O tamanho de caixa mais perto da razão entre os preços, se algum estiver perto o bastante."""
    if razao < RAZAO_MINIMA:
        return None
    melhor = min(CAIXAS, key=lambda n: abs(razao - n))
    return melhor if abs(razao - melhor) <= max(0.4, melhor * 0.2) else None


def _correcoes_feitas() -> dict[str, int]:
    """{linha da nota: quantas unidades por caixa a última correção usou}."""
    movimentos = (
        StockMovement.query
        .filter(StockMovement.reference_type == REFERENCIA)
        .order_by(StockMovement.id)
        .all()
    )
    feitas: dict[str, int] = {}
    for movimento in movimentos:
        if movimento.reference_id is None:
            continue
        dados = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
        try:
            feitas[str(movimento.reference_id)] = int(dados.get("por_caixa") or 0)
        except (TypeError, ValueError):
            feitas[str(movimento.reference_id)] = 0
    return feitas


def _ja_corrigidas() -> set[str]:
    return set(_correcoes_feitas())


def analisar(
    codigos: Iterable[str] | None = None,
    *,
    precos_de_referencia: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Linhas de entrada que parecem ter vindo em caixa e entrado como unidade.

    `precos_de_referencia` é o preço por unidade vindo de fora (a busca nas lojas), para os itens que não têm
    outra entrada com que se comparar. Sem referência nenhuma, a linha não entra na lista: preço alto sozinho
    não prova nada (uma bomba custa mil reais a unidade).
    """
    filtro = None if codigos is None else sorted({str(c) for c in codigos if c})
    if filtro is not None and not filtro:
        return []

    consulta = (
        db.session.query(DocumentoEntradaEstoqueItem, DocumentoEntradaEstoque, Item)
        .join(DocumentoEntradaEstoque, DocumentoEntradaEstoque.id_documento == DocumentoEntradaEstoqueItem.documento_id)
        .outerjoin(Item, Item.codigo_item == DocumentoEntradaEstoqueItem.codigo_item)
    )
    if filtro is not None:
        consulta = consulta.filter(DocumentoEntradaEstoqueItem.codigo_item.in_(filtro))
    registros = consulta.all()

    precos_do_item: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for linha, _documento, _item in registros:
        preco = _preco_por_unidade(linha)
        if preco:
            precos_do_item[linha.codigo_item].append((linha.id_documento_item, preco))

    extras = {str(k): float(v) for k, v in (precos_de_referencia or {}).items() if v}
    corrigidas = _ja_corrigidas()
    achados: list[dict[str, Any]] = []

    for linha, documento, item in registros:
        preco = _preco_por_unidade(linha)
        if preco is None or preco < PRECO_MINIMO or not _entrou_sem_converter(linha):
            continue

        outras = [p for (ident, p) in precos_do_item[linha.codigo_item] if ident != linha.id_documento_item]
        if outras:
            referencia, origem = statistics.median(outras), "outras notas deste item"
        elif extras.get(linha.codigo_item):
            referencia, origem = extras[linha.codigo_item], "preço pesquisado nas lojas"
        elif item is not None and item.preco_reposicao_unitario_base:
            referencia, origem = float(item.preco_reposicao_unitario_base), "preço pesquisado nas lojas"
        else:
            continue

        if referencia <= 0:
            continue
        razao = preco / referencia
        por_caixa = caixa_provavel(razao)
        if por_caixa is None:
            continue

        quantidade = _numero(linha.quantidade)
        achados.append({
            "linha_id": linha.id_documento_item,
            "codigo": linha.codigo_item,
            "descricao": getattr(item, "descricao", None),
            "marca": getattr(item, "marca", None),
            "categoria": getattr(item, "categoria", None),
            "foto_path": getattr(item, "foto_path", None),
            "ultima_edicao_em": (
                item.ultima_edicao_em.isoformat() if getattr(item, "ultima_edicao_em", None) else None
            ),
            "documento": documento.numero_documento,
            "tipo_documento": documento.tipo_documento,
            "fornecedor": documento.fornecedor_nome,
            "data": documento.data_emissao.isoformat() if documento.data_emissao else None,
            "quantidade_lancada": quantidade,
            "unidade_lancada": linha.unidade_quantidade,
            "preco_por_unidade": round(preco, 2),
            "preco_de_referencia": round(referencia, 2),
            "referencia_veio_de": origem,
            "razao": round(razao, 2),
            "por_caixa": por_caixa,
            "quantidade_corrigida": round(quantidade * por_caixa, 6),
            "faltando": round(quantidade * (por_caixa - 1), 6),
            "preco_corrigido": round(preco / por_caixa, 2),
            "corrigida": str(linha.id_documento_item) in corrigidas,
        })

    achados.sort(key=lambda a: (a["corrigida"], -a["razao"]))
    return achados


def aviso_da_linha(linha_id: int) -> str | None:
    """Aviso para quem acabou de lançar a nota, quando aquela linha entrou com preço de caixa.

    18/12/2026: a NF do bocal entrou calada e o erro só apareceu meses depois, quando alguém contou a
    prateleira. Agora a linha que destoa diz na hora o preço que entrou e o que o item costuma custar —
    sem barrar nada, porque recusar entrada só esconde a mercadoria que chegou.
    """
    linha = db.session.get(DocumentoEntradaEstoqueItem, int(linha_id))
    if linha is None:
        return None
    achados = [a for a in analisar([linha.codigo_item]) if a["linha_id"] == int(linha_id)]
    if not achados:
        return None
    achado = achados[0]
    nome = str(achado["descricao"] or achado["codigo"]).upper()
    return (
        f"CONFIRA {nome}: ENTROU A R$ {achado['preco_por_unidade']:.2f} POR UNIDADE E "
        f"{achado['referencia_veio_de'].upper()} DIZ R$ {achado['preco_de_referencia']:.2f}. "
        f"SE VEIO EM CAIXA DE {achado['por_caixa']}, SÃO {achado['quantidade_corrigida']:g} E NÃO "
        f"{achado['quantidade_lancada']:g}."
    )


def resumo_por_item(codigos: Iterable[str] | None = None, **kwargs: Any) -> dict[str, dict[str, Any]]:
    """{codigo: {linhas, faltando, unidade...}} só dos itens com entrada em caixa ainda aberta."""
    resultado: dict[str, dict[str, Any]] = {}
    for achado in analisar(codigos, **kwargs):
        if achado["corrigida"]:
            continue
        atual = resultado.setdefault(achado["codigo"], {"linhas": [], "faltando": 0.0})
        atual["linhas"].append(achado)
        atual["faltando"] = round(atual["faltando"] + achado["faltando"], 6)
    return resultado


def corrigir_linha(linha_id: int, *, por_caixa: int, matricula: str | None = None) -> dict[str, Any]:
    """Põe no estoque o que veio dentro das caixas e acerta o preço daquela linha e o do item.

    Quem conhece a caixa é quem tem a embalagem na mão: por isso o número pode ser trocado depois. No bocal, a
    conta do preço indicava 16 e a caixa era de 25 — a segunda correção lança só a diferença, nunca tudo de novo.
    """
    from .balance_provider import balance_provider
    from .inventory import inventory_service
    from .inventory_engine import inventory_engine

    por_caixa = int(por_caixa)
    if por_caixa < 2:
        raise ValueError("A caixa precisa ter pelo menos 2 unidades.")

    linha = db.session.get(DocumentoEntradaEstoqueItem, int(linha_id))
    if linha is None:
        raise ValueError("Linha da nota não encontrada.")
    ja_feito = _correcoes_feitas().get(str(linha.id_documento_item))
    if ja_feito and ja_feito == por_caixa:
        raise ValueError(f"Esta linha da nota já foi corrigida com {por_caixa} por caixa.")
    item = db.session.get(Item, linha.codigo_item)
    if item is None:
        raise ValueError("Item não encontrado.")
    documento = db.session.get(DocumentoEntradaEstoque, linha.documento_id)

    quantidade = _numero(linha.quantidade)
    if quantidade <= 0:
        raise ValueError("A linha da nota não tem quantidade.")
    # o que ainda falta entrar: o total da caixa nova menos o que a correção anterior já pôs no estoque
    faltando = quantidade * (por_caixa - (ja_feito or 1))
    unidade = str(linha.unidade_quantidade or "unidade")
    numero = getattr(documento, "numero_documento", "") or ""
    nota = f"NF {numero}: {quantidade:g} x {por_caixa} por caixa".strip()
    if ja_feito:
        nota = f"{nota} (antes {ja_feito} por caixa)"

    saldo_antes = float(balance_provider.get_balance(linha.codigo_item).quantity_base)
    inventory_engine.register_adjustment(
        product_id=linha.codigo_item,
        quantity=faltando,
        from_unit=unidade,
        metadata={
            "source": FONTE,
            "channel": "estoque",
            "reference_type": REFERENCIA,
            "reference_id": str(linha.id_documento_item),
            "documento_id": linha.documento_id,
            "numero_documento": numero,
            "por_caixa": por_caixa,
            "por_caixa_anterior": ja_feito,
            "user_id": matricula,
            "matricula": matricula,
            "observacao": nota,
        },
        commit=False,
        write_audit=True,
    )

    total = _numero(linha.valor_total) or (_numero(linha.valor_unitario) * quantidade)
    base_corrigida = quantidade * por_caixa
    linha.quantidade_base = base_corrigida
    linha.fator_preco_base = float(por_caixa)
    if total > 0:
        linha.valor_unitario_base = round(total / base_corrigida, 6)
    # O preço de compra do item só muda se foi esta nota que o gravou: senão, uma nota antiga
    # passaria por cima do preço de uma mais nova.
    if total > 0 and str(item.preco_compra_documento or "") == str(numero):
        item.preco_compra_unitario_base = linha.valor_unitario_base
        item.preco_compra_fator_base = float(por_caixa)

    db.session.commit()
    try:
        inventory_engine.sync_packaging_read_model(product_id=linha.codigo_item, commit=True)
    except Exception:
        db.session.rollback()
    inventory_service.invalidate_realtime_views()
    saldo_depois = float(balance_provider.get_balance(linha.codigo_item).quantity_base)
    return {
        "linha_id": linha.id_documento_item,
        "codigo": linha.codigo_item,
        "documento": numero,
        "por_caixa": por_caixa,
        "quantidade_lancada": quantidade,
        "quantidade_corrigida": base_corrigida,
        "saldo_antes": saldo_antes,
        "saldo_depois": saldo_depois,
        "preco_por_unidade": linha.valor_unitario_base,
    }
