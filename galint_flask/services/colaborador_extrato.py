"""Extrato do colaborador com valores e o PDF dele (02/12/2026).

Pedido do usuário: "antes da exclusão total será gerado um pdf, completo de tudo que tirou devolveu. detalhamentos de
cada movimento dos mesmos, e monetizando cada passo deles no pdf."

De onde vem cada movimento:
- saídas (`saidas`): material e ferramenta;
- retirada pelo módulo de Ferramentas (`retiradas_ferramentas`): metade delas tem uma saída gravada junto (673 de 1.339
  em 02/12/2026), então só entra a retirada sem saída do mesmo item em até 5 minutos;
- eventos (`inventario_eventos`): devolução de ferramenta e de material, quebra/perda, reparo e ajuste;
- devolução pelo módulo de Ferramentas: grava só a data na retirada, sem evento; entra quando não há devolução do
  mesmo item em até 5 minutos.

Valor de cada passo: preço unitário do item na ordem usada pela página de Ferramentas (compra da NF na unidade base,
compra, reposição na unidade base, reposição) × quantidade.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape
from io import BytesIO
from typing import Any

from sqlalchemy import or_

from ..extensions import db
from ..models import InventarioEvento, Item, RetiradaFerramenta, Saida, Usuario
from ..utils.formatters import format_currency_br
from ..utils.time_service import TimeService

MESMO_MOVIMENTO = timedelta(minutes=5)

PRECOS = (
    ("preco_compra_unitario_base", "NF/compra"),
    ("preco_compra_unitario", "NF/compra"),
    ("preco_reposicao_unitario_base", "Reposição"),
    ("preco_reposicao_unitario", "Reposição"),
)

# tipo do evento -> (rótulo, sentido). Sentido: saida, devolucao, perda, reparo, ajuste.
EVENTOS = {
    "devolucao_ferramenta": ("Devolução de ferramenta", "devolucao"),
    "devolucao_ferramenta_cancelada": ("Devolução cancelada", "ajuste"),
    "devolucao_material": ("Devolução de material", "devolucao"),
    "quebra_ferramenta": ("Quebra ou perda", "perda"),
    "reparo_ferramenta": ("Enviada para reparo", "reparo"),
}


@dataclass
class Movimento:
    data: datetime
    tipo: str
    sentido: str
    codigo: str
    descricao: str
    quantidade: float
    unidade: str
    local: str = ""
    observacao: str = ""
    valor_unitario: float | None = None
    valor_total: float | None = None
    fonte_valor: str = "Sem valor"
    colaborador: str = ""
    ex_funcionario: bool = False

    @property
    def quantidade_txt(self) -> str:
        return f"{_qtd(self.quantidade)} {self.unidade}".strip()

    @property
    def estimado(self) -> bool:
        """Preço de reposição (pesquisa de mercado), não o da NF. Em 02/12/2026 a abraçadeira de nylon tinha o preço do
        pacote de 100 como se fosse de 1 unidade (R$ 30,98): o valor sai marcado com * para não passar por exato."""
        return self.fonte_valor == "Reposição"


@dataclass
class Extrato:
    matricula: str
    nome: str
    cargo: str
    setor: str
    movimentos: list[Movimento] = field(default_factory=list)
    ex_funcionario: bool = False

    def _soma(self, sentido: str) -> float:
        return round(sum(m.valor_total or 0.0 for m in self.movimentos if m.sentido == sentido), 2)

    def _conta(self, sentido: str) -> int:
        return sum(1 for m in self.movimentos if m.sentido == sentido)

    @property
    def totais(self) -> dict[str, Any]:
        retirado, devolvido, perdas = self._soma("saida"), self._soma("devolucao"), self._soma("perda")
        return {
            "retiradas": self._conta("saida"),
            "devolucoes": self._conta("devolucao"),
            "perdas": self._conta("perda"),
            "reparos": self._conta("reparo"),
            "ajustes": self._conta("ajuste"),
            "valor_retirado": retirado,
            "valor_devolvido": devolvido,
            "valor_perdas": perdas,
            # O que saiu com a pessoa e não voltou (consumo de material e ferramenta não devolvida).
            "valor_liquido": round(retirado - devolvido, 2),
            "sem_valor": sum(1 for m in self.movimentos if m.valor_unitario is None and m.sentido != "reparo"),
            "estimados": sum(1 for m in self.movimentos if m.estimado and m.valor_total is not None),
        }


def valor_unitario(item: Item | None) -> tuple[float | None, str]:
    if item is None:
        return None, "Sem valor"
    for atributo, fonte in PRECOS:
        try:
            valor = float(getattr(item, atributo, None) or 0.0)
        except (TypeError, ValueError):
            valor = 0.0
        if valor > 0:
            return valor, fonte
    return None, "Sem valor"


def _e_ferramenta(item: Item | None) -> bool:
    return "ferrament" in str(getattr(item, "categoria", "") or "").lower()


def _movimento(data, tipo, sentido, item: Item | None, codigo, quantidade, local="", observacao="") -> Movimento:
    unitario, fonte = valor_unitario(item)
    quantidade = float(quantidade or 0.0)
    total = None
    if unitario is not None and sentido != "reparo":
        total = round(unitario * abs(quantidade), 2)
    return Movimento(
        data=data,
        tipo=tipo,
        sentido=sentido,
        codigo=str(codigo or getattr(item, "codigo_item", "") or "—"),
        descricao=str(getattr(item, "descricao", "") or "Item removido"),
        quantidade=quantidade,
        unidade=str(getattr(item, "unidade", "") or ""),
        local=str(local or ""),
        observacao=str(observacao or ""),
        valor_unitario=unitario,
        valor_total=total,
        fonte_valor=fonte,
    )


def _perto(lista: list[tuple[str, datetime]], codigo: str, quando: datetime | None) -> bool:
    if quando is None:
        return False
    return any(c == codigo and d is not None and abs(d - quando) <= MESMO_MOVIMENTO for c, d in lista)


def montar_extrato(matricula: str) -> Extrato | None:
    usuario = db.session.get(Usuario, matricula)
    if usuario is None:
        return None
    extrato = Extrato(
        matricula=usuario.matricula,
        nome=usuario.nome or usuario.matricula,
        cargo=usuario.cargo or "",
        setor=usuario.setor or "",
        ex_funcionario=bool(usuario.excluido),
    )
    movimentos = extrato.movimentos

    saidas = (
        db.session.query(Saida, Item)
        .outerjoin(Item, Item.codigo_item == Saida.codigo_item)
        .filter(Saida.matricula == matricula)
        .all()
    )
    saidas_de_ferramenta: list[tuple[str, datetime]] = []
    # Quantidade na unidade base, a do preço (22/12/2026): 1 ROLO de fita digitado como "1" vale 20 M.
    from .legacy_stock_normalizer import quantidades_base_das_saidas

    em_base = quantidades_base_das_saidas([saida for saida, _item in saidas])
    for saida, item in saidas:
        ferramenta = _e_ferramenta(item)
        if ferramenta:
            saidas_de_ferramenta.append((saida.codigo_item, saida.data_saida))
        movimentos.append(_movimento(
            saida.data_saida,
            "Retirada de ferramenta" if ferramenta else "Saída de material",
            "saida", item, saida.codigo_item, em_base.get(int(saida.id_saida or 0), saida.quantidade),
            saida.local_servico, saida.observacao,
        ))

    eventos = (
        db.session.query(InventarioEvento, Item)
        .outerjoin(Item, Item.codigo_item == InventarioEvento.codigo_item)
        .filter(InventarioEvento.matricula == matricula)
        .all()
    )
    devolucoes: list[tuple[str, datetime]] = []
    for evento, item in eventos:
        tipo = str(evento.tipo or "")
        if tipo in EVENTOS:
            rotulo, sentido = EVENTOS[tipo]
        elif tipo.startswith("ajuste"):
            rotulo, sentido = "Ajuste de estoque", "ajuste"
        else:
            rotulo, sentido = tipo.replace("_", " ").capitalize() or "Evento", "ajuste"
        if sentido == "devolucao":
            devolucoes.append((evento.codigo_item, evento.data_evento))
        movimentos.append(_movimento(
            evento.data_evento, rotulo, sentido, item, evento.codigo_item, evento.quantidade, "", evento.descricao,
        ))

    retiradas = (
        db.session.query(RetiradaFerramenta, Item)
        .outerjoin(Item, Item.codigo_item == RetiradaFerramenta.codigo_item)
        .filter(RetiradaFerramenta.matricula == matricula)
        .all()
    )
    for retirada, item in retiradas:
        if not _perto(saidas_de_ferramenta, retirada.codigo_item, retirada.data_retirada):
            movimentos.append(_movimento(
                retirada.data_retirada, "Retirada de ferramenta", "saida", item, retirada.codigo_item,
                retirada.quantidade, retirada.local_servico, retirada.observacao,
            ))
        if (
            retirada.status == "devolvida"
            and retirada.data_devolucao is not None
            and not _perto(devolucoes, retirada.codigo_item, retirada.data_devolucao)
        ):
            movimentos.append(_movimento(
                retirada.data_devolucao, "Devolução de ferramenta", "devolucao", item, retirada.codigo_item,
                retirada.quantidade, retirada.local_servico, retirada.observacao_devolucao,
            ))

    movimentos.sort(key=lambda m: (m.data or datetime.min))
    return extrato


def montar_extrato_geral(inicio: date, fim: date) -> Extrato:
    """Consolida os movimentos de todos os colaboradores no período selecionado."""
    extrato = Extrato(matricula="", nome="Todos os colaboradores", cargo="", setor="")
    inicio_dt = datetime.combine(inicio, datetime.min.time())
    fim_exclusivo = datetime.combine(fim + timedelta(days=1), datetime.min.time())
    matriculas = {
        matricula
        for consulta in (
            db.session.query(Saida.matricula).filter(
                Saida.data_saida >= inicio_dt, Saida.data_saida < fim_exclusivo
            ),
            db.session.query(InventarioEvento.matricula).filter(
                InventarioEvento.data_evento >= inicio_dt, InventarioEvento.data_evento < fim_exclusivo
            ),
            db.session.query(RetiradaFerramenta.matricula).filter(or_(
                (RetiradaFerramenta.data_retirada >= inicio_dt) & (RetiradaFerramenta.data_retirada < fim_exclusivo),
                (RetiradaFerramenta.data_devolucao >= inicio_dt) & (RetiradaFerramenta.data_devolucao < fim_exclusivo),
            )),
        )
        for (matricula,) in consulta.distinct().all()
        if matricula
    }
    usuarios = (
        Usuario.query.filter(Usuario.matricula.in_(matriculas))
        .order_by(Usuario.nome, Usuario.matricula)
        .all()
    ) if matriculas else []

    for usuario in usuarios:
        individual = montar_extrato(usuario.matricula)
        if individual is None:
            continue
        identificacao = f"{usuario.nome or usuario.matricula} ({usuario.matricula})"
        for movimento in individual.movimentos:
            if movimento.data and inicio_dt <= movimento.data < fim_exclusivo:
                movimento.colaborador = identificacao
                movimento.ex_funcionario = bool(usuario.excluido)
                extrato.movimentos.append(movimento)

    extrato.movimentos.sort(key=lambda movimento: (movimento.data or datetime.min, movimento.colaborador))
    return extrato


def _qtd(valor: float) -> str:
    valor = float(valor or 0.0)
    texto = f"{valor:,.3f}".rstrip("0").rstrip(".") if valor % 1 else f"{int(valor):,}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def gerar_pdf(
    extrato: Extrato,
    *,
    titulo: str = "EXTRATO DO COLABORADOR",
    gerado_por: str | None = None,
    mostrar_colaborador: bool = False,
    pendencias_abertas: list[dict[str, Any]] | None = None,
) -> bytes:
    """PDF completo: totais em R$ e cada movimento com valor unitário e total."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from ..utils.report_branding import get_company_header_html

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=0.8 * cm, rightMargin=0.8 * cm, topMargin=0.8 * cm,
        bottomMargin=0.8 * cm, title=f"{titulo} - {extrato.nome}", author="GALINT",
    )
    estilos = getSampleStyleSheet()
    corpo = ParagraphStyle("corpo", parent=estilos["BodyText"], fontSize=7.5, leading=9)
    titulo_estilo = ParagraphStyle("titulo", parent=estilos["Title"], fontSize=15, spaceAfter=2)
    centro = ParagraphStyle("centro", parent=estilos["Normal"], alignment=1, fontSize=8)
    normal = ParagraphStyle("normal", parent=estilos["Normal"], fontSize=9, leading=11)
    t = extrato.totais
    moeda = lambda v: format_currency_br(v, "—")  # noqa: E731

    historia: list[Any] = [
        Paragraph(titulo, titulo_estilo),
        Paragraph(get_company_header_html(), centro),
        Spacer(1, 0.25 * cm),
        Paragraph(
            "<b>Todos os colaboradores</b>" if mostrar_colaborador else
            (
                f'<font color="#dc2626"><b>X {escape(extrato.nome)}</b></font>'
                '<br/><font color="#dc2626" size="7">Ex-funcionário</font>'
                if extrato.ex_funcionario else f"<b>{escape(extrato.nome)}</b>"
            )
            + (f" · matrícula {escape(extrato.matricula)}" if extrato.matricula else "")
            + (f" · {escape(extrato.cargo)}" if extrato.cargo else "")
            + (f" · {escape(extrato.setor)}" if extrato.setor else ""),
            normal,
        ),
        Paragraph(
            f"Gerado em {TimeService.now_local().strftime('%d/%m/%Y %H:%M')}"
            + (f" por {escape(gerado_por)}" if gerado_por else "")
            + f" · {len(extrato.movimentos)} movimentos",
            normal,
        ),
        Spacer(1, 0.3 * cm),
    ]

    resumo = Table(
        [
            ["Retiradas", "Devoluções", "Quebras e perdas", "Reparos", "Ajustes"],
            [str(t["retiradas"]), str(t["devolucoes"]), str(t["perdas"]), str(t["reparos"]), str(t["ajustes"])],
            ["Valor retirado", "Valor devolvido", "Valor perdido", "Ficou com o colaborador", "Sem preço · estimados (*)"],
            [moeda(t["valor_retirado"]), moeda(t["valor_devolvido"]), moeda(t["valor_perdas"]), moeda(t["valor_liquido"]),
             f"{t['sem_valor']} · {t['estimados']}"],
        ],
        colWidths=[5.4 * cm] * 5,
    )
    resumo.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#4b5563")),
        ("TEXTCOLOR", (0, 2), (-1, 2), colors.HexColor("#4b5563")),
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e5e7eb")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f6")),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor("#f3f4f6")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    historia += [resumo]
    if t["estimados"]:
        historia.append(Paragraph("* preço de reposição (pesquisa de mercado), sem NF de compra.", corpo))
    historia.append(Spacer(1, 0.35 * cm))

    cabecalho = ["Data"]
    if mostrar_colaborador:
        cabecalho.append("Colaborador")
    cabecalho += ["Movimento", "Código", "Descrição", "Qtd", "Local · observação", "Unitário", "Total"]
    linhas: list[list[Any]] = [cabecalho]
    for m in extrato.movimentos:
        extra = escape(" · ".join(p for p in (m.local, m.observacao) if p and p != "-"))
        sinal = "-" if m.sentido == "devolucao" and m.valor_total else ""
        linha = [TimeService.format_local(m.data, "%d/%m/%Y %H:%M") if m.data else "—"]
        if mostrar_colaborador:
            nome_colaborador = escape(m.colaborador)
            if m.ex_funcionario:
                nome_colaborador = (
                    f'<font color="#dc2626"><b>X {nome_colaborador}</b></font>'
                    '<br/><font color="#dc2626" size="6">Ex-funcionário</font>'
                )
            linha.append(Paragraph(nome_colaborador, corpo))
        linha += [
            Paragraph(escape(m.tipo), corpo),
            m.codigo,
            Paragraph(escape(m.descricao), corpo),
            m.quantidade_txt,
            Paragraph(extra, corpo),
            (moeda(m.valor_unitario) + ("*" if m.estimado else "")) if m.valor_unitario is not None else "—",
            (sinal + moeda(m.valor_total) + ("*" if m.estimado else "")) if m.valor_total is not None else "—",
        ]
        linhas.append(linha)
    if mostrar_colaborador:
        linhas.append(["", "", "", "", "", "", Paragraph("<b>Saldo líquido</b> (retirado − devolvido)", corpo), "",
                       moeda(t["valor_liquido"])])
    else:
        linhas.append(["", "", "", "", "", Paragraph("<b>Ficou com o colaborador</b> (retirado − devolvido)", corpo), "",
                       moeda(t["valor_liquido"])])

    larguras = (
        [2.2, 3.8, 2.5, 2.1, 5.2, 1.4, 4.7, 2.0, 2.2]
        if mostrar_colaborador else [2.5, 3.2, 2.8, 6.8, 1.9, 5.8, 2.2, 2.4]
    )
    tabela = Table(
        linhas,
        colWidths=[largura * cm for largura in larguras],
        repeatRows=1,
    )
    indice_qtd = 5 if mostrar_colaborador else 4
    indice_valores = 7 if mostrar_colaborador else 6
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (indice_qtd, 1), (indice_qtd, -1), "RIGHT"),
        ("ALIGN", (indice_valores, 0), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f5f6f8")]),
        ("FONTNAME", (-1, -1), (-1, -1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    historia.append(tabela if extrato.movimentos else Paragraph("Nenhum movimento registrado.", normal))
    if mostrar_colaborador:
        pendencias = pendencias_abertas or []
        historia += [
            Spacer(1, 0.4 * cm),
            Paragraph("Ferramentas não devolvidas (posição atual)", ParagraphStyle(
                "pendenciasTitulo", parent=estilos["Heading2"], fontSize=11, spaceAfter=4,
            )),
        ]
        if pendencias:
            pendencia_linhas: list[list[Any]] = [["Colaborador", "Ferramenta", "Qtd", "Retirada em", "Dias em uso"]]
            for pendencia in pendencias:
                pendencia_linhas.append([
                    Paragraph(escape(str(pendencia.get("colaborador") or "")), corpo),
                    Paragraph(
                        escape(f"{pendencia.get('codigo_item') or ''} · {pendencia.get('descricao') or ''}"),
                        corpo,
                    ),
                    _qtd(pendencia.get("quantidade") or 0),
                    str(pendencia.get("data_saida_formatada") or "—"),
                    str(pendencia.get("days_in_use") or 0),
                ])
            pendencia_tabela = Table(
                pendencia_linhas,
                colWidths=[5.7 * cm, 10.1 * cm, 2.0 * cm, 4.3 * cm, 2.0 * cm],
                repeatRows=1,
            )
            pendencia_tabela.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7f1d1d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f6f8")]),
            ]))
            historia.append(pendencia_tabela)
        else:
            historia.append(Paragraph("Nenhuma ferramenta pendente de devolução no momento.", normal))
    doc.build(historia)
    return buffer.getvalue()
