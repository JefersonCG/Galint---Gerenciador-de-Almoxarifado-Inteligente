"""Fornecedores (02/12/2026): Laboratório de Lojas + Cadastrar fornecedor numa página só, em nível contábil.

Pedido do usuário: "LABORATÓRIOS DE LOJAS. QUERO QUE APLIQUE O MESMO ESQUEMA DAS DOCUMENTOS FISCAIS, SENDO QUE MAIS
ELABORADO FISCALMENTE, COM COMPARAÇÕES DE MELHORES PREÇOS, VALORES TOTAIS DO MESMO FORNECEDOR. POSSIBILIDADE DE
BAIXAR RELATÓRIO DE CADA UM COM TODAS NF E CHAVES DE ACESSOS, QUAIS PRODUTOS MAIS SÃO ADQUIRIDOS. A NÍVEL CONTÁBIL
ESSA PÁGINA. SEM VERBOSIDADE. A PÁGINA CADASTRAR FORNECEDOR VAI SER UMA ABA ... SE CHAMARÁ: 'FORNECEDORES'".

Base: lançamentos de compra (finance_ledger_entries) do exercício. Uma NF é a chave de acesso; sem chave, o tipo +
número; sem número, o próprio lançamento. Preço comparável = valor por unidade base (_resolve_financial_entry_metrics,
o mesmo do Financeiro), média ponderada por fornecedor (total ÷ quantidade base).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from html import escape
from io import BytesIO
from typing import Any

from sqlalchemy.orm import joinedload

from ..models import FinanceLedgerEntry, FinanceSupplier
from ..utils.formatters import format_currency_br
from ..utils.time_service import TimeService
from .finance_service import FinanceService, _resolve_financial_entry_metrics
from .legacy_stock_normalizer import is_packaging_unit_code, resolve_packaging_factor


def _data(valor: Any) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    return valor if isinstance(valor, date) else None


def _texto(valor: Any) -> str:
    """Texto limpo; "None"/"null" gravados como texto (há NF com número "None") viram vazio."""
    texto = str(valor or "").strip()
    return "" if texto.lower() in {"none", "null"} else texto


def _chave_nf(entrada: FinanceLedgerEntry) -> str:
    chave = _texto(entrada.chave_acesso)
    if chave:
        return chave
    numero = _texto(entrada.numero_documento)
    if numero:
        return f"{(entrada.tipo_documento or 'nf').strip().lower()}:{numero}"
    return f"lanc:{entrada.id}"


def _lancamentos(exercicio: dict[str, Any], fornecedor_id: int | None = None) -> list[FinanceLedgerEntry]:
    consulta = (
        FinanceLedgerEntry.query
        .options(joinedload(FinanceLedgerEntry.fornecedor), joinedload(FinanceLedgerEntry.item))
        .filter(FinanceLedgerEntry.data_lancamento >= exercicio["start_dt"])
        .filter(FinanceLedgerEntry.data_lancamento <= exercicio["end_dt"])
    )
    if fornecedor_id is not None:
        consulta = consulta.filter(FinanceLedgerEntry.fornecedor_id == fornecedor_id)
    return consulta.order_by(FinanceLedgerEntry.data_lancamento.desc(), FinanceLedgerEntry.id.desc()).all()


_NOME_EMBALAGEM = {
    "lata": "LATA", "rolo": "ROLO", "pacote": "PACOTE", "caixa": "CAIXA", "fardo": "FARDO",
    "litro": "LITRO", "balde": "BALDE", "bombona": "BOMBONA", "saco": "SACO",
}
# Acima desta razão (pior ÷ melhor) o preço não é barganha, é escala trocada: o BOCAL DE PORCELANA aparecia por
# R$ 5,00 num fornecedor e R$ 46,70 no outro porque uma das notas foi lançada na embalagem, não na unidade.
_DIFERENCA_FORA_DE_ESCALA = 5.0


def _fator_aplicado(entrada: FinanceLedgerEntry, quantidade_base: float) -> float | None:
    """Quantas unidades base cada unidade do documento virou. 1 = a embalagem não foi convertida."""
    do_documento = float(entrada.quantidade or 0.0)
    if do_documento <= 0 or quantidade_base <= 0:
        return None
    return round(quantidade_base / do_documento, 4)


def _sem_conteudo_cadastrado(item_model: Any) -> bool:
    """O item vem em embalagem e o cadastro não diz quanto cabe nela: a compra em PACOTE fica valendo 1 unidade.

    Embalagem que contém mesmo 1 (saco de rejunte de 1 kg, frasco de 1 L) tem fator 1 e não entra aqui.
    """
    if item_model is None:
        return False
    if not (getattr(item_model, "tipo_embalagem_novo", None) or "").strip():
        return False
    return float(resolve_packaging_factor(item_model) or 0.0) <= 0.0


def _motivos_de_conferir(item: dict[str, Any], *, melhor: float, pior: float) -> list[str]:
    """Por que os preços deste item não podem ser comparados como estão."""
    motivos: list[str] = []
    if len(item["fatores"]) > 1:
        motivos.append("Compras convertidas de formas diferentes")
    for embalagem in sorted(item["por_embalagem"]):
        motivos.append(f"Preço por {_NOME_EMBALAGEM.get(embalagem, embalagem.upper())}: falta o conteúdo no cadastro")
    if melhor > 0 and pior / melhor >= _DIFERENCA_FORA_DE_ESCALA:
        motivos.append(f"{pior / melhor:.0f}x de diferença entre fornecedores")
    return motivos


def _unidade_da_conta(item: dict[str, Any]) -> str:
    """A unidade em que o preço saiu: sem o conteúdo da embalagem no cadastro, o preço é por embalagem."""
    if len(item["por_embalagem"]) == 1 and item["fatores"] == {1.0}:
        return _NOME_EMBALAGEM.get(next(iter(item["por_embalagem"])), item["unidade"])
    return item["unidade"]


def _nome(fornecedor: FinanceSupplier | None) -> str:
    """Nome fantasia; se ele for só símbolos (há "******" e "." no cadastro), a razão social."""
    if fornecedor is None:
        return "Sem fornecedor"
    fantasia = (fornecedor.nome_fantasia or "").strip()
    if fantasia and any(ch.isalnum() for ch in fantasia):
        return fantasia
    return (fornecedor.razao_social or "").strip() or fornecedor.nome_exibicao()


def painel(exercicio_label: str | None = None) -> dict[str, Any]:
    exercicio = FinanceService.resolve_exercise(exercicio_label)
    entradas = _lancamentos(exercicio)

    total_geral = 0.0
    sem_fornecedor = 0.0
    fornecedores: dict[int, dict[str, Any]] = {}
    itens: dict[str, dict[str, Any]] = {}
    for e in entradas:
        valor = float(e.valor_total or 0.0)
        total_geral += valor
        if not e.fornecedor_id:
            sem_fornecedor += valor
        else:
            f = fornecedores.setdefault(int(e.fornecedor_id), {
                "id": int(e.fornecedor_id), "nome": _nome(e.fornecedor), "cnpj": getattr(e.fornecedor, "cnpj", "") or "",
                "cidade": "/".join(p for p in (getattr(e.fornecedor, "endereco_cidade", None), getattr(e.fornecedor, "endereco_estado", None)) if p),
                "total": 0.0, "sem_comprovacao": 0.0, "nfs": set(), "itens": set(), "lancamentos": 0, "ultima": None,
            })
            f["total"] += valor
            f["lancamentos"] += 1
            f["nfs"].add(_chave_nf(e))
            if e.codigo_item:
                f["itens"].add(e.codigo_item)
            if (e.comprovacao_status or "") != "comprovado":
                f["sem_comprovacao"] += valor
            quando = _data(e.data_emissao_documento) or _data(e.data_lancamento)
            if quando and (f["ultima"] is None or quando > f["ultima"]):
                f["ultima"] = quando

        if not e.codigo_item:
            continue
        metricas = _resolve_financial_entry_metrics(e)
        qtd = float(metricas.get("quantity_base") or 0.0)
        item = itens.setdefault(e.codigo_item, {
            "codigo": e.codigo_item, "descricao": (e.item.descricao if e.item else None) or e.codigo_item,
            "unidade": (e.item.unidade if e.item else None) or "", "categoria": e.categoria_nome or "",
            "total": 0.0, "quantidade": 0.0, "compras": 0, "por_fornecedor": defaultdict(lambda: {"total": 0.0, "quantidade": 0.0, "compras": 0}),
            "fatores": set(), "por_embalagem": set(),
        })
        item["total"] += valor
        item["quantidade"] += qtd
        item["compras"] += 1
        fator = _fator_aplicado(e, qtd)
        if fator is not None:
            item["fatores"].add(fator)
            unidade_do_documento = (e.unidade_quantidade or "").strip().lower()
            if (
                abs(fator - 1.0) <= 1e-6
                and is_packaging_unit_code(unidade_do_documento)
                and _sem_conteudo_cadastrado(e.item)
            ):
                item["por_embalagem"].add(unidade_do_documento)
        if e.fornecedor_id:
            pf = item["por_fornecedor"][int(e.fornecedor_id)]
            pf["total"] += valor
            pf["quantidade"] += qtd
            pf["compras"] += 1

    lista = []
    for f in fornecedores.values():
        nfs = len(f.pop("nfs"))
        n_itens = len(f.pop("itens"))
        lista.append({**f, "nfs": nfs, "itens": n_itens, "ticket_medio": round(f["total"] / nfs, 2) if nfs else 0.0,
                      "participacao": round(f["total"] / total_geral * 100, 1) if total_geral else 0.0,
                      "total": round(f["total"], 2), "sem_comprovacao": round(f["sem_comprovacao"], 2)})
    lista.sort(key=lambda f: -f["total"])
    nomes = {f["id"]: f["nome"] for f in lista}

    comparacoes = []
    for item in itens.values():
        precos = [
            {"fornecedor_id": fid, "fornecedor": nomes.get(fid, "—"), "preco": round(pf["total"] / pf["quantidade"], 4),
             "quantidade": round(pf["quantidade"], 3), "total": round(pf["total"], 2), "compras": pf["compras"]}
            for fid, pf in item["por_fornecedor"].items() if pf["quantidade"] > 0 and pf["total"] > 0
        ]
        item["fornecedores"] = len(item["por_fornecedor"])
        item["preco_medio"] = round(item["total"] / item["quantidade"], 4) if item["quantidade"] else None
        if len(precos) < 2:
            continue
        precos.sort(key=lambda p: p["preco"])
        melhor, pior = precos[0], precos[-1]
        # 16/12/2026: preço fora de escala não vira economia. Erro que originou: o painel somava a "economia" de
        # itens cujos fornecedores foram lançados em unidades diferentes (2 BALDES contra 20 KG), como se o mais
        # caro fosse desperdício — era a mesma compra escrita de outro jeito.
        conferir = _motivos_de_conferir(item, melhor=melhor["preco"], pior=pior["preco"])
        economia = 0.0 if conferir else sum(p["quantidade"] * (p["preco"] - melhor["preco"]) for p in precos[1:])
        comparacoes.append({
            "codigo": item["codigo"], "descricao": item["descricao"], "unidade": _unidade_da_conta(item), "precos": precos,
            "melhor": melhor, "pior": pior, "diferenca_pct": round((pior["preco"] - melhor["preco"]) / melhor["preco"] * 100, 1),
            "economia": round(economia, 2), "conferir": conferir,
        })
    comparacoes.sort(key=lambda c: (-c["economia"], -c["diferenca_pct"]))

    mais_comprados = sorted(
        (
            {k: v for k, v in item.items() if k not in {"por_fornecedor", "fatores", "por_embalagem"}}
            | {"unidade": _unidade_da_conta(item)}
            for item in itens.values()
        ),
        key=lambda i: -i["total"],
    )[:40]
    return {
        "exercicio": exercicio,
        "exercicios": FinanceService.get_available_exercises(),
        "fornecedores": lista,
        "comparacoes": comparacoes,
        "mais_comprados": mais_comprados,
        "resumo": {
            "total": round(total_geral, 2),
            "sem_fornecedor": round(sem_fornecedor, 2),
            "fornecedores": len(lista),
            "nfs": sum(f["nfs"] for f in lista),
            "sem_comprovacao": round(sum(f["sem_comprovacao"] for f in lista), 2),
            "economia": round(sum(c["economia"] for c in comparacoes), 2),
            "conferir": sum(1 for c in comparacoes if c["conferir"]),
        },
    }


def detalhe(fornecedor_id: int, exercicio_label: str | None = None) -> dict[str, Any] | None:
    from ..extensions import db

    fornecedor = db.session.get(FinanceSupplier, fornecedor_id)
    if fornecedor is None:
        return None
    exercicio = FinanceService.resolve_exercise(exercicio_label)
    entradas = _lancamentos(exercicio, fornecedor_id)
    nfs: dict[str, dict[str, Any]] = {}
    produtos: dict[str, dict[str, Any]] = {}
    for e in entradas:
        valor = float(e.valor_total or 0.0)
        chave = _chave_nf(e)
        nf = nfs.setdefault(chave, {
            "numero": _texto(e.numero_documento) or "—", "tipo": (_texto(e.tipo_documento) or "nf").upper(),
            "chave": _texto(e.chave_acesso), "emissao": _data(e.data_emissao_documento),
            "recebimento": _data(e.data_recebimento_documento) or _data(e.data_lancamento), "total": 0.0, "itens": 0,
            "comprovado": True, "sem_comprovacao": 0.0,
        })
        nf["total"] += valor
        nf["itens"] += 1
        if (e.comprovacao_status or "") != "comprovado":
            # Mesma conta do painel: soma só os lançamentos pendentes, não a NF inteira.
            nf["comprovado"] = False
            nf["sem_comprovacao"] += valor
        if not e.codigo_item:
            continue
        metricas = _resolve_financial_entry_metrics(e)
        qtd = float(metricas.get("quantity_base") or 0.0)
        unit = float(metricas.get("unit_price_base") or 0.0)
        p = produtos.setdefault(e.codigo_item, {
            "codigo": e.codigo_item, "descricao": (e.item.descricao if e.item else None) or e.codigo_item,
            "unidade": (e.item.unidade if e.item else None) or "", "quantidade": 0.0, "total": 0.0, "compras": 0,
            "min": None, "max": None, "ultimo": None, "ultima": None,
        })
        p["quantidade"] += qtd
        p["total"] += valor
        p["compras"] += 1
        if unit > 0:
            p["min"] = unit if p["min"] is None else min(p["min"], unit)
            p["max"] = unit if p["max"] is None else max(p["max"], unit)
            quando = _data(e.data_emissao_documento) or _data(e.data_lancamento)
            if p["ultima"] is None or (quando and quando >= p["ultima"]):
                p["ultima"], p["ultimo"] = quando, unit
    for p in produtos.values():
        p["preco_medio"] = round(p["total"] / p["quantidade"], 4) if p["quantidade"] else None
        p["total"] = round(p["total"], 2)
    lista_nfs = sorted(nfs.values(), key=lambda n: (n["emissao"] or n["recebimento"] or date.min), reverse=True)
    total = round(sum(n["total"] for n in lista_nfs), 2)
    return {
        "fornecedor": fornecedor.to_dict() | {"nome": _nome(fornecedor)},
        "exercicio": exercicio,
        "nfs": lista_nfs,
        "produtos": sorted(produtos.values(), key=lambda p: -p["total"]),
        "resumo": {"total": total, "nfs": len(lista_nfs), "produtos": len(produtos),
                   "ticket_medio": round(total / len(lista_nfs), 2) if lista_nfs else 0.0,
                   "sem_comprovacao": round(sum(n["sem_comprovacao"] for n in lista_nfs), 2)},
    }


def _fmt_data(valor: date | None) -> str:
    return valor.strftime("%d/%m/%Y") if valor else "—"


def pdf_fornecedor(det: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from ..utils.report_branding import get_company_header_html

    f, r = det["fornecedor"], det["resumo"]
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=0.8 * cm, rightMargin=0.8 * cm, topMargin=0.8 * cm,
                            bottomMargin=0.8 * cm, title=f"Fornecedor {f['nome']}", author="GALINT")
    est = getSampleStyleSheet()
    corpo = ParagraphStyle("c", parent=est["BodyText"], fontSize=7.5, leading=9)
    normal = ParagraphStyle("n", parent=est["Normal"], fontSize=9, leading=11)
    moeda = lambda v: format_currency_br(v, "—")  # noqa: E731
    estilo_tabela = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f6f8")]),
    ])
    endereco = ", ".join(p for p in (f.get("endereco_rua"), f.get("endereco_numero"), f.get("endereco_bairro"),
                                      f.get("endereco_cidade"), f.get("endereco_estado")) if p)
    historia: list[Any] = [
        Paragraph("RELATÓRIO DO FORNECEDOR", ParagraphStyle("t", parent=est["Title"], fontSize=15)),
        Paragraph(get_company_header_html(), ParagraphStyle("h", parent=est["Normal"], alignment=1, fontSize=8)),
        Spacer(1, 0.2 * cm),
        Paragraph(f"<b>{escape(f['nome'])}</b>"
                  + (f" · {escape(f['razao_social'])}" if f.get("razao_social") and f["razao_social"] != f["nome"] else "")
                  + f" · CNPJ {escape(f.get('cnpj') or '—')}"
                  + (f" · IE {escape(f['inscricao_estadual'])}" if f.get("inscricao_estadual") else "")
                  + (f" · {escape(endereco)}" if endereco else ""), normal),
        Paragraph(f"Exercício {escape(str(det['exercicio']['label']))} · gerado em {TimeService.now_local().strftime('%d/%m/%Y %H:%M')}", normal),
        Spacer(1, 0.25 * cm),
    ]
    resumo = Table([["Total comprado", "NFs", "Ticket médio", "Produtos", "Sem comprovação"],
                    [moeda(r["total"]), str(r["nfs"]), moeda(r["ticket_medio"]), str(r["produtos"]), moeda(r["sem_comprovacao"])]],
                   colWidths=[5.4 * cm] * 5)
    resumo.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e5e7eb")),
                                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f6")), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    historia += [resumo, Spacer(1, 0.35 * cm), Paragraph("<b>Notas fiscais</b>", normal), Spacer(1, 0.1 * cm)]
    linhas = [["Emissão", "Recebimento", "Tipo", "Número", "Chave de acesso", "Itens", "Total", "Comprovação"]]
    for n in det["nfs"]:
        linhas.append([_fmt_data(n["emissao"]), _fmt_data(n["recebimento"]), n["tipo"], n["numero"], n["chave"] or "—",
                       str(n["itens"]), moeda(n["total"]), "ok" if n["comprovado"] else "pendente"])
    linhas.append(["", "", "", "", "", "Total", moeda(r["total"]), ""])
    t = Table(linhas, colWidths=[2.1 * cm, 2.3 * cm, 1.4 * cm, 2.2 * cm, 9.4 * cm, 1.3 * cm, 2.6 * cm, 2.2 * cm], repeatRows=1)
    t.setStyle(estilo_tabela)
    historia += [t, Spacer(1, 0.35 * cm), Paragraph("<b>Produtos</b>", normal), Spacer(1, 0.1 * cm)]
    linhas = [["Código", "Descrição", "Qtd", "Un.", "Compras", "Menor", "Maior", "Último", "Média", "Total"]]
    for p in det["produtos"]:
        linhas.append([p["codigo"], Paragraph(escape(p["descricao"]), corpo), f"{p['quantidade']:g}", p["unidade"], str(p["compras"]),
                       moeda(p["min"]), moeda(p["max"]), moeda(p["ultimo"]), moeda(p["preco_medio"]), moeda(p["total"])])
    t = Table(linhas, colWidths=[2.6 * cm, 8.0 * cm, 1.6 * cm, 1.4 * cm, 1.5 * cm, 2.1 * cm, 2.1 * cm, 2.1 * cm, 2.1 * cm, 2.4 * cm], repeatRows=1)
    t.setStyle(estilo_tabela)
    historia.append(t)
    doc.build(historia)
    return buffer.getvalue()


def xlsx_fornecedor(det: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    cab = Font(bold=True, color="FFFFFF")
    fundo = PatternFill("solid", fgColor="1F2937")

    def folha(ws, cabecalho, linhas, larguras, moedas=()):
        ws.append(cabecalho)
        for c in ws[1]:
            c.font, c.fill = cab, fundo
        for linha in linhas:
            ws.append(linha)
        for i, largura in enumerate(larguras, start=1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = largura
        for row in ws.iter_rows(min_row=2):
            for idx in moedas:
                row[idx].number_format = '"R$" #,##0.00'
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    ws = wb.active
    ws.title = "NFs"
    folha(ws, ["Emissão", "Recebimento", "Tipo", "Número", "Chave de acesso", "Itens", "Total", "Comprovado"],
          [[n["emissao"], n["recebimento"], n["tipo"], n["numero"], n["chave"], n["itens"], round(n["total"], 2), "sim" if n["comprovado"] else "não"]
           for n in det["nfs"]], [12, 12, 8, 12, 48, 7, 14, 11], moedas=(6,))
    folha(wb.create_sheet("Produtos"), ["Código", "Descrição", "Quantidade", "Unidade", "Compras", "Menor", "Maior", "Último", "Média", "Total"],
          [[p["codigo"], p["descricao"], p["quantidade"], p["unidade"], p["compras"], p["min"], p["max"], p["ultimo"], p["preco_medio"], p["total"]]
           for p in det["produtos"]], [16, 44, 11, 9, 9, 12, 12, 12, 12, 14], moedas=(5, 6, 7, 8, 9))
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()
