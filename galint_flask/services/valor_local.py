"""Quanto cada local gastou no dia (22/12/2026): a faixa "NO LOCAL PISCINA · R$ 58,00 EM MATERIAIS HOJE" do cartão da
saída e do painel ao vivo da retirada assistida.

Pedido do usuário: "No local: Piscina está sendo usado 300 reais em materiais hoje!". Regra dele para o valor: "ferramentas
e materiais que retornam o valor retorna. agora ferramentas que quebram e se perdem o valor é subtraido. matriais não
serão usados novamente". Por isso:
- material que sai conta no local e no dia da saída (não volta a ser usado);
- material devolvido devolve o valor à saída de onde veio. O evento da devolução não grava local nem saída: a origem é a
  última saída do mesmo item para a mesma pessoa até a hora da devolução (a pessoa vem de "Retirado por: … (Mat. X)" da
  descrição; sem isso, a matrícula do evento);
- ferramenta que sai não conta (volta ao almoxarifado);
- ferramenta quebrada ou perdida conta no local da retirada dela, no dia da quebra/perda (o registro guarda "saida:ID"
  ou "retirada_ferramenta:ID"; o registro antigo, sem esse vínculo, não tem local e fica de fora).

Preço: o mesmo do extrato do colaborador e da página de Ferramentas (colaborador_extrato.valor_unitario), na unidade base;
a quantidade da saída também, pelo motor (legacy_stock_normalizer.quantidades_base_das_saidas, 22/12/2026). Local: o texto digitado, juntando espaços e em maiúsculas (a mesma
chave do consumo por local do Financeiro); "JARDINS" e "JARDINS - PERGOLADO" são locais diferentes.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Iterable

from ..extensions import db
from ..models import InventarioEvento, Item, RetiradaFerramenta, Saida
from ..utils.time_service import TimeService
from .colaborador_extrato import valor_unitario
from .legacy_stock_normalizer import quantidades_base_das_saidas
from .tool_custody_service import vinculo_da_perda

_RETIRANTE = re.compile(r"\(\s*Mat\.?\s*(\d+)\s*\)", re.IGNORECASE)


def chave_local(texto: object) -> str:
    """"  bloco 6 -  terraço " → "BLOCO 6 - TERRAÇO" (a mesma chave do Financeiro)."""
    return " ".join(str(texto or "").split()).upper()


def e_ferramenta(item: Item | None) -> bool:
    return "ferrament" in str(getattr(item, "categoria", "") or "").lower()


def preco_unitario(item: Item | None) -> float:
    """Preço na unidade base (0 quando o item não tem preço)."""
    return float(valor_unitario(item)[0] or 0.0)


def _retirante(evento: InventarioEvento) -> str:
    achado = _RETIRANTE.search(str(evento.descricao or ""))
    return achado.group(1) if achado else str(evento.matricula or "").strip()


def valores_do_dia(dia: date | None = None, locais: Iterable[str] | None = None) -> dict[str, float]:
    """{local: valor em R$} do dia (hoje quando `dia` é None). Com `locais`, só esses; local sem gasto fica de fora."""
    dia = dia or TimeService.now_db().date()
    inicio = datetime.combine(dia, time.min)
    fim = inicio + timedelta(days=1)
    alvo = {chave_local(local) for local in locais} if locais is not None else None
    itens: dict[str, Item | None] = {}

    def item_de(codigo: str | None) -> Item | None:
        codigo = str(codigo or "").strip()
        if codigo not in itens:
            itens[codigo] = db.session.get(Item, codigo) if codigo else None
        return itens[codigo]

    totais: dict[str, float] = defaultdict(float)

    # 1) Material que saiu no dia.
    do_dia: dict[int, Saida] = {}
    restante: dict[int, float] = {}
    saidas = Saida.query.filter(Saida.data_saida >= inicio, Saida.data_saida < fim).all()
    em_base = quantidades_base_das_saidas(saidas)  # 1 ROLO de fita = 20 M (o número da linha é o digitado)
    for saida in saidas:
        chave = chave_local(saida.local_servico)
        if alvo is not None and chave not in alvo:
            continue
        item = item_de(saida.codigo_item)
        quantidade = em_base.get(int(saida.id_saida or 0), 0.0)
        if e_ferramenta(item) or quantidade <= 0:
            continue
        totais[chave] += quantidade * preco_unitario(item)
        do_dia[saida.id_saida] = saida
        restante[saida.id_saida] = quantidade

    # 2) Material devolvido: o valor volta para a saída de origem (só as saídas deste dia entram na conta do dia).
    if do_dia:
        codigos = {str(saida.codigo_item or "") for saida in do_dia.values()}
        devolucoes = (
            InventarioEvento.query
            .filter(InventarioEvento.tipo == "devolucao_material", InventarioEvento.data_evento >= inicio,
                    InventarioEvento.codigo_item.in_(codigos))
            .order_by(InventarioEvento.data_evento, InventarioEvento.id_evento)
            .all()
        )
        for evento in devolucoes:
            origem = (
                Saida.query
                .filter(Saida.codigo_item == evento.codigo_item, Saida.matricula == _retirante(evento),
                        Saida.data_saida <= evento.data_evento)
                .order_by(Saida.data_saida.desc(), Saida.id_saida.desc())
                .first()
            )
            if origem is None or origem.id_saida not in do_dia:
                continue
            volta = min(float(evento.quantidade or 0.0), restante[origem.id_saida])
            if volta <= 0:
                continue
            restante[origem.id_saida] -= volta
            totais[chave_local(origem.local_servico)] -= volta * preco_unitario(item_de(evento.codigo_item))

    # 3) Ferramenta quebrada ou perdida no dia: conta no local da retirada dela.
    perdas = (
        InventarioEvento.query
        .filter(InventarioEvento.tipo == "quebra_ferramenta", InventarioEvento.data_evento >= inicio,
                InventarioEvento.data_evento < fim)
        .all()
    )
    for evento in perdas:
        vinculo = vinculo_da_perda(evento.descricao)
        if vinculo is None:
            continue
        origem_tipo, ident = vinculo
        registro = db.session.get(Saida if origem_tipo == "saida" else RetiradaFerramenta, ident)
        chave = chave_local(getattr(registro, "local_servico", None))
        if not chave or (alvo is not None and chave not in alvo):
            continue
        totais[chave] += float(evento.quantidade or 0.0) * preco_unitario(item_de(evento.codigo_item))

    return {chave: round(max(valor, 0.0), 2) for chave, valor in totais.items() if chave}
