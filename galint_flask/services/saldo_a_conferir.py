"""Saldo a conferir (08/12/2026): itens cujo saldo do sistema precisa de contagem física.

Pedido do usuário, depois da varredura da FITA ISOLANTE (planilha "GALINT - CONFERENCIA DE SALDOS 08.12.2026"): "pode
fazer o 'Saldo a conferir' e coloca ele no apk também. e ele vai mostrar quais itens têm que ter conferência, e ao
clicar vai abrir como se fosse a tela de 'toque para ler'". No site, aba do modal Itens zerados (com CONTAR); no app,
a lista que abre o painel de contagem da tela inicial.

Provável = última contagem feita por pessoa (ajuste com "de X para Y", ou a contagem registrada em
`conferencias_saldo`, que vale mesmo quando o saldo já estava certo) + tudo o que foi registrado depois: saída pela
quantidade convertida pelo motor, entrada, NF pelo documento fiscal, devoluções. A cópia automática de 19/08 ("fase 2",
matrícula 0000000000000) e as cópias do ledger_backfill não contam como contagem. Entra na lista:

1. embalagem contada como unidade (a saída de 1 rolo tirou 1 m do saldo exibido; corrigido em dde10e1c, sem retroativo);
2. devolução repetida (voltou de novo sem ter saído: a LUMINÁRIA LED 300W e o SENSOR DE PRESENÇA do RAIMUNDO);
3. saldo negativo;
4. cópia automática de 19/08 depois da última contagem, com diferença;
5. contado, mas o saldo não fecha com o que foi registrado depois.

A conta leva uns 10 s (todas as saídas, entradas, eventos e o razão): roda em segundo plano e fica guardada por 20 min.
O item contado depois da conta sai da lista na hora (consulta leve a cada pedido).
"""
from __future__ import annotations

import logging
import re
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from flask import current_app

from ..extensions import db
from ..models import (
    ConferenciaSaldo,
    DocumentoEntradaEstoqueItem,
    Entrada,
    InventarioEvento,
    Item,
    Saida,
    StockMovement,
    Usuario,
)
from ..utils.time_service import TimeService

logger = logging.getLogger(__name__)

SISTEMA = "0000000000000"
VALIDADE = timedelta(minutes=20)
_EXIBIDO_RE = re.compile(r"exibido\s+(-?[0-9]+(?:\.[0-9]+)?)\s*->\s*(-?[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_PAR_RE = re.compile(r"de\s+(-?[0-9]+(?:\.[0-9]+)?)\s+para\s+(-?[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_SAIDA_REFS = {"movements_saida_multipla", "api_mobile_retirar_multipla", "api_mobile_retirar", "legacy_movimento"}
_FLUXO_SO_NO_RAZAO = {"entrada_documento_item", "entrada_documento_item_exclusao", "excl_reversa"}
_TIPOS_DE_CONTAGEM = ("ajuste_admin_saldo", "ajuste_estoque")

MOTIVOS: dict[str, tuple[int, str]] = {
    "embalagem_como_unidade": (1, "EMBALAGEM CONTADA COMO UNIDADE"),
    "devolucao_repetida": (2, "DEVOLUÇÃO REPETIDA"),
    "negativo": (3, "SALDO NEGATIVO"),
    "copia_1908": (4, "CÓPIA AUTOMÁTICA DE 19/08"),
    "nao_fecha": (5, "NÃO FECHA COM A ÚLTIMA CONTAGEM"),
}


def _texto(item: Item, valor: float | None) -> str:
    """"13 ROLOS + 17 M" quando há embalagem; senão "277 M"."""
    from .historico_do_item import _nome_da_unidade, _numero
    from .legacy_stock_normalizer import resolve_canonical_unit, resolve_packaging_factor

    if valor is None:
        return ""
    unidade = resolve_canonical_unit(item) or ""
    base = f"{_numero(valor)} {_nome_da_unidade(unidade, valor)}".strip()
    try:
        fator = float(resolve_packaging_factor(item) or 0.0)
    except Exception:
        fator = 0.0
    embalagem = str(getattr(item, "tipo_embalagem_novo", None) or "").strip().lower()
    if fator <= 1 or not embalagem or embalagem == unidade or valor < 0:
        return base
    inteiras = int(valor // fator)
    solto = round(valor - inteiras * fator, 3)
    if inteiras <= 0:
        return base
    texto = f"{inteiras} {_nome_da_unidade(embalagem, inteiras)}"
    if solto > 1e-6:
        texto += f" + {_numero(solto)} {_nome_da_unidade(unidade, solto)}"
    return texto


def _ancora(eventos: list[InventarioEvento], marcas: list[ConferenciaSaldo]) -> tuple[datetime, float, str | None] | None:
    """Última contagem feita por pessoa: (quando, saldo na unidade base, matrícula)."""
    melhor = None
    for evento in eventos:
        if str(evento.matricula or "").strip() == SISTEMA or evento.data_evento is None:
            continue
        tipo = (evento.tipo or "").lower()
        descricao = evento.descricao or ""
        alvo = None
        if tipo == "ajuste_admin_saldo":
            par = _EXIBIDO_RE.search(descricao) or _PAR_RE.search(descricao)
            alvo = float(par.group(2)) if par else None
        elif tipo == "ajuste_estoque":
            pares = _PAR_RE.findall(descricao)
            alvo = float(pares[-1][1]) if pares else None
        if alvo is not None and (melhor is None or evento.data_evento >= melhor[0]):
            melhor = (evento.data_evento, alvo, evento.matricula)
    for marca in marcas:
        if marca.created_at is not None and (melhor is None or marca.created_at >= melhor[0]):
            melhor = (marca.created_at, float(marca.saldo_base or 0.0), marca.matricula)
    return melhor


def _devolucoes_repetidas(codigos_pares: set[tuple[str, str]], itens: dict[str, Item]) -> dict[str, list[tuple[datetime, float]]]:
    """{item: [(quando, quanto voltou a mais)]}: devoluções que a regra de 08/12/2026 recusaria."""
    from .inventory import inventory_service

    resultado: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    for codigo, matricula in codigos_pares:
        item = itens.get(codigo)
        if item is None or not matricula:
            continue
        try:
            unidade = inventory_service._get_default_material_return_unit_code(item)
            linha_do_tempo = inventory_service._build_material_return_timeline(codigo=codigo, matricula=matricula)
            excessos: list = []
            inventory_service._alocar_devolucoes_de_material(
                item=item, timeline=linha_do_tempo, target_unit=unidade, default_unit=unidade, excessos=excessos,
            )
        except Exception:
            logger.exception("Saldo a conferir: devoluções de %s/%s", codigo, matricula)
            continue
        for quando, row, excesso in excessos:
            if getattr(row, "tipo", None) == "devolucao_material":
                resultado[codigo].append((quando, excesso))
    return resultado


def analisar() -> list[dict[str, Any]]:
    """Todos os itens que precisam de contagem, do mais urgente ao menos. Só leitura."""
    from .balance_provider import balance_provider
    from .legacy_stock_normalizer import (
        _normalize_entry_quantity,
        _normalize_event_delta,
        _normalize_exit_quantity,
        _observacao_em_unidade_base,
        resolve_packaging_factor,
    )

    itens = {item.codigo_item: item for item in Item.query.filter(Item.pre_cadastro_pendente.isnot(True)).all()}
    if not itens:
        return []
    tela = balance_provider.get_balances(list(itens), items_by_id=itens)

    saidas: dict[str, list[Saida]] = defaultdict(list)
    for saida in Saida.query.all():
        saidas[saida.codigo_item].append(saida)
    entradas: dict[str, list[Entrada]] = defaultdict(list)
    for entrada in Entrada.query.all():
        entradas[entrada.codigo_item].append(entrada)
    eventos: dict[str, list[InventarioEvento]] = defaultdict(list)
    pares_com_devolucao: set[tuple[str, str]] = set()
    for evento in InventarioEvento.query.order_by(InventarioEvento.data_evento, InventarioEvento.id_evento).all():
        eventos[evento.codigo_item].append(evento)
        if evento.tipo == "devolucao_material" and evento.matricula:
            pares_com_devolucao.add((evento.codigo_item, str(evento.matricula)))
    marcas: dict[str, list[ConferenciaSaldo]] = defaultdict(list)
    for marca in ConferenciaSaldo.query.all():
        marcas[marca.codigo_item].append(marca)

    motor_da_saida: dict[tuple[str, int], tuple[float, dict]] = {}
    motor_da_entrada: dict[tuple[str, int], float] = {}
    sem_numero: dict[str, list[StockMovement]] = defaultdict(list)
    so_no_razao: dict[str, list[StockMovement]] = defaultdict(list)
    doc_com_entrada = {
        linha.id_documento_item
        for linha in DocumentoEntradaEstoqueItem.query.filter(DocumentoEntradaEstoqueItem.entrada_id.isnot(None)).all()
    }
    for movimento in StockMovement.query.order_by(StockMovement.id).all():
        meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
        if meta.get("source") == "ledger_backfill":
            continue
        referencia = str(movimento.reference_id or "").strip()
        if movimento.movement_type == "saida" and movimento.reference_type in _SAIDA_REFS and referencia.isdigit():
            motor_da_saida.setdefault((movimento.product_id, int(referencia)), (abs(float(movimento.quantity_base or 0)), meta))
        elif movimento.movement_type == "saida" and movimento.reference_type in _SAIDA_REFS and not referencia:
            sem_numero[movimento.product_id].append(movimento)  # março a junho: sem o número da saída
        elif meta.get("linha_antiga") == "entradas" and referencia.isdigit():
            motor_da_entrada.setdefault((movimento.product_id, int(referencia)), abs(float(movimento.quantity_base or 0)))
        elif movimento.reference_type in _FLUXO_SO_NO_RAZAO:
            if movimento.reference_type == "entrada_documento_item" and referencia.isdigit() and int(referencia) in doc_com_entrada:
                continue
            so_no_razao[movimento.product_id].append(movimento)

    # Saídas de março a junho: o movimento do motor sem o número da saída, ligado pela hora (igual, ou +3 h em UTC).
    for codigo, lista in sem_numero.items():
        usados: set[int] = set()
        for saida in saidas.get(codigo, []):
            if (codigo, saida.id_saida) in motor_da_saida or saida.data_saida is None:
                continue
            for movimento in lista:
                if movimento.id in usados or movimento.created_at is None:
                    continue
                if any(abs((movimento.created_at - (saida.data_saida + timedelta(hours=h))).total_seconds()) <= 5 for h in (0, 3)):
                    usados.add(movimento.id)
                    meta = movimento.metadata_json if isinstance(movimento.metadata_json, dict) else {}
                    motor_da_saida[(codigo, saida.id_saida)] = (abs(float(movimento.quantity_base or 0)), meta)
                    break

    repetidas = _devolucoes_repetidas(pares_com_devolucao, itens)
    nomes = {u.matricula: (u.nome or u.matricula) for u in Usuario.query.all()}

    linhas: list[dict[str, Any]] = []
    for codigo, item in itens.items():
        snapshot = tela.get(codigo)
        if snapshot is None:
            continue
        eventos_do_item = eventos.get(codigo, [])
        ancora = _ancora(eventos_do_item, marcas.get(codigo, []))
        inicio = ancora[0] if ancora else datetime.min
        provavel = ancora[1] if ancora else 0.0
        base_a_menos = 0.0
        for saida in saidas.get(codigo, []):
            if saida.data_saida is None or saida.data_saida <= inicio:
                continue
            antigo = _normalize_exit_quantity(item, saida)
            quantidade = antigo
            motor = motor_da_saida.get((codigo, saida.id_saida))
            if motor is not None:
                quantidade_motor, meta = motor
                if not _observacao_em_unidade_base(saida):
                    quantidade = quantidade_motor
                    if meta.get("linha_antiga") == "saidas":
                        antigo = quantidade_motor  # gravada depois de dde10e1c: o saldo exibido já usa o motor
                if quantidade - antigo > 1e-6:
                    base_a_menos += quantidade - antigo
            provavel -= quantidade
        for entrada in entradas.get(codigo, []):
            if entrada.data_entrada is not None and entrada.data_entrada > inicio:
                provavel += _normalize_entry_quantity(item, entrada, motor_da_entrada.get((codigo, entrada.id_entrada)))
        for evento in eventos_do_item:
            if evento.data_evento is None or evento.data_evento <= inicio or "ajuste" in (evento.tipo or "").lower():
                continue
            provavel += _normalize_event_delta(item, evento, 0.0)
        for movimento in so_no_razao.get(codigo, []):
            if movimento.created_at is not None and movimento.created_at > inicio:
                provavel += float(movimento.quantity_base or 0)
        repetida = sum(excesso for quando, excesso in repetidas.get(codigo, []) if quando > inicio)
        provavel -= repetida
        copia_1908 = any(
            str(evento.matricula or "") == SISTEMA and "fase 2" in (evento.descricao or "").lower()
            and evento.data_evento is not None and evento.data_evento > inicio
            for evento in eventos_do_item
        )

        exibido = float(snapshot.quantity_base or 0.0)
        le_o_antigo = not (snapshot.migrated or str(snapshot.source or "").startswith("stock_balance"))
        diferenca = exibido - provavel
        com_diferenca = abs(diferenca) > max(0.01, 0.005 * max(abs(exibido), abs(provavel)))
        if le_o_antigo and base_a_menos > 1e-6:
            motivo = "embalagem_como_unidade"
        elif repetida > 1e-6:
            motivo = "devolucao_repetida"
        elif exibido < -1e-6:
            motivo = "negativo"
        elif ancora and copia_1908 and com_diferenca:
            motivo = "copia_1908"
        elif ancora and com_diferenca:
            motivo = "nao_fecha"
        else:
            continue

        confiavel = bool(ancora) or motivo == "embalagem_como_unidade"
        preco = None
        for campo in ("preco_compra_unitario_base", "preco_reposicao_unitario_base"):
            valor = getattr(item, campo, None)
            if valor not in (None, "") and float(valor) > 0:
                preco = float(valor)
                break
        if preco is None:
            fator = float(resolve_packaging_factor(item) or 0) or 1.0
            for campo in ("preco_compra_unitario", "preco_reposicao_unitario", "custo_unitario"):
                valor = getattr(item, campo, None)
                if valor not in (None, "") and float(valor) > 0:
                    preco = float(valor) / fator
                    break
        prioridade, motivo_texto = MOTIVOS[motivo]
        linhas.append({
            "codigo": codigo,
            "descricao": item.descricao,
            "categoria": item.categoria,
            "foto_path": item.foto_path,
            "ultima_edicao_em": TimeService.isoformat_utc(item.ultima_edicao_em) if item.ultima_edicao_em else None,
            "motivo": motivo,
            "motivo_texto": motivo_texto,
            "prioridade": prioridade,
            "tela": round(exibido, 4),
            "tela_texto": _texto(item, exibido),
            "provavel": round(provavel, 4) if confiavel else None,
            "provavel_texto": _texto(item, provavel) if confiavel else "",
            "diferenca": round(diferenca, 4) if confiavel else None,
            "valor": round(diferenca * preco, 2) if confiavel and preco else None,
            "devolucao_repetida": round(repetida, 4) if repetida > 1e-6 else None,
            "ultima_contagem": ancora[0].isoformat(sep=" ", timespec="minutes") if ancora else None,
            "ultima_contagem_por": nomes.get(ancora[2], ancora[2]) if ancora and ancora[2] else None,
        })
    linhas.sort(key=lambda l: (l["prioridade"], -abs(l["valor"] or 0), -abs(l["diferenca"] or 0), l["descricao"] or ""))
    return linhas


# ---------- guardado em memória, calculado em segundo plano ----------
_TRAVA = threading.Lock()
_ESTADO: dict[str, Any] = {"linhas": None, "em": None, "calculando": None}


def _calcular(app) -> None:
    with app.app_context():
        inicio = TimeService.now_db()
        try:
            linhas = analisar()
            with _TRAVA:
                _ESTADO.update(linhas=linhas, em=inicio)
        except Exception:
            logger.exception("Saldo a conferir: falha na conta")
        finally:
            with _TRAVA:
                pronto = _ESTADO.get("calculando")
                _ESTADO["calculando"] = None
            if pronto is not None:
                pronto.set()
            db.session.remove()


def _contados_depois(quando: datetime) -> set[str]:
    codigos = {c for (c,) in db.session.query(ConferenciaSaldo.codigo_item).filter(ConferenciaSaldo.created_at > quando).all()}
    codigos |= {
        c for (c,) in db.session.query(InventarioEvento.codigo_item).filter(
            InventarioEvento.data_evento > quando,
            InventarioEvento.tipo.in_(_TIPOS_DE_CONTAGEM),
            InventarioEvento.matricula != SISTEMA,
        ).all()
    }
    return codigos


def listar(esperar: float = 6.0) -> dict[str, Any]:
    """{"pronto": bool, "itens": [...]}. Sem a conta guardada, espera até `esperar` segundos e, se ainda não acabou,
    devolve pronto=False (o site e o app perguntam de novo)."""
    app = current_app._get_current_object()
    if app.config.get("TESTING") or app.config.get("SALDO_A_CONFERIR_SINCRONO"):
        inicio = TimeService.now_db()
        with _TRAVA:
            _ESTADO.update(linhas=analisar(), em=inicio)
    agora = TimeService.now_db()
    with _TRAVA:
        linhas, em, pronto = _ESTADO["linhas"], _ESTADO["em"], _ESTADO["calculando"]
        if (linhas is None or em is None or agora - em > VALIDADE) and pronto is None:
            pronto = threading.Event()
            _ESTADO["calculando"] = pronto
            threading.Thread(target=_calcular, args=(app,), name="saldo-a-conferir", daemon=True).start()
    if linhas is None and pronto is not None:
        pronto.wait(max(0.0, float(esperar)))
        with _TRAVA:
            linhas, em = _ESTADO["linhas"], _ESTADO["em"]
    if linhas is None:
        return {"pronto": False, "itens": []}
    contados = _contados_depois(em)
    return {
        "pronto": True,
        "calculado_em": em.isoformat(sep=" ", timespec="minutes"),
        "itens": [linha for linha in linhas if linha["codigo"] not in contados],
    }


def esquecer() -> None:
    """Descarta a conta guardada (testes)."""
    with _TRAVA:
        _ESTADO.update(linhas=None, em=None)


__all__ = ["MOTIVOS", "analisar", "esquecer", "listar"]
