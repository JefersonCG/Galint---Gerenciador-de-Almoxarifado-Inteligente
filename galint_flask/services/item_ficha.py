"""Ficha do item no modal da categoria (Itens cadastrados), 02/12/2026.

Pedido do usuário: "AO CLICAR NO ITEM ABRA NESSE MESMO MODAL AS INFORMAÇÕES DO ITEM, VALOR, NFS, CHAVE DE ACESSO, E NA
OUTRA METADE DA TELA DO MODAL, EXIBIRÁ TODOS OS LUGARES ONDE FOI INSTALADO E POR QUEM FOI ... PARA TODOS OS ITENS."

- Metade esquerda: saldo, preço unitário (mesma ordem do extrato do colaborador: compra na unidade base, compra,
  reposição na unidade base, reposição; reposição sai marcada como estimada), valor em estoque e todas as NFs do item
  (lançamentos do Financeiro) com chave de acesso. Valores em R$ só para o administrador.
- Metade direita: cada saída do item com o local e o colaborador que retirou, mais as retiradas de ferramenta feitas só
  pelo módulo de ferramentas (a retirada gravada junto com a saída, ±5 min, conta uma vez, como no extrato), e o total
  devolvido.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any

from ..extensions import db
from ..models import FinanceLedgerEntry, InventarioEvento, Item, RetiradaFerramenta, Saida, StockMovement, Usuario
from .colaborador_extrato import EVENTOS, MESMO_MOVIMENTO, valor_unitario
from .operation_visual_payload import OperationVisualPayloadService as Rotulos

SEM_LOCAL = "SEM LOCAL INFORMADO"


def _texto(valor: Any) -> str:
    texto = str(valor or "").strip()
    return "" if texto.lower() in {"none", "null"} else texto


def _plural(unidade: str, quantidade: float) -> str:
    """"80 pacote" -> "80 pacotes" (unidade da NF vem no singular); siglas (un, kg, m) ficam como estão."""
    unidade = (unidade or "").strip()
    if abs(float(quantidade or 0.0) - 1.0) <= 1e-9 or len(unidade) <= 3 or unidade.lower().endswith("s"):
        return unidade
    return unidade + ("S" if unidade.isupper() else "s")


def _data(valor: Any) -> str | None:
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    return None


def _saldo(item: Item) -> tuple[float, str]:
    try:
        from .balance_provider import BalanceProvider

        saldo = BalanceProvider.get_balances([item.codigo_item], items_by_id={item.codigo_item: item}).get(item.codigo_item)
        return float(getattr(saldo, "quantity_base", 0.0) or 0.0), (getattr(saldo, "unit_base", None) or item.unidade or "").strip()
    except Exception:  # noqa: BLE001 - a ficha abre mesmo sem o saldo
        return 0.0, (item.unidade or "").strip()


def _nfs(item: Item, incluir_valores: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    lancamentos = (
        FinanceLedgerEntry.query
        .filter(FinanceLedgerEntry.codigo_item == item.codigo_item)
        .order_by(FinanceLedgerEntry.data_lancamento.desc(), FinanceLedgerEntry.id.desc())
        .all()
    )
    nfs = []
    total = quantidade = 0.0
    for e in lancamentos:
        linha = {
            "emissao": _data(e.data_emissao_documento) or _data(e.data_lancamento.date() if e.data_lancamento else None),
            "numero": _texto(e.numero_documento) or "—",
            "tipo": (_texto(e.tipo_documento) or "nf").upper(),
            "chave": _texto(e.chave_acesso),
            "fornecedor": e.fornecedor.nome_exibicao() if e.fornecedor else "",
            "quantidade": float(e.quantidade or 0.0),
            "unidade": _plural(_texto(e.unidade_quantidade) or (item.unidade or ""), float(e.quantidade or 0.0)),
            "comprovado": (e.comprovacao_status or "") == "comprovado",
        }
        if incluir_valores:
            linha["valor_unitario"] = float(e.valor_unitario or 0.0)
            linha["valor_total"] = round(float(e.valor_total or 0.0), 2)
        total += float(e.valor_total or 0.0)
        quantidade += float(e.quantidade or 0.0)
        nfs.append(linha)
    resumo = {"nfs": len({(n["chave"] or f"{n['tipo']}:{n['numero']}") for n in nfs}), "lancamentos": len(nfs)}
    if incluir_valores:
        resumo["total_comprado"] = round(total, 2)
    return nfs, resumo


def _qtd_txt(valor: float, item: Item) -> str:
    """Quantidade na unidade base com o equivalente em embalagens ("300 unidades (3 pacotes)"), como nos avisos."""
    try:
        return Rotulos.format_balance_display(valor, item) or f"{valor:g}"
    except Exception:  # noqa: BLE001
        return f"{valor:g}"


def _movimento_da_saida(saida: Saida, por_referencia: dict[str, list[StockMovement]]) -> StockMovement | None:
    candidatos = por_referencia.get(str(saida.id_saida)) or []
    if len(candidatos) == 1:
        return candidatos[0]
    try:
        return Rotulos._get_saida_stock_movement(saida)
    except Exception:  # noqa: BLE001
        return None


def _instalacoes(item: Item) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """A quantidade da saída é gravada como foi digitada (3 = 3 pacotes do SACO LIXO 300 L, conferido em 02/12/2026):
    a base vem do movimento de estoque da saída, e o texto mostra o que foi digitado ("3 pacotes")."""
    codigo = item.codigo_item
    nomes: dict[str, str] = {}

    def nome(matricula: str | None) -> str:
        if not matricula:
            return "—"
        if matricula not in nomes:
            usuario = db.session.get(Usuario, matricula)
            nomes[matricula] = (usuario.nome if usuario and usuario.nome else matricula)
        return nomes[matricula]

    por_referencia: dict[str, list[StockMovement]] = defaultdict(list)
    for movimento in StockMovement.query.filter(StockMovement.product_id == codigo, StockMovement.movement_type == "saida").all():
        if movimento.reference_id:
            por_referencia[str(movimento.reference_id)].append(movimento)

    linhas: list[dict[str, Any]] = []
    saidas = Saida.query.filter(Saida.codigo_item == codigo).all()
    horarios = [s.data_saida for s in saidas if s.data_saida]
    for s in saidas:
        movimento = _movimento_da_saida(s, por_referencia)
        base = Rotulos._resolve_quantity_base(s, movimento)
        if base is None:
            base = abs(float(s.quantidade or 0.0))
        try:
            texto = Rotulos.format_saida_quantity_display(s, item, movement=movimento) if movimento else None
        except Exception:  # noqa: BLE001
            texto = None
        linhas.append({"quando": s.data_saida, "local": _texto(s.local_servico), "matricula": s.matricula or "",
                       "quantidade": base, "texto": texto or _qtd_txt(base, item), "origem": "saida"})
    for r in RetiradaFerramenta.query.filter(RetiradaFerramenta.codigo_item == codigo).all():
        if r.data_retirada and any(abs(r.data_retirada - h) <= MESMO_MOVIMENTO for h in horarios):
            continue  # gravada junto com a saída: já está na lista
        quantidade = float(r.quantidade or 0.0)
        linhas.append({"quando": r.data_retirada, "local": _texto(r.local_servico), "matricula": r.matricula or "",
                       "quantidade": quantidade, "texto": _qtd_txt(quantidade, item), "origem": "ferramenta"})

    devolucoes = [t for t, (_rotulo, sentido) in EVENTOS.items() if sentido == "devolucao"]
    devolvido = sum(float(e.quantidade or 0.0) for e in InventarioEvento.query.filter(
        InventarioEvento.codigo_item == codigo, InventarioEvento.tipo.in_(devolucoes)).all())

    linhas.sort(key=lambda l: l["quando"] or datetime.min, reverse=True)
    por_local: dict[str, dict[str, Any]] = defaultdict(lambda: {"quantidade": 0.0, "vezes": 0, "colaboradores": set(), "ultima": None})
    instalacoes = []
    for l in linhas:
        local = l["local"].upper() or SEM_LOCAL
        colaborador = nome(l["matricula"])
        grupo = por_local[local]
        grupo["quantidade"] += l["quantidade"]
        grupo["vezes"] += 1
        grupo["colaboradores"].add(colaborador)
        if l["quando"] and (grupo["ultima"] is None or l["quando"] > grupo["ultima"]):
            grupo["ultima"] = l["quando"]
        instalacoes.append({"data": _data(l["quando"]), "local": local, "colaborador": colaborador,
                            "quantidade": round(l["quantidade"], 3), "quantidade_txt": l["texto"], "origem": l["origem"]})
    locais = sorted(
        ({"local": local, "quantidade": round(g["quantidade"], 3), "quantidade_txt": _qtd_txt(g["quantidade"], item),
          "vezes": g["vezes"], "colaboradores": sorted(g["colaboradores"]), "ultima": _data(g["ultima"])}
         for local, g in por_local.items()),
        key=lambda g: (g["local"] == SEM_LOCAL, -g["quantidade"]),
    )
    saiu = round(sum(l["quantidade"] for l in linhas), 3)
    resumo = {
        "saiu": saiu,
        "saiu_txt": _qtd_txt(saiu, item),
        "devolvido": round(devolvido, 3),
        "devolvido_txt": _qtd_txt(devolvido, item) if devolvido else "",
        "locais": sum(1 for g in locais if g["local"] != SEM_LOCAL),
        "colaboradores": len({l["matricula"] for l in linhas if l["matricula"]}),
    }
    return instalacoes, locais, resumo


def ficha(codigo: str, *, incluir_valores: bool) -> dict[str, Any] | None:
    item = db.session.get(Item, codigo)
    if item is None:
        return None
    saldo, unidade = _saldo(item)
    dados_item: dict[str, Any] = {
        "codigo": item.codigo_item,
        "descricao": item.descricao or item.codigo_item,
        "marca": item.marca or "",
        "categoria": item.categoria or "",
        "unidade": unidade,
        "saldo": round(saldo, 3),
        "saldo_txt": _qtd_txt(saldo, item),
    }
    if incluir_valores:
        unitario, fonte = valor_unitario(item)
        dados_item.update({
            "preco": round(unitario, 4) if unitario else None,
            "preco_fonte": fonte,
            "preco_estimado": fonte == "Reposição",
            "valor_estoque": round(saldo * unitario, 2) if unitario else None,
        })
    nfs, resumo_nfs = _nfs(item, incluir_valores)
    instalacoes, locais, resumo_locais = _instalacoes(item)
    return {
        "item": dados_item,
        "nfs": nfs,
        "resumo_nfs": resumo_nfs,
        "instalacoes": instalacoes,
        "locais": locais,
        "resumo_locais": resumo_locais,
        "valores": bool(incluir_valores),
    }
