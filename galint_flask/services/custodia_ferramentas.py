"""Aba Custódia Diária da página de Ferramentas e o relatório dela com fotos (07/12/2026).

Pedido do usuário (print das abas Colaboradores, Em reparo e Perdas e quebras com "Custódia Diária" escrito em vermelho
ao lado): "preciso que crie essa aba de custódia diária de todos funcionários que estão com ferramentas em suas posses. e
um histórico de todas as ferramentas que o mesmo retirou, e devolveu e não devolveu, as perdidas e quebradas. e que nessa
aba gere um relatório de custódia diária, permanentes, devoluções e perdas, locais e datas.. nesse relatórios coloca as
fotos das ferramentas. e coloque valores de tudo de cada mês redondo, isso durante todo o periodo de custódias".

Uma linha (`Custodia`) por retirada de ferramenta, com o desfecho dela:
- saída (`saidas`) de item da categoria Ferramentas: fecha com o primeiro destes, do mesmo item e da mesma pessoa, depois
  dela: devolução, quebra/perda ou reparo (`inventario_eventos`), entrada antiga sem NF do app, ou retirada do módulo de
  Ferramentas devolvida. É a regra da ficha (`_get_active_tools_for_employee`), então "em posse" bate com ela. Desde
  07/12/2026 a perda ou quebra fecha só a retirada dela (`tool_custody_service.dono_da_perda`): duas perdas da mesma
  ferramenta em datas e locais diferentes são duas perdas, e um registro de perda não fecha a outra igual que a pessoa
  ainda tem; a retirada do módulo fechada pelo registro da perda não conta como devolução;
- retirada pelo módulo de Ferramentas (`retiradas_ferramentas`) sem saída do mesmo item em até 5 minutos (metade delas
  tem a saída gravada junto; a mesma regra do extrato): o desfecho é o status dela. Aberta conta como em posse, como na
  custódia diária do Dashboard, a não ser que o mesmo item já esteja em posse pela saída ou que seja permanente (cópia
  de saída permanente, como na ficha).
Saída de teste (registros_de_teste.MARCADOR) não entra.

Valor: o preço do extrato do colaborador (NF/compra; reposição marcada com *) × quantidade.
Mês: o mês do calendário. "Em posse no fim do mês" soma o que saiu até o último dia do mês e não tinha voltado.
Este módulo só lê o banco: seis consultas no total, sem consulta por linha.
"""
from __future__ import annotations

import unicodedata
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

from sqlalchemy import func

from ..extensions import db
from ..models import Entrada, InventarioEvento, Item, RetiradaFerramenta, Saida, Usuario
from ..utils.formatters import format_currency_br
from ..utils.time_service import TimeService
from .colaborador_extrato import MESMO_MOVIMENTO, valor_unitario
from .registros_de_teste import MARCADOR
from .tool_custody_service import ToolCustodyService, _parse_loss_damage_description, e_registro_de_perda, vinculo_da_perda

ATRASO_DIAS = 30  # diária aberta há mais de 30 dias = atrasada (mesma regra da ficha)
TIPOS_QUE_FECHAM = ("devolucao_ferramenta", "devolucao_material", "quebra_ferramenta", "reparo_ferramenta")
SITUACOES = {
    "posse": "EM POSSE",
    "devolvida": "DEVOLVIDA",
    "perdida": "PERDIDA",
    "quebrada": "QUEBRADA",
    "reparo": "REPARO",
}
MESES = ("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ")


@dataclass
class Custodia:
    origem: str  # saida | retirada_ferramenta
    registro: int
    matricula: str
    colaborador: str
    ex_funcionario: bool
    codigo: str
    descricao: str
    marca: str
    foto_path: str | None
    quantidade: float
    tipo: str  # diaria | permanente
    local: str
    retirada_em: datetime | None
    situacao: str  # chave de SITUACOES
    desfecho_em: datetime | None = None
    desfecho_obs: str = ""
    valor_unitario: float | None = None
    fonte_valor: str = "Sem valor"
    agora: datetime | None = None

    @property
    def valor_total(self) -> float | None:
        if self.valor_unitario is None:
            return None
        return round(self.valor_unitario * abs(float(self.quantidade or 0.0)), 2)

    @property
    def estimado(self) -> bool:
        return self.fonte_valor == "Reposição"

    @property
    def em_posse(self) -> bool:
        return self.situacao == "posse"

    @property
    def dias(self) -> int:
        fim = self.desfecho_em if not self.em_posse else (self.agora or TimeService.now_db())
        if not self.retirada_em or not fim:
            return 0
        return max(0, (fim - self.retirada_em).days)

    @property
    def atrasada(self) -> bool:
        return self.em_posse and self.tipo == "diaria" and self.dias > ATRASO_DIAS

    @property
    def passou_do_prazo(self) -> bool:
        """Diária que ficou mais de 30 dias com a pessoa, ainda aberta ou já devolvida (para o ranking de atrasos)."""
        return self.tipo == "diaria" and self.dias > ATRASO_DIAS

    @property
    def motivo(self) -> str:
        """O motivo escrito na perda ou quebra (vazio nas outras)."""
        if self.situacao not in ("perdida", "quebrada") or not self.desfecho_obs:
            return ""
        return str(_parse_loss_damage_description(self.desfecho_obs).get("motivo") or "")

    @property
    def situacao_label(self) -> str:
        return SITUACOES.get(self.situacao, self.situacao.upper())

    @property
    def tipo_label(self) -> str:
        return "PERMANENTE" if self.tipo == "permanente" else "DIÁRIA"


@dataclass
class Fechamento:
    referencia: datetime  # data comparada com a retirada (como na ficha)
    quando: datetime | None  # data do desfecho
    situacao: str
    observacao: str = ""
    dono: tuple[str, int] | None = None  # perda/quebra: a retirada dela ("saida" | "retirada_ferramenta", id)


@dataclass
class Colaborador:
    matricula: str
    nome: str
    ex_funcionario: bool
    custodias: list[Custodia] = field(default_factory=list)

    def _de(self, *situacoes: str) -> list[Custodia]:
        return [c for c in self.custodias if c.situacao in situacoes]

    @property
    def em_posse(self) -> list[Custodia]:
        return self._de("posse")

    @property
    def diarias(self) -> int:
        return sum(1 for c in self.em_posse if c.tipo == "diaria")

    @property
    def permanentes(self) -> int:
        return sum(1 for c in self.em_posse if c.tipo == "permanente")

    @property
    def atrasadas(self) -> int:
        return sum(1 for c in self.em_posse if c.atrasada)

    @property
    def retiradas(self) -> int:
        return len(self.custodias)

    @property
    def devolvidas(self) -> int:
        return len(self._de("devolvida", "reparo"))

    @property
    def perdidas(self) -> int:
        return len(self._de("perdida"))

    @property
    def quebradas(self) -> int:
        return len(self._de("quebrada"))

    @property
    def valor_em_posse(self) -> float:
        return round(sum(c.valor_total or 0.0 for c in self.em_posse), 2)

    @property
    def valor_perdido(self) -> float:
        return round(sum(c.valor_total or 0.0 for c in self._de("perdida", "quebrada")), 2)

    @property
    def mais_antiga(self) -> int | None:
        return max((c.dias for c in self.em_posse), default=None)


def _norm(valor: Any) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or "").strip().lower())
    return "".join(ch for ch in texto if not unicodedata.combining(ch))


def _tipo_da_saida(saida: Saida) -> str:
    permanente = ToolCustodyService.is_permanent_custody(
        tipo_custodia_raw=getattr(saida, "tipo_custodia", None),
        local_servico=saida.local_servico,
        observacao=saida.observacao,
    )
    return "permanente" if permanente else "diaria"


def _situacao_do_evento(evento: InventarioEvento) -> str:
    tipo = str(evento.tipo or "")
    if tipo == "reparo_ferramenta":
        return "reparo"
    if tipo == "quebra_ferramenta":
        return "perdida" if _parse_loss_damage_description(evento.descricao).get("kind") == "perdida" else "quebrada"
    return "devolvida"


def _local(valor: Any) -> str:
    texto = str(valor or "").strip()
    return "" if texto in {"-", "Não informado"} else texto


def carregar(agora: datetime | None = None, matricula: str | None = None) -> list[Custodia]:
    """Todas as retiradas de ferramenta, com o desfecho de cada uma (mais antigas primeiro).

    Com `matricula`, só as dessa pessoa (a página e o modal do colaborador não precisam ler a empresa toda); o
    desfecho de cada retirada depende só da mesma pessoa, então o resultado é o mesmo da leitura completa.
    """
    agora = agora or TimeService.now_db()
    itens = {
        item.codigo_item: item
        for item in Item.query.filter(func.lower(Item.categoria).contains("ferrament")).all()
    }
    if not itens:
        return []
    codigos = list(itens)

    consulta_saidas = Saida.query.filter(Saida.codigo_item.in_(codigos), Saida.matricula.isnot(None))
    consulta_retiradas = RetiradaFerramenta.query.filter(RetiradaFerramenta.codigo_item.in_(codigos))
    consulta_eventos = InventarioEvento.query.filter(
        InventarioEvento.codigo_item.in_(codigos), InventarioEvento.tipo.in_(TIPOS_QUE_FECHAM),
        InventarioEvento.matricula.isnot(None),
    )
    consulta_entradas = Entrada.query.filter(
        Entrada.codigo_item.in_(codigos), Entrada.nota_fiscal.is_(None), Entrada.matricula.isnot(None),
    )
    if matricula:
        consulta_saidas = consulta_saidas.filter(Saida.matricula == matricula)
        consulta_retiradas = consulta_retiradas.filter(RetiradaFerramenta.matricula == matricula)
        consulta_eventos = consulta_eventos.filter(InventarioEvento.matricula == matricula)
        consulta_entradas = consulta_entradas.filter(Entrada.matricula == matricula)

    saidas = [saida for saida in consulta_saidas.all() if str(saida.observacao or "").strip() != MARCADOR]
    retiradas = consulta_retiradas.all()
    eventos = consulta_eventos.all()
    entradas_sem_nf = consulta_entradas.all()

    matriculas = {s.matricula for s in saidas} | {r.matricula for r in retiradas}
    usuarios = {u.matricula: u for u in Usuario.query.filter(Usuario.matricula.in_(matriculas)).all()} if matriculas else {}

    # Dono de cada perda/quebra, como `tool_custody_service.dono_da_perda`, sem consulta por evento.
    saidas_do_par: dict[tuple[str, str], list[Saida]] = defaultdict(list)
    for saida in saidas:
        if saida.data_saida is not None:
            saidas_do_par[(saida.matricula, saida.codigo_item)].append(saida)
    for lista in saidas_do_par.values():
        lista.sort(key=lambda s: (s.data_saida, s.id_saida))
    retirada_por_id = {r.id: r for r in retiradas}

    def _dono(evento: InventarioEvento) -> tuple[str, int] | None:
        if evento.tipo != "quebra_ferramenta":
            return None
        vinculo = vinculo_da_perda(evento.descricao)
        if vinculo and vinculo[0] == "saida":
            return vinculo
        if vinculo:
            retirada = retirada_por_id.get(vinculo[1])
            if retirada is not None and retirada.data_retirada is not None:
                for saida in saidas_do_par.get((retirada.matricula, retirada.codigo_item), ()):
                    if abs(saida.data_saida - retirada.data_retirada) <= MESMO_MOVIMENTO:
                        return "saida", saida.id_saida  # perda gravada na cópia da saída
            return vinculo
        antes = [s for s in saidas_do_par.get((evento.matricula, evento.codigo_item), ()) if s.data_saida <= evento.data_evento]
        return ("saida", antes[-1].id_saida) if antes else None

    fechamentos: dict[tuple[str, str], list[Fechamento]] = defaultdict(list)
    perda_da_retirada: dict[int, Fechamento] = {}
    for evento in eventos:
        fecho = Fechamento(
            evento.data_evento, evento.data_evento, _situacao_do_evento(evento), str(evento.descricao or ""),
            dono=_dono(evento),
        )
        fechamentos[(evento.matricula, evento.codigo_item)].append(fecho)
        if fecho.dono and fecho.dono[0] == "retirada_ferramenta":
            perda_da_retirada.setdefault(fecho.dono[1], fecho)
    for entrada in entradas_sem_nf:
        fechamentos[(entrada.matricula, entrada.codigo_item)].append(Fechamento(
            entrada.data_entrada, entrada.data_entrada, "devolvida", "Devolução pelo app (entrada sem NF)",
        ))
    for retirada in retiradas:
        if retirada.status == "devolvida" and e_registro_de_perda(retirada.observacao_devolucao):
            continue  # fechada pelo registro de uma perda: não é devolução das outras
        if retirada.status in ("devolvida", "para_reparo") and retirada.data_retirada is not None:
            fechamentos[(retirada.matricula, retirada.codigo_item)].append(Fechamento(
                retirada.data_retirada, retirada.data_devolucao or retirada.data_retirada,
                "reparo" if retirada.status == "para_reparo" else "devolvida",
                str(retirada.observacao_devolucao or retirada.observacao_reparo or ""),
            ))

    def _base(matricula: str, item: Item, **campos: Any) -> Custodia:
        usuario = usuarios.get(matricula)
        unitario, fonte = valor_unitario(item)
        return Custodia(
            matricula=matricula,
            colaborador=(usuario.nome if usuario else None) or matricula,
            ex_funcionario=bool(usuario and usuario.excluido),
            codigo=item.codigo_item,
            descricao=item.descricao or item.codigo_item,
            marca=str(item.marca or "").strip(),
            foto_path=str(item.foto_path or "").strip() or None,
            valor_unitario=unitario,
            fonte_valor=fonte,
            agora=agora,
            **campos,
        )

    linhas: list[Custodia] = []
    saidas_por_par: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    diarias_em_posse: set[tuple[str, str]] = set()
    for saida in saidas:
        par = (saida.matricula, saida.codigo_item)
        saidas_por_par[par].append(saida.data_saida)
        candidatos = [
            f for f in fechamentos.get(par, ())
            if saida.data_saida and f.referencia >= saida.data_saida and f.dono in (None, ("saida", saida.id_saida))
        ]
        fecho = min(candidatos, key=lambda f: f.quando or f.referencia) if candidatos else None
        tipo = _tipo_da_saida(saida)
        if fecho is None and tipo == "diaria":
            diarias_em_posse.add(par)
        linhas.append(_base(
            saida.matricula, itens[saida.codigo_item],
            origem="saida", registro=saida.id_saida, quantidade=float(saida.quantidade or 0.0), tipo=tipo,
            local=_local(saida.local_servico), retirada_em=saida.data_saida,
            situacao=fecho.situacao if fecho else "posse",
            desfecho_em=fecho.quando if fecho else None,
            desfecho_obs=fecho.observacao if fecho else "",
        ))
    for datas in saidas_por_par.values():
        datas.sort()

    for retirada in retiradas:
        par = (retirada.matricula, retirada.codigo_item)
        datas = saidas_por_par.get(par, [])
        if retirada.data_retirada is not None and datas:
            i = bisect_left(datas, retirada.data_retirada - MESMO_MOVIMENTO)
            if i < len(datas) and datas[i] <= retirada.data_retirada + MESMO_MOVIMENTO:
                continue  # a mesma retirada gravada também como saída: vale a saída
        permanente = ToolCustodyService.is_permanent_custody(
            local_servico=retirada.local_servico, observacao=retirada.observacao,
        )
        perda = perda_da_retirada.get(retirada.id)
        if perda is not None:
            # Perda/quebra registrada nesta retirada do módulo: o status dela fica "devolvida", mas foi perda.
            situacao, quando = perda.situacao, perda.quando
        elif retirada.status in ("em_uso", "atrasada"):
            if par in diarias_em_posse:
                continue  # o Dashboard também mostra uma só
            if permanente:
                # As 11 abertas de 29/01/2026 ("FICOU SOB RESPONSABILIDADE") copiam saídas permanentes de dias antes
                # (ARCO DE SERRA, ALICATES, ESPÁTULAS): a ficha também não as conta, senão a ferramenta valeria duas.
                continue
            situacao, quando = "posse", None
        elif retirada.status == "para_reparo":
            situacao, quando = "reparo", retirada.data_devolucao
        else:
            situacao, quando = "devolvida", retirada.data_devolucao
        linhas.append(_base(
            retirada.matricula, itens[retirada.codigo_item],
            origem="retirada_ferramenta", registro=retirada.id, quantidade=float(retirada.quantidade or 0),
            tipo="permanente" if permanente else "diaria", local=_local(retirada.local_servico),
            retirada_em=retirada.data_retirada, situacao=situacao, desfecho_em=quando,
            desfecho_obs=perda.observacao if perda is not None else str(retirada.observacao_devolucao or retirada.observacao_reparo or ""),
        ))

    linhas.sort(key=lambda c: (c.retirada_em or datetime.min, c.registro))
    return linhas


def _inteiro_se_der(valor: float) -> float | int:
    valor = round(float(valor or 0.0), 3)
    return int(valor) if valor.is_integer() else valor


def _mes(d: datetime | date) -> tuple[int, int]:
    return d.year, d.month


def _fim_do_mes(ano: int, mes: int) -> datetime:
    proximo = date(ano + (mes == 12), 1 if mes == 12 else mes + 1, 1)
    return datetime.combine(proximo, datetime.min.time())


def _quando_fechou(c: Custodia) -> datetime | None:
    """Data em que a ferramenta saiu da posse (None = ainda em posse). Sem data de devolução, vale a da retirada."""
    if c.em_posse:
        return None
    return c.desfecho_em or c.retirada_em


def valores_por_mes(custodias: list[Custodia], inicio: date, fim: date, agora: datetime | None = None) -> list[dict[str, Any]]:
    """Um mês do calendário por linha, de `inicio` a `fim`: retirado, devolvido, perdido e em posse no fim do mês."""
    agora = agora or TimeService.now_db()
    meses: list[tuple[int, int]] = []
    ano, mes = inicio.year, inicio.month
    while (ano, mes) <= (fim.year, fim.month):
        meses.append((ano, mes))
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)

    linhas = []
    for ano, mes in meses:
        corte = min(_fim_do_mes(ano, mes), agora)
        conta = {chave: [0.0, 0.0] for chave in ("retiradas", "devolvidas", "perdas", "posse")}

        def _soma(chave: str, c: Custodia) -> None:
            conta[chave][0] += abs(float(c.quantidade or 0.0))
            conta[chave][1] += c.valor_total or 0.0

        for c in custodias:
            if c.retirada_em and _mes(c.retirada_em) == (ano, mes):
                _soma("retiradas", c)
            fechou = _quando_fechou(c)
            if fechou and _mes(fechou) == (ano, mes):
                _soma("perdas" if c.situacao in ("perdida", "quebrada") else "devolvidas", c)
            if c.retirada_em and c.retirada_em < corte and (fechou is None or fechou >= corte):
                _soma("posse", c)
        linhas.append({
            "ano": ano,
            "mes": mes,
            "rotulo": f"{MESES[mes - 1]}/{ano}",
            "aberto": corte == agora,
            **{f"{chave}_qtd": _inteiro_se_der(qtd) for chave, (qtd, _) in conta.items()},
            **{f"{chave}_valor": round(valor, 2) for chave, (_, valor) in conta.items()},
        })
    return linhas


def _no_periodo(c: Custodia, inicio_dt: datetime, fim_dt: datetime) -> bool:
    """Entra no histórico do período: retirada ou desfecho no período, ou ainda em posse."""
    if c.em_posse:
        return bool(c.retirada_em and c.retirada_em < fim_dt)
    for quando in (c.retirada_em, _quando_fechou(c)):
        if quando and inicio_dt <= quando < fim_dt:
            return True
    return False


# ---------------------------------------------------------------- uso por ferramenta e pizzas (07/12/2026)
# Pedido do usuário: pizza "das ferramentas que ele mais usou, das que mais ele perde" e, no PDF, "a quantidade de
# movimento de cada uma ... porcentagem ... mais usadas ... menos usadas ... perderam ... quebraram ... mais ficam em
# custódia diária em atraso".

# Paleta categórica validada (ordem fixa; da 6ª ferramenta em diante tudo vira "Outras", em cinza).
CORES_PIZZA = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac")
COR_OUTRAS = "#9ca3af"


@dataclass
class UsoFerramenta:
    """Uma ferramenta no período: quantas vezes saiu, como voltou (ou não) e quanto ficou na diária."""
    codigo: str
    descricao: str
    marca: str
    foto_path: str | None
    valor_unitario: float | None
    estimado: bool
    retiradas: int = 0
    devolvidas: int = 0
    perdidas: int = 0
    quebradas: int = 0
    em_posse: int = 0
    diarias: int = 0  # diárias abertas ou fechadas no período (base da média de dias)
    dias_diaria: int = 0
    atrasos: int = 0  # diárias que passaram de 30 dias
    atrasadas_agora: int = 0
    maior_atraso: int = 0
    valor_perdido: float = 0.0
    percentual: float = 0.0  # parte das retiradas do período

    @property
    def perdas(self) -> int:
        return self.perdidas + self.quebradas

    @property
    def media_dias_diaria(self) -> float | None:
        return round(self.dias_diaria / self.diarias, 1) if self.diarias else None


def fatias(pares: list[tuple[str, float]], limite: int = len(CORES_PIZZA)) -> list[dict[str, Any]]:
    """Fatias de uma pizza: as `limite` maiores com cor própria, o resto junto em "Outras". `arco` e `deslocamento`
    desenham a rosca em SVG (círculo de circunferência 100, começando no topo)."""
    validos = [(rotulo, float(valor)) for rotulo, valor in pares if valor and float(valor) > 0]
    validos.sort(key=lambda par: -par[1])
    total = sum(valor for _, valor in validos)
    if not total:
        return []
    principais = validos[:limite]
    resto = validos[limite:]
    if len(resto) == 1:  # uma só não vira "Outras"
        principais, resto = validos[: limite + 1], []
    lista = [(rotulo, valor, CORES_PIZZA[i % len(CORES_PIZZA)]) for i, (rotulo, valor) in enumerate(principais)]
    if resto:
        lista.append((f"Outras ({len(resto)})", sum(valor for _, valor in resto), COR_OUTRAS))
    if len(principais) > len(CORES_PIZZA):
        rotulo, valor, _ = lista[len(CORES_PIZZA)]
        lista[len(CORES_PIZZA)] = (rotulo, valor, COR_OUTRAS)

    intervalo = 0.8 if len(lista) > 1 else 0.0  # o vão entre as fatias
    saida = []
    inicio = 0.0
    for rotulo, valor, cor in lista:
        pct = valor / total * 100
        saida.append({
            "rotulo": rotulo,
            "valor": _inteiro_se_der(valor),
            "pct": round(pct, 1),
            "pct_txt": f"{pct:.1f}".replace(".", ","),
            "cor": cor,
            "arco": round(max(pct - intervalo, 0.2), 3),
            "deslocamento": round(25 - inicio, 3),
        })
        inicio += pct
    return saida


def estatisticas(
    custodias: list[Custodia], inicio_dt: datetime | None = None, fim_dt: datetime | None = None,
) -> dict[str, Any]:
    """Uso por ferramenta no período: retiradas (e a parte de cada uma), devoluções, perdas, quebras e atrasos da
    diária. Retirada conta pela data dela; devolução, perda e quebra pela data do desfecho; atraso quando a diária está
    aberta ou fechou no período (as mesmas datas dos totais da aba)."""

    def _dentro(quando: datetime | None) -> bool:
        return quando is not None and (inicio_dt is None or quando >= inicio_dt) and (fim_dt is None or quando < fim_dt)

    por_codigo: dict[str, UsoFerramenta] = {}
    perdas_por_pessoa: dict[str, list[Any]] = {}
    for c in custodias:
        uso = por_codigo.get(c.codigo)
        if uso is None:
            uso = por_codigo[c.codigo] = UsoFerramenta(
                codigo=c.codigo, descricao=c.descricao, marca=c.marca, foto_path=c.foto_path,
                valor_unitario=c.valor_unitario, estimado=c.estimado,
            )
        if _dentro(c.retirada_em):
            uso.retiradas += 1
        fechou = _quando_fechou(c)
        no_periodo = c.em_posse or _dentro(fechou)
        if c.em_posse:
            uso.em_posse += 1
        elif no_periodo:
            if c.situacao in ("perdida", "quebrada"):
                if c.situacao == "perdida":
                    uso.perdidas += 1
                else:
                    uso.quebradas += 1
                uso.valor_perdido = round(uso.valor_perdido + (c.valor_total or 0.0), 2)
                pessoa = perdas_por_pessoa.setdefault(c.matricula, [c.colaborador, 0])
                pessoa[1] += 1
            else:
                uso.devolvidas += 1
        if c.tipo == "diaria" and no_periodo:
            uso.diarias += 1
            uso.dias_diaria += c.dias
            if c.passou_do_prazo:
                uso.atrasos += 1
                uso.maior_atraso = max(uso.maior_atraso, c.dias)
                if c.em_posse:
                    uso.atrasadas_agora += 1

    usos = [
        u for u in por_codigo.values()
        if u.retiradas or u.em_posse or u.devolvidas or u.perdas or u.atrasos
    ]
    total = sum(u.retiradas for u in usos)
    for u in usos:
        u.percentual = round(u.retiradas / total * 100, 1) if total else 0.0
    usos.sort(key=lambda u: (-u.retiradas, -u.perdas, _norm(u.descricao)))

    usadas = [u for u in usos if u.retiradas]
    topo = usadas[:5]
    # As menos usadas não repetem as mais usadas (com até 5 ferramentas, não há "menos usadas" separadas).
    menos = sorted(usadas[5:], key=lambda u: (u.retiradas, _norm(u.descricao)))[:5]
    perdidas = sorted((u for u in usos if u.perdas), key=lambda u: (-u.perdas, -u.valor_perdido, _norm(u.descricao)))
    atrasadas = sorted((u for u in usos if u.atrasos), key=lambda u: (-u.atrasos, -u.maior_atraso, _norm(u.descricao)))
    return {
        "ferramentas": usos,
        "total_retiradas": total,
        "mais_usadas": topo,
        "menos_usadas": menos,
        "perdidas": perdidas,
        "atrasadas": atrasadas,
        "pizza_uso": fatias([(u.descricao, u.retiradas) for u in usadas]),
        "pizza_perdas": fatias([(u.descricao, u.perdas) for u in perdidas]),
        "pizza_perdas_colaborador": fatias([(nome, qtd) for nome, qtd in perdas_por_pessoa.values()]),
    }


def totais(custodias: list[Custodia], inicio_dt: datetime, fim_dt: datetime) -> dict[str, Any]:
    """Os números do período (quantidade e valor): em posse agora (diária e permanente), atrasadas, retiradas no
    período e o que fechou no período (devolvidas com reparo, perdidas, quebradas). Vale para a aba, o PDF e cada aba
    do Excel, coletiva ou de um colaborador, para todos contarem igual."""

    def _total(lista: list[Custodia]) -> dict[str, Any]:
        return {"qtd": len(lista), "valor": round(sum(c.valor_total or 0.0 for c in lista), 2)}

    def _fechou_no_periodo(c: Custodia) -> bool:
        fechou = _quando_fechou(c)
        return bool(fechou and inicio_dt <= fechou < fim_dt)

    diarias = [c for c in custodias if c.em_posse and c.tipo == "diaria"]
    fechadas = [c for c in custodias if not c.em_posse and _fechou_no_periodo(c)]
    return {
        "diarias": _total(diarias),
        "permanentes": _total([c for c in custodias if c.em_posse and c.tipo == "permanente"]),
        "atrasadas": sum(1 for c in diarias if c.atrasada),
        "retiradas": _total([c for c in custodias if c.retirada_em and inicio_dt <= c.retirada_em < fim_dt]),
        "devolvidas": _total([c for c in fechadas if c.situacao in ("devolvida", "reparo")]),
        "perdidas": _total([c for c in fechadas if c.situacao == "perdida"]),
        "quebradas": _total([c for c in fechadas if c.situacao == "quebrada"]),
        "sem_valor": sum(1 for c in custodias if c.valor_unitario is None),
    }


def resumo_diaria(custodias: list[Custodia]) -> dict[str, Any]:
    """Aba Custódia diária da página do colaborador: todas as diárias dele (abertas primeiro) e os números delas."""
    diarias = sorted(
        (c for c in custodias if c.tipo == "diaria"),
        key=lambda c: (not c.em_posse, -(c.retirada_em or datetime.min).timestamp()),
    )
    abertas = [c for c in diarias if c.em_posse]
    atrasadas = [c for c in abertas if c.atrasada]

    def _total(lista: list[Custodia]) -> dict[str, Any]:
        return {"qtd": len(lista), "valor": round(sum(c.valor_total or 0.0 for c in lista), 2)}

    return {
        "lista": diarias,
        "abertas": _total(abertas),
        "atrasadas": _total(atrasadas),
        "fechadas": len(diarias) - len(abertas),
        "passaram": sum(1 for c in diarias if c.passou_do_prazo),
        "media_dias": round(sum(c.dias for c in diarias) / len(diarias), 1) if diarias else None,
        "maior_prazo": max((c.dias for c in diarias), default=None),
    }


def montar(
    *, inicio: date | None = None, fim: date | None = None, matricula: str = "", busca: str = "",
    so_com_ferramenta: bool = False, agora: datetime | None = None, custodias: list[Custodia] | None = None,
) -> dict[str, Any]:
    """Dados da aba e do PDF. Sem período, vale todo o período das custódias.

    `so_com_ferramenta` só tira da lista quem não está com nada agora; totais, meses e seções contam todos do filtro.
    """
    agora = agora or TimeService.now_db()
    todas = carregar(agora) if custodias is None else custodias
    primeira = min((c.retirada_em for c in todas if c.retirada_em), default=agora)
    periodo_inicio = inicio or primeira.date()
    periodo_fim = fim or agora.date()
    if periodo_inicio > periodo_fim:
        periodo_inicio, periodo_fim = periodo_fim, periodo_inicio
    inicio_dt = datetime.combine(periodo_inicio, datetime.min.time())
    fim_dt = datetime.combine(periodo_fim + timedelta(days=1), datetime.min.time())

    termo = _norm(busca)
    do_filtro = [
        c for c in todas
        if (not matricula or c.matricula == matricula)
        and (not termo or termo in _norm(c.colaborador) or termo in _norm(c.matricula))
    ]
    nas_linhas = [c for c in do_filtro if _no_periodo(c, inicio_dt, fim_dt)]

    por_matricula: dict[str, Colaborador] = {}
    for c in nas_linhas:
        colaborador = por_matricula.get(c.matricula)
        if colaborador is None:
            colaborador = por_matricula[c.matricula] = Colaborador(c.matricula, c.colaborador, c.ex_funcionario)
        colaborador.custodias.append(c)
    colaboradores = list(por_matricula.values())
    if so_com_ferramenta:
        colaboradores = [col for col in colaboradores if col.em_posse]
    colaboradores.sort(key=lambda col: (col.ex_funcionario, not col.em_posse, -col.atrasadas, _norm(col.nome)))
    for col in colaboradores:
        col.custodias.sort(key=lambda c: (not c.em_posse, -(c.retirada_em or datetime.min).timestamp()))

    em_posse = [c for c in nas_linhas if c.em_posse]

    def _fechou_no_periodo(c: Custodia) -> bool:
        fechou = _quando_fechou(c)
        return bool(fechou and inicio_dt <= fechou < fim_dt)

    devolucoes = sorted(
        (c for c in nas_linhas if c.situacao in ("devolvida", "reparo") and _fechou_no_periodo(c)),
        key=lambda c: (_quando_fechou(c) or datetime.min), reverse=True,
    )
    perdas = sorted(
        (c for c in nas_linhas if c.situacao in ("perdida", "quebrada") and _fechou_no_periodo(c)),
        key=lambda c: (_quando_fechou(c) or datetime.min), reverse=True,
    )
    diarias = sorted((c for c in em_posse if c.tipo == "diaria"), key=lambda c: (-c.dias, _norm(c.colaborador)))
    permanentes = sorted((c for c in em_posse if c.tipo == "permanente"), key=lambda c: (_norm(c.colaborador), -c.dias))

    return {
        "inicio": periodo_inicio,
        "fim": periodo_fim,
        "primeira": primeira.date(),
        "colaboradores": colaboradores,
        # Os meses usam todas as retiradas do filtro, mesmo as de antes do período: a posse no fim do mês depende delas.
        "meses": valores_por_mes(do_filtro, periodo_inicio, periodo_fim, agora),
        "diarias": diarias,
        "permanentes": permanentes,
        "devolucoes": devolucoes,
        "perdas": perdas,
        "uso": estatisticas(nas_linhas, inicio_dt, fim_dt),
        "totais": totais(nas_linhas, inicio_dt, fim_dt),
    }


def dados_imagem_posse(
    painel: dict[str, Any], *, registrado_por: str | None = None, titulo: str = "FERRAMENTAS EM POSSE",
) -> dict[str, Any]:
    """Dados da lista de custódia em imagem (cartao_movimento.desenhar, tipo "lista"): um bloco por colaborador que
    está com ferramenta agora, cada item com "DIÁRIA/PERMANENTE · N DIAS" (09/12/2026, botão da aba Custódia Diária:
    "criar um botão na aba custódia diária para gerar uma lista em imagem"). O setor em destaque e o avatar entram pelo
    próprio desenho, achados pela matrícula."""
    grupos: list[dict[str, Any]] = []
    for col in painel.get("colaboradores") or []:
        em_posse = sorted(col.em_posse, key=lambda c: (-c.dias, _norm(c.descricao)))
        if not em_posse:
            continue
        itens = []
        for c in em_posse:
            detalhe = f"{c.tipo_label} · {c.dias} DIA{'S' if c.dias != 1 else ''}" + (" · ATRASADA" if c.atrasada else "")
            itens.append({
                "codigo": c.codigo,
                "descricao": c.descricao,
                "quantidade": f"{_qtd(c.quantidade)} UN" if float(c.quantidade or 0) != 1 else "",
                "ferramenta": True,
                "detalhe": detalhe,
            })
        grupos.append({"matricula": col.matricula, "pessoa": col.nome, "itens": itens})
    return {"tipo": "lista", "titulo": titulo, "grupos": grupos, "registrado_por": registrado_por or ""}


def _dias_texto(c: Custodia, hoje: date) -> str:
    """Há quanto tempo a diária está com a pessoa, como o painel conta (dias inteiros desde a retirada)."""
    if c.retirada_em and c.retirada_em.date() == hoje:
        return "HOJE"
    if c.dias <= 0:
        return "DESDE ONTEM"
    return f"{c.dias} DIA{'S' if c.dias != 1 else ''}"


def _local_texto(c: Custodia) -> str:
    local = str(c.local or "").strip()
    return "" if _norm(local) in ("", "nao informado") else local


def dados_imagem_diaria(
    custodias: list[Custodia], *, agora: datetime | None = None, registrado_por: str | None = None,
) -> dict[str, Any]:
    """Custódia diária em imagem para o WhatsApp (18/12/2026). Pedido do usuário, com o print do painel "Ferramentas em
    Custódia" do Dashboard: "preciso que coloque um botão de compartilhamento das ferramentas em custódia diária. tantos
    a devolvidas como as não devolvidas (em atraso) em uma imagem igual aos de retiradas".

    Duas seções no cartão padrão das retiradas (cartao_padrao.desenhar_secoes, desde 22/12/2026 com os valores), um
    bloco por colaborador em cada uma:
    - NÃO DEVOLVIDAS: toda diária ainda em posse (as mesmas do painel), com há quanto tempo; "EM ATRASO" onde o painel
      mostra pendência (mais de ATRASO_DIAS dias, a regra da ficha), para a imagem não contradizer o painel;
    - DEVOLVIDAS HOJE: as diárias que voltaram hoje (também as que voltaram para reparo).
    Permanentes, perdas e quebras ficam fora. Sem nada nas duas, `secoes` vem vazia.
    """
    agora = agora or TimeService.now_db()
    hoje = agora.date()
    diarias = [c for c in custodias if c.tipo == "diaria"]
    abertas = [c for c in diarias if c.em_posse]
    voltaram = [
        c for c in diarias
        if c.situacao in ("devolvida", "reparo") and (_quando_fechou(c) or datetime.min).date() == hoje
    ]

    def _retirada(c: Custodia) -> str:
        if not c.retirada_em:
            return ""
        if c.retirada_em.date() == hoje:
            return f"RETIRADA ÀS {c.retirada_em:%H:%M}"
        return f"RETIRADA EM {c.retirada_em:%d/%m/%Y} ÀS {c.retirada_em:%H:%M}"

    def _quantidade(c: Custodia, texto: str) -> str:
        return f"{_qtd(c.quantidade)} UN · {texto}" if float(c.quantidade or 0) != 1 else texto

    def _item(c: Custodia, quantidade: str, detalhe: list[str]) -> dict[str, Any]:
        return {
            "codigo": c.codigo,
            "descricao": c.descricao,
            "quantidade": quantidade,
            "quantidade_base": float(c.quantidade or 1),  # a conta do valor ("2 × R$ 33,22"); o texto diz o tempo
            "ferramenta": True,
            "detalhe": " · ".join(parte for parte in detalhe if parte),
        }

    def _grupos(lista: list[Custodia], item_de, ordem_pessoa, ordem_item) -> list[dict[str, Any]]:
        por_pessoa: dict[str, list[Custodia]] = defaultdict(list)
        for c in lista:
            por_pessoa[c.matricula].append(c)
        grupos = []
        for matricula, dela in sorted(por_pessoa.items(), key=lambda par: ordem_pessoa(par[1])):
            grupos.append({
                "matricula": matricula,
                "pessoa": dela[0].colaborador,
                "itens": [item_de(c) for c in sorted(dela, key=ordem_item)],
            })
        return grupos

    nao_devolvidas = _grupos(
        abertas,
        lambda c: _item(
            c,
            _quantidade(c, _dias_texto(c, hoje) + (" · EM ATRASO" if c.atrasada else "")),
            [_retirada(c), _local_texto(c)],
        ),
        lambda dela: (-sum(1 for c in dela if c.atrasada), -max(c.dias for c in dela), _norm(dela[0].colaborador)),
        lambda c: (-c.dias, _norm(c.descricao)),
    )
    devolvidas = _grupos(
        voltaram,
        lambda c: _item(
            c,
            _quantidade(c, f"DEVOLVIDA ÀS {_quando_fechou(c):%H:%M}"),
            [_retirada(c), _local_texto(c), "REPARO" if c.situacao == "reparo" else ""],
        ),
        lambda dela: (_norm(dela[0].colaborador),),
        lambda c: (_quando_fechou(c) or datetime.min, _norm(c.descricao)),
    )
    secoes = []
    if nao_devolvidas:
        secoes.append({"titulo": "NÃO DEVOLVIDAS", "cor": "atraso", "grupos": nao_devolvidas})
    if devolvidas:
        secoes.append({"titulo": "DEVOLVIDAS HOJE", "cor": "devolucao", "grupos": devolvidas})
    # 22/12/2026, "aplique a mesma coisa na imagem das ferramentas de custódia diária": o cartão padrão da retirada e da
    # devolução (cartao_padrao.desenhar_secoes), com avatares, fotos, NFs, chave e o valor de cada ferramenta.
    return {
        "tipo": "lista",
        "padrao": True,
        "titulo": "CUSTÓDIA DIÁRIA",
        "cor": "ferramenta",
        "secoes": secoes,
        "quando": f"{agora:%d/%m/%Y} ÀS {agora:%H:%M}",
        "registrado_por": registrado_por or "",
    }


# Largura da tabela da ficha. 1560 → 2040 depois de ver as amostras: o código de barras de 13 dígitos, a data da
# retirada e o motivo da perda saíam cortados com "…", e são justamente o que a ficha precisa provar.
LARGURA_FICHA = 2040


def dados_imagem_ficha(
    colaborador: Colaborador, *, raiz_static: Path, setor: str = "", cargo: str = "",
    foto_colaborador: str | None = None, empresa: list[str] | None = None, registrado_por: str | None = None,
) -> dict[str, Any]:
    """Ficha do colaborador em imagem (16/12/2026, pedido do usuário no "Ver ficha" do painel de custódia): "um botão
    de gerar a imagem do relatório da ficha de todos os materiais que o colaborador está pendente á devolver. e os
    que ele perdeu e quebrou sobre posse".

    Uma tabela só, com a miniatura de cada ferramenta: primeiro o que ele tem a devolver (atrasadas na frente), depois
    o que perdeu e quebrou. A coluna SITUAÇÃO separa as duas partes, e as caixas de cima contam cada uma. Sem valores,
    como a lista de custódia em imagem — a ficha vai para o colaborador, não para a diretoria.

    Desenhada por `relatorio_retiradas.desenhar`, o mesmo motor das imagens de retirada.
    """
    # Atrasadas na frente, depois as diárias (mais antigas primeiro) e por último as permanentes, que ele não
    # precisa devolver hoje.
    pendentes = sorted(
        colaborador.em_posse,
        key=lambda c: (not c.atrasada, c.tipo == "permanente", -c.dias, _norm(c.descricao)),
    )
    perdas = sorted(
        (c for c in colaborador.custodias if c.situacao in ("perdida", "quebrada")),
        key=lambda c: (c.desfecho_em or datetime.min), reverse=True,
    )

    def _situacao(c: Custodia) -> str:
        if not c.em_posse:
            return c.situacao_label
        if c.tipo == "permanente":
            return "PERMANENTE"
        return "ATRASADA" if c.atrasada else "A DEVOLVER"

    def _onde(c: Custodia) -> str:
        """Pendente: onde está. Perda e quebra: quando foi e por quê (o local só entra sem motivo escrito)."""
        if c.em_posse:
            return c.local or "—"
        partes = (_data(c.desfecho_em), c.motivo or c.local)
        return " · ".join(parte for parte in partes if parte and parte != "—") or "—"

    linhas = [
        [
            str(_caminho_da_foto(c.foto_path, raiz_static) or ""),
            c.descricao or c.codigo,
            c.codigo,
            _qtd(c.quantidade),
            _situacao(c),
            _data(c.retirada_em),
            str(c.dias),
            _onde(c),
        ]
        for c in (*pendentes, *perdas)
    ]

    perdidas = sum(1 for c in perdas if c.situacao == "perdida")
    etiquetas = [f"MATRÍCULA {colaborador.matricula}", setor, cargo]
    if colaborador.ex_funcionario:
        etiquetas.append("EX-FUNCIONÁRIO")

    return {
        "titulo": "Ficha de ferramentas",
        "assunto": colaborador.nome,
        "empresa": list(empresa or []),
        "etiquetas": [etiqueta for etiqueta in etiquetas if str(etiqueta or "").strip()],
        "foto": str(_caminho_da_foto(foto_colaborador, raiz_static) or "") or None,
        "resumo": [
            ("A devolver", str(len(pendentes))),
            ("Atrasadas", str(sum(1 for c in pendentes if c.atrasada))),
            ("Perdidas", str(perdidas)),
            ("Quebradas", str(len(perdas) - perdidas)),
        ],
        "largura": LARGURA_FICHA,
        "colunas": [
            {"titulo": "", "peso": 2, "foto": True},
            {"titulo": "Ferramenta", "peso": 8, "destaque": True},
            {"titulo": "Código", "peso": 4},
            {"titulo": "Qtd", "peso": 1},
            {"titulo": "Situação", "peso": 3, "destaque": True},
            {"titulo": "Retirada", "peso": 3},
            {"titulo": "Dias", "peso": 1},
            {"titulo": "Local / motivo", "peso": 8},
        ],
        "linhas": linhas,
        "quando": TimeService.now_local().strftime("%d/%m/%Y às %H:%M"),
        "registrado_por": registrado_por or "",
    }


def opcoes_de_colaborador(custodias: list[Custodia]) -> list[dict[str, Any]]:
    """Quem já retirou ferramenta, para o filtro (ex-funcionário no fim)."""
    vistos: dict[str, dict[str, Any]] = {}
    for c in custodias:
        vistos.setdefault(c.matricula, {"matricula": c.matricula, "nome": c.colaborador, "ex": c.ex_funcionario})
    return sorted(vistos.values(), key=lambda o: (o["ex"], _norm(o["nome"])))


# ---------------------------------------------------------------- PDF


def _data(dt: datetime | None, formato: str = "%d/%m/%Y") -> str:
    return TimeService.format_local(dt, formato) if dt else "—"


def _qtd(valor: float) -> str:
    valor = float(valor or 0.0)
    texto = f"{valor:,.3f}".rstrip("0").rstrip(".") if valor % 1 else f"{int(valor):,}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _caminho_da_foto(foto_path: str | None, raiz_static: Path) -> Path | None:
    foto = str(foto_path or "").strip().lstrip("/")
    if foto.lower().startswith("static/"):
        foto = foto[len("static/"):]
    if not foto:
        return None
    caminho = (raiz_static / foto).resolve()
    try:
        caminho.relative_to(raiz_static.resolve())
    except ValueError:
        return None
    return caminho if caminho.is_file() else None


def gerar_pdf(
    painel: dict[str, Any], *, raiz_static: Path, gerado_por: str | None = None, filtro: str = "",
    colaborador: dict[str, Any] | None = None,
) -> bytes:
    """PDF da aba (coletivo) ou de um colaborador (individual, com `colaborador`): cartões de KPI, pizzas das mais
    usadas e das mais perdidas, mais e menos usadas com a parte de cada uma, uso por ferramenta, perdas e quebras,
    atrasos na diária, valores por mês e as listas com foto. A foto vai reduzida (uma vez por ferramenta)."""
    from PIL import Image as PILImage, ImageOps
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from ..utils.report_branding import get_company_header_html

    periodo = f"{painel['inicio']:%d/%m/%Y} a {painel['fim']:%d/%m/%Y}"
    individual = colaborador is not None
    titulo = f"RELATÓRIO DE CUSTÓDIA DE FERRAMENTAS · {periodo}"
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=0.8 * cm, rightMargin=0.8 * cm, topMargin=0.8 * cm,
        bottomMargin=0.8 * cm, title=titulo + (f" · {colaborador.get('nome')}" if individual else ""), author="GALINT",
    )
    estilos = getSampleStyleSheet()
    corpo = ParagraphStyle("corpo", parent=estilos["BodyText"], fontSize=7.5, leading=9)
    titulo_estilo = ParagraphStyle("titulo", parent=estilos["Title"], fontSize=15, spaceAfter=2)
    # keepWithNext: o título não fica sozinho no pé da página, longe da tabela dele.
    secao = ParagraphStyle("secao", parent=estilos["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=4, keepWithNext=1)
    centro = ParagraphStyle("centro", parent=estilos["Normal"], alignment=1, fontSize=8)
    normal = ParagraphStyle("normal", parent=estilos["Normal"], fontSize=9, leading=11)
    rotulo_kpi = ParagraphStyle("rotulo_kpi", parent=corpo, fontSize=6.5, leading=8, textColor=colors.HexColor("#6b7280"))
    numero_kpi = ParagraphStyle("numero_kpi", parent=corpo, fontSize=15, leading=17, fontName="Helvetica-Bold")
    detalhe_kpi = ParagraphStyle("detalhe_kpi", parent=corpo, fontSize=7.5, leading=9, textColor=colors.HexColor("#374151"))
    titulo_bloco = ParagraphStyle("titulo_bloco", parent=corpo, fontSize=8.5, leading=10, fontName="Helvetica-Bold")
    moeda = lambda v: format_currency_br(v, "—")  # noqa: E731
    largura_util = landscape(A4)[0] - 1.6 * cm
    lado_foto = 1.0 * cm
    fotos: dict[str, Any] = {}

    def _foto_de(codigo: str, foto_path: str | None) -> Any:
        if codigo not in fotos:
            fotos[codigo] = None
            caminho = _caminho_da_foto(foto_path, raiz_static)
            if caminho is not None:
                try:
                    with PILImage.open(caminho) as original:
                        miniatura = ImageOps.exif_transpose(original).convert("RGB")
                    miniatura.thumbnail((110, 110))
                    saida = BytesIO()
                    miniatura.save(saida, format="JPEG", quality=72)
                    fotos[codigo] = (saida.getvalue(), miniatura.width, miniatura.height)
                except Exception:  # noqa: BLE001 - foto ilegível: a célula fica vazia
                    fotos[codigo] = None
        dados = fotos[codigo]
        if dados is None:
            return ""
        jpeg, largura, altura = dados
        escala = lado_foto / max(largura, altura)
        # Cada célula lê os mesmos bytes; o reportlab grava a imagem uma vez só no arquivo (mesmo conteúdo).
        return Image(BytesIO(jpeg), width=largura * escala, height=altura * escala)

    def _foto(c: Custodia) -> Any:
        return _foto_de(c.codigo, c.foto_path)

    def _valor(c: Custodia) -> str:
        return (moeda(c.valor_total) + ("*" if c.estimado else "")) if c.valor_total is not None else "—"

    def _nome(c: Custodia) -> Paragraph:
        nome = escape(c.colaborador)
        if c.ex_funcionario:
            return Paragraph(f'<font color="#dc2626"><b>X {nome}</b></font><br/><font color="#dc2626" size="6">Ex-funcionário</font>', corpo)
        return Paragraph(nome, corpo)

    def _rotulo_ferramenta(descricao: str, codigo: str, marca: str, extra: str = "") -> Paragraph:
        detalhe = " · ".join(p for p in (codigo, marca if marca and marca != "N/D" else "") if p)
        return Paragraph(f"<b>{escape(descricao)}</b><br/><font size='6.5' color='#4b5563'>{escape(detalhe)}{extra}</font>", corpo)

    def _ferramenta(c: Custodia) -> Paragraph:
        quantidade = f" · {_qtd(c.quantidade)} un" if float(c.quantidade or 0) != 1 else ""
        return _rotulo_ferramenta(c.descricao, c.codigo, c.marca, quantidade)

    def _uso(u: UsoFerramenta) -> Paragraph:
        return _rotulo_ferramenta(u.descricao, u.codigo, u.marca)

    def _pct(valor: float) -> str:
        return f"{valor:.1f}%".replace(".", ",")

    def _tabela(cabecalho: list[str], linhas: list[list[Any]], larguras: list[float], cor: str, total: list[Any] | None = None,
                alinhar_direita_desde: int = -1, cheia: bool = True) -> Table:
        dados = [cabecalho, *linhas] + ([total] if total else [])
        # Todas as tabelas na largura da página (as colunas crescem na mesma proporção).
        fator = max(1.0, largura_util / (sum(larguras) * cm)) if cheia else 1.0
        tabela = Table(dados, colWidths=[l * cm * fator for l in larguras], repeatRows=1)
        estilo = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(cor)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1 if not total else -2), [colors.white, colors.HexColor("#f5f6f8")]),
            ("ALIGN", (alinhar_direita_desde, 0), (-1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]
        if total:
            estilo += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f3f4f6"))]
        tabela.setStyle(TableStyle(estilo))
        return tabela

    t = painel["totais"]
    uso = painel.get("uso") or estatisticas([])
    historia: list[Any] = [
        Paragraph(titulo, titulo_estilo),
        Paragraph(get_company_header_html(), centro),
        Spacer(1, 0.2 * cm),
        Paragraph(
            f"Gerado em {TimeService.now_local().strftime('%d/%m/%Y %H:%M')}"
            + (f" por {escape(gerado_por)}" if gerado_por else "")
            + (f" · {escape(filtro)}" if filtro else " · todos os colaboradores"),
            normal,
        ),
        Spacer(1, 0.25 * cm),
    ]

    # ---------- quem é (só no individual)
    if individual:
        nome = escape(str(colaborador.get("nome") or colaborador.get("matricula") or ""))
        if colaborador.get("ex"):
            nome = f'<font color="#dc2626">X {nome}</font> <font color="#dc2626" size="8">Ex-funcionário</font>'
        dados_pessoa = " · ".join(
            escape(str(v)) for v in (colaborador.get("matricula"), colaborador.get("cargo"), colaborador.get("setor"))
            if v and v != "N/D"
        )
        foto_pessoa: Any = ""
        caminho = _caminho_da_foto(colaborador.get("foto_path"), raiz_static)
        if caminho is not None:
            try:
                with PILImage.open(caminho) as original:
                    retrato = ImageOps.exif_transpose(original).convert("RGB")
                retrato.thumbnail((160, 160))
                arquivo = BytesIO()
                retrato.save(arquivo, format="JPEG", quality=78)
                escala = 1.6 * cm / max(retrato.width, retrato.height)
                foto_pessoa = Image(BytesIO(arquivo.getvalue()), width=retrato.width * escala, height=retrato.height * escala)
            except Exception:  # noqa: BLE001 - sem retrato, segue sem
                foto_pessoa = ""
        texto_pessoa = [Paragraph(f"<b>{nome}</b>", ParagraphStyle("pessoa", parent=normal, fontSize=13, leading=16)),
                        Paragraph(dados_pessoa, normal)]
        pessoa = (
            Table([[foto_pessoa, texto_pessoa]], colWidths=[1.9 * cm, largura_util - 1.9 * cm]) if foto_pessoa
            else Table([[texto_pessoa]], colWidths=[largura_util])
        )
        pessoa.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (0, 0), 0)]))
        historia += [pessoa, Spacer(1, 0.2 * cm)]

    # ---------- cartões de KPI
    cartoes = [
        ("Retiradas no período", str(t["retiradas"]["qtd"]), moeda(t["retiradas"]["valor"]), "#374151"),
        ("Custódia diária", str(t["diarias"]["qtd"]), moeda(t["diarias"]["valor"]), "#d97706"),
        ("Atrasadas (+30 dias)", str(t["atrasadas"]), "na diária, em posse", "#dc2626"),
        ("Permanentes", str(t["permanentes"]["qtd"]), moeda(t["permanentes"]["valor"]), "#1e3a8a"),
        ("Devoluções", str(t["devolvidas"]["qtd"]), moeda(t["devolvidas"]["valor"]), "#059669"),
        ("Perdidas", str(t["perdidas"]["qtd"]), moeda(t["perdidas"]["valor"]), "#dc2626"),
        ("Quebradas", str(t["quebradas"]["qtd"]), moeda(t["quebradas"]["valor"]), "#ea580c"),
    ]
    largura_cartao = largura_util / len(cartoes)
    linha_cartoes = [
        [Paragraph(escape(rotulo.upper()), rotulo_kpi), Paragraph(numero, numero_kpi), Paragraph(escape(detalhe), detalhe_kpi)]
        for rotulo, numero, detalhe, _ in cartoes
    ]
    tabela_cartoes = Table([linha_cartoes], colWidths=[largura_cartao] * len(cartoes))
    estilo_cartoes = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f9fafb")),
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for i, (_, _, _, cor) in enumerate(cartoes):
        estilo_cartoes.append(("LINEABOVE", (i, 0), (i, 0), 2.5, colors.HexColor(cor)))
    tabela_cartoes.setStyle(TableStyle(estilo_cartoes))
    historia.append(tabela_cartoes)

    # ---------- pizzas
    def _pizza(lista: list[dict[str, Any]], rotulo: str, vazio: str, largura: float, unidade: str) -> list[Any]:
        cabeca = Paragraph(escape(rotulo), titulo_bloco)
        if not lista:
            return [cabeca, Spacer(1, 0.3 * cm), Paragraph(escape(vazio), corpo)]
        lado = 3.4 * cm if largura > 11 * cm else 2.8 * cm
        desenho = Drawing(lado, lado)
        pizza = Pie()
        pizza.x = pizza.y = 2
        pizza.width = pizza.height = lado - 4
        pizza.data = [float(f["valor"]) for f in lista]
        pizza.labels = None
        pizza.innerRadiusFraction = 0.58
        pizza.startAngle = 90
        pizza.direction = "clockwise"
        pizza.slices.strokeColor = colors.white
        pizza.slices.strokeWidth = 1.2
        for i, f in enumerate(lista):
            pizza.slices[i].fillColor = colors.HexColor(f["cor"])
        desenho.add(pizza)
        total = sum(float(f["valor"]) for f in lista)
        desenho.add(String(lado / 2, lado / 2 - 1, _qtd(total), textAnchor="middle", fontName="Helvetica-Bold",
                           fontSize=12, fillColor=colors.HexColor("#111827")))
        desenho.add(String(lado / 2, lado / 2 - 10, unidade, textAnchor="middle", fontName="Helvetica",
                           fontSize=6.5, fillColor=colors.HexColor("#6b7280")))
        largura_legenda = largura - lado - 0.5 * cm
        largura_nome = largura_legenda - 2.2 * cm
        # O nome cabe numa linha (Helvetica 7: ~0,13 cm por letra); o resto vira "…".
        letras = max(8, int(largura_nome / (0.13 * cm)))

        def _curto(texto: str) -> str:
            return texto if len(texto) <= letras else texto[: letras - 1].rstrip() + "…"

        legenda = Table(
            [["", _curto(str(f["rotulo"])), _qtd(float(f["valor"])), f"{f['pct_txt']}%"] for f in lista],
            colWidths=[0.3 * cm, largura_nome, 0.8 * cm, 1.1 * cm],
        )
        estilo_legenda = [
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ("LINEBELOW", (1, 0), (-1, -2), 0.25, colors.HexColor("#e5e7eb")),
        ]
        for i, f in enumerate(lista):
            estilo_legenda.append(("BACKGROUND", (0, i), (0, i), colors.HexColor(f["cor"])))
        legenda.setStyle(TableStyle(estilo_legenda))
        bloco = Table([[desenho, legenda]], colWidths=[lado + 0.3 * cm, largura_legenda + 0.2 * cm])
        bloco.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        return [cabeca, Spacer(1, 0.1 * cm), bloco]

    pizzas = [
        (uso["pizza_uso"], "Ferramentas mais usadas (retiradas)", "Nenhuma retirada no período.", "retiradas"),
        (uso["pizza_perdas"], "Ferramentas mais perdidas e quebradas", "Nenhuma perda ou quebra no período.", "perdas"),
    ]
    if not individual:
        pizzas.append((uso["pizza_perdas_colaborador"], "Quem mais perde e quebra", "Nenhuma perda ou quebra no período.", "perdas"))
    largura_pizza = largura_util / len(pizzas)
    linha_pizzas = Table(
        [[_pizza(lista, rotulo, vazio, largura_pizza - 0.4 * cm, unidade) for lista, rotulo, vazio, unidade in pizzas]],
        colWidths=[largura_pizza] * len(pizzas),
    )
    linha_pizzas.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    historia += [Spacer(1, 0.25 * cm), linha_pizzas]

    # ---------- mais e menos usadas
    def _lista_uso(lista: list[UsoFerramenta], cor: str, vazio: str) -> Any:
        if not lista:
            return Paragraph(escape(vazio), corpo)
        linhas = [[_foto_de(u.codigo, u.foto_path), _uso(u), str(u.retiradas), _pct(u.percentual)] for u in lista]
        return _tabela(["Foto", "Ferramenta", "Retiradas", "% do uso"], linhas, [1.5, 8.0, 2.0, 2.0], cor, alinhar_direita_desde=2, cheia=False)

    total_retiradas = uso["total_retiradas"]
    lado_a_lado = Table(
        [[
            [Paragraph(f"Mais usadas · {total_retiradas} retiradas no período", secao),
             _lista_uso(uso["mais_usadas"], "#1f2937", "Nenhuma retirada no período.")],
            [Paragraph("Menos usadas", secao),
             _lista_uso(uso["menos_usadas"], "#4b5563", "Até 5 ferramentas usadas: todas estão nas mais usadas.")],
        ]],
        colWidths=[largura_util / 2] * 2,
    )
    lado_a_lado.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    historia.append(lado_a_lado)

    # ---------- uso por ferramenta (todas)
    historia.append(Paragraph(f"Movimento por ferramenta · {len(uso['ferramentas'])}", secao))
    if uso["ferramentas"]:
        linhas_uso = []
        for u in uso["ferramentas"]:
            unitario = (moeda(u.valor_unitario) + ("*" if u.estimado else "")) if u.valor_unitario is not None else "—"
            linhas_uso.append([
                _foto_de(u.codigo, u.foto_path), _uso(u), str(u.retiradas), _pct(u.percentual), str(u.devolvidas),
                str(u.em_posse), str(u.perdidas), str(u.quebradas), str(u.atrasos), unitario,
                moeda(u.valor_perdido) if u.valor_perdido else "—",
            ])
        historia.append(_tabela(
            ["Foto", "Ferramenta", "Retiradas", "% do uso", "Devolvidas", "Em posse", "Perdidas", "Quebradas",
             "Atrasos diária", "Valor unit.", "Valor perdido"],
            linhas_uso, [1.5, 7.6, 1.9, 1.8, 2.0, 1.8, 1.8, 1.9, 2.2, 2.4, 2.6], "#1f2937", alinhar_direita_desde=2,
        ))
    else:
        historia.append(Paragraph("Nenhuma ferramenta no período.", normal))

    # ---------- perdidas e quebradas por ferramenta
    perdidas_uso = uso["perdidas"]
    total_perdas = sum(u.perdas for u in perdidas_uso)
    historia.append(Paragraph(
        f"Perdidas e quebradas por ferramenta · {total_perdas} · {moeda(sum(u.valor_perdido for u in perdidas_uso))}", secao))
    if perdidas_uso:
        historia.append(_tabela(
            ["Foto", "Ferramenta", "Perdidas", "Quebradas", "Total", "% das perdas", "Retiradas", "Valor perdido"],
            [[_foto_de(u.codigo, u.foto_path), _uso(u), str(u.perdidas), str(u.quebradas), str(u.perdas),
              _pct(u.perdas / total_perdas * 100), str(u.retiradas), moeda(u.valor_perdido)] for u in perdidas_uso],
            [1.5, 10.0, 2.2, 2.2, 2.0, 2.6, 2.2, 3.0], "#9a3412", alinhar_direita_desde=2,
        ))
    else:
        historia.append(Paragraph("Nenhuma perda ou quebra no período.", normal))

    # ---------- as que mais ficam em atraso na diária
    atrasadas_uso = uso["atrasadas"]
    historia.append(Paragraph(f"Mais atrasadas na custódia diária (mais de {ATRASO_DIAS} dias) · {len(atrasadas_uso)}", secao))
    if atrasadas_uso:
        historia.append(_tabela(
            ["Foto", "Ferramenta", "Vezes em atraso", "Atrasadas agora", "Maior prazo", "Média na diária", "Diárias no período"],
            [[_foto_de(u.codigo, u.foto_path), _uso(u), str(u.atrasos), str(u.atrasadas_agora), f"{u.maior_atraso} d",
              (f"{u.media_dias_diaria:.1f} d".replace(".", ",") if u.media_dias_diaria is not None else "—"), str(u.diarias)]
             for u in atrasadas_uso],
            [1.5, 10.6, 2.6, 2.6, 2.4, 2.6, 2.8], "#7f1d1d", alinhar_direita_desde=2,
        ))
    else:
        historia.append(Paragraph("Nenhuma diária passou do prazo no período.", normal))

    # ---------- valores por mês (o mês corrente vai até hoje)
    meses = painel["meses"]
    linhas_mes = [
        [
            m["rotulo"] + (" (até hoje)" if m["aberto"] else ""),
            f"{_qtd(m['retiradas_qtd'])} · {moeda(m['retiradas_valor'])}",
            f"{_qtd(m['devolvidas_qtd'])} · {moeda(m['devolvidas_valor'])}",
            f"{_qtd(m['perdas_qtd'])} · {moeda(m['perdas_valor'])}",
            f"{_qtd(m['posse_qtd'])} · {moeda(m['posse_valor'])}",
        ]
        for m in meses
    ]
    soma = lambda chave: sum(m[chave] for m in meses)  # noqa: E731
    total_mes = [
        "Total",
        f"{_qtd(soma('retiradas_qtd'))} · {moeda(soma('retiradas_valor'))}",
        f"{_qtd(soma('devolvidas_qtd'))} · {moeda(soma('devolvidas_valor'))}",
        f"{_qtd(soma('perdas_qtd'))} · {moeda(soma('perdas_valor'))}",
        "",
    ]
    tabela_meses = _tabela(["Mês", "Retiradas", "Devolvidas", "Perdas e quebras", "Em posse no fim do mês"], linhas_mes,
                           [4.0, 5.6, 5.6, 5.6, 5.6], "#1f2937", total_mes)
    titulo_meses = Paragraph("Valores por mês", secao)
    # Até um ano cabe junto do título; mais que isso pode quebrar a página.
    historia += [KeepTogether([titulo_meses, tabela_meses])] if len(linhas_mes) <= 12 else [titulo_meses, tabela_meses]

    def _secao_posse(rotulo: str, lista: list[Custodia], cor: str) -> None:
        historia.append(Paragraph(f"{rotulo} · {len(lista)} · {moeda(sum(c.valor_total or 0 for c in lista))}", secao))
        if not lista:
            historia.append(Paragraph("Nenhuma.", normal))
            return
        linhas = [
            [_foto(c), _ferramenta(c), _nome(c), Paragraph(escape(c.local or "—"), corpo), _data(c.retirada_em, "%d/%m/%Y %H:%M"),
             (f"{c.dias} d" + (" · ATRASADA" if c.atrasada else "")), _valor(c)]
            for c in lista
        ]
        historia.append(_tabela(["Foto", "Ferramenta", "Colaborador", "Local", "Retirada em", "Dias", "Valor"], linhas,
                                [1.6, 7.0, 5.0, 5.2, 2.9, 2.5, 2.4], cor))

    _secao_posse("Custódia diária (em posse)", painel["diarias"], "#7f1d1d")
    _secao_posse("Permanentes (em posse)", painel["permanentes"], "#1e3a8a")

    def _secao_fechadas(rotulo: str, lista: list[Custodia], cor: str, coluna: str, extra: str) -> None:
        historia.append(Paragraph(f"{rotulo} · {len(lista)} · {moeda(sum(c.valor_total or 0 for c in lista))}", secao))
        if not lista:
            historia.append(Paragraph("Nenhuma no período.", normal))
            return
        linhas = []
        for c in lista:
            if c.situacao in ("perdida", "quebrada"):
                motivo = _parse_loss_damage_description(c.desfecho_obs).get("motivo") if c.desfecho_obs else None
                complemento = c.situacao_label + (f" · {motivo}" if motivo else "")
            else:
                complemento = f"{c.dias} d" + (" · REPARO" if c.situacao == "reparo" else "")
            linhas.append([
                _foto(c), _ferramenta(c), _nome(c), Paragraph(escape(c.local or "—"), corpo),
                _data(c.retirada_em, "%d/%m/%Y %H:%M"), _data(_quando_fechou(c), "%d/%m/%Y %H:%M"),
                Paragraph(escape(complemento), corpo), _valor(c),
            ])
        historia.append(_tabela(["Foto", "Ferramenta", "Colaborador", "Local", "Retirada", coluna, extra, "Valor"], linhas,
                                [1.6, 6.2, 4.4, 4.2, 2.6, 2.6, 2.6, 2.4], cor))

    _secao_fechadas("Devoluções no período", painel["devolucoes"], "#065f46", "Devolução", "Dias")
    _secao_fechadas("Perdas e quebras no período", painel["perdas"], "#9a3412", "Data", "Motivo")

    if not individual:
        colaboradores = painel["colaboradores"]
        linhas_col = []
        for col in colaboradores:
            nome = escape(col.nome)
            celula = (
                Paragraph(f'<font color="#dc2626"><b>X {nome}</b></font> <font color="#dc2626" size="6">Ex-funcionário</font>', corpo)
                if col.ex_funcionario else Paragraph(f"<b>{nome}</b> <font size='6.5' color='#4b5563'>{escape(col.matricula)}</font>", corpo)
            )
            linhas_col.append([
                celula, str(col.retiradas), str(col.devolvidas), f"{col.diarias} · {col.permanentes}",
                str(col.atrasadas), str(col.perdidas), str(col.quebradas), moeda(col.valor_em_posse), moeda(col.valor_perdido),
            ])
        historia += [
            Paragraph(f"Por colaborador · {len(colaboradores)}", secao),
            _tabela(["Colaborador", "Retiradas", "Devolvidas", "Em posse (diária/perm.)", "Atrasadas", "Perdidas", "Quebradas",
                     "Valor em posse", "Valor perdido"], linhas_col, [7.4, 2.0, 2.0, 3.6, 2.0, 1.9, 2.0, 3.3, 3.3], "#1f2937")
            if linhas_col else Paragraph("Nenhum colaborador no período.", normal),
        ]
    if t["sem_valor"]:
        historia.append(Paragraph(f"{t['sem_valor']} retiradas de ferramenta sem preço no cadastro (valor —). "
                                  "* preço de reposição (pesquisa de mercado), sem NF de compra.", corpo))
    else:
        historia.append(Paragraph("* preço de reposição (pesquisa de mercado), sem NF de compra.", corpo))
    doc.build(historia)
    return buffer.getvalue()
