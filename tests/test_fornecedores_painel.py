"""Página Fornecedores (02/12/2026): Laboratório de Lojas + Cadastrar fornecedor numa página só, em nível contábil.

Pedido do usuário: "LABORATÓRIOS DE LOJAS ... MESMO ESQUEMA DAS DOCUMENTOS FISCAIS ... COMPARAÇÕES DE MELHORES PREÇOS,
VALORES TOTAIS DO MESMO FORNECEDOR. POSSIBILIDADE DE BAIXAR RELATÓRIO DE CADA UM COM TODAS NF E CHAVES DE ACESSOS,
QUAIS PRODUTOS MAIS SÃO ADQUIRIDOS ... A PÁGINA CADASTRAR FORNECEDOR VAI SER UMA ABA ... 'FORNECEDORES'".
"""
from datetime import date, datetime
from io import BytesIO

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import FinanceLedgerEntry, FinanceSupplier, Item
from galint_flask.services import fornecedores_painel

from test_nf_index_template_render import _ambiente


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


CHAVE_A1 = "35261212345678000190550010000012341000012345"
CHAVE_B1 = "35261298765432000110550010000045671000045678"


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(SECRET_KEY="fornecedores", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        loja_a = FinanceSupplier(razao_social="LOJA A LTDA", nome_fantasia="LOJA A", cnpj="12.345.678/0001-90", endereco_cidade="SANTOS", endereco_estado="SP")
        loja_b = FinanceSupplier(razao_social="LOJA B LTDA", cnpj="98.765.432/0001-10")
        db.session.add_all([
            loja_a, loja_b,
            Item(codigo_item="P1", descricao="PARAFUSO", setor="ALMOX", categoria="Fixação", unidade="UN"),
            Item(codigo_item="T1", descricao="TINTA", setor="ALMOX", categoria="Pintura", unidade="UN"),
        ])
        db.session.flush()

        def lanc(fornecedor, codigo, qtd, unit, chave=None, numero=None, quando=date(2026, 5, 10), status="comprovado"):
            return FinanceLedgerEntry(
                codigo_item=codigo, fornecedor_id=fornecedor.id if fornecedor else None, categoria_nome="Fixação",
                data_lancamento=datetime.combine(quando, datetime.min.time()), quantidade=qtd, valor_unitario=unit,
                valor_total=round(qtd * unit, 2), tipo_documento="nf", numero_documento=numero, chave_acesso=chave,
                data_emissao_documento=quando, comprovacao_status=status,
            )

        db.session.add_all([
            # NF 1234 da LOJA A com dois itens = uma NF só.
            lanc(loja_a, "P1", 100, 0.50, CHAVE_A1, "1234"),
            lanc(loja_a, "T1", 2, 80.0, CHAVE_A1, "1234"),
            # LOJA B vende o parafuso mais barato.
            lanc(loja_b, "P1", 200, 0.30, CHAVE_B1, "4567", quando=date(2026, 6, 1)),
            # Cupom sem chave e sem comprovação.
            lanc(loja_b, "T1", 1, 90.0, None, "88", quando=date(2026, 7, 1), status="sem_comprovacao"),
            # Sem fornecedor: entra no total do exercício, fora da lista de lojas.
            lanc(None, "P1", 10, 1.0, None, None),
            # Outro exercício: não entra.
            lanc(loja_a, "P1", 50, 9.0, None, "1", quando=date(2025, 3, 1)),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_panel_totals_per_supplier_and_nf_by_access_key(app):
    p = fornecedores_painel.painel("2026")
    assert p["resumo"]["total"] == 50 + 160 + 60 + 90 + 10
    assert p["resumo"]["sem_fornecedor"] == 10
    lojas = {f["nome"]: f for f in p["fornecedores"]}
    assert lojas["LOJA A"]["total"] == 210 and lojas["LOJA A"]["nfs"] == 1 and lojas["LOJA A"]["itens"] == 2
    assert lojas["LOJA B LTDA"]["total"] == 150 and lojas["LOJA B LTDA"]["nfs"] == 2
    assert lojas["LOJA B LTDA"]["sem_comprovacao"] == 90
    assert [f["nome"] for f in p["fornecedores"]] == ["LOJA A", "LOJA B LTDA"]


def test_best_price_comparison_and_possible_saving(app):
    p = fornecedores_painel.painel("2026")
    por_codigo = {c["codigo"]: c for c in p["comparacoes"]}
    parafuso = por_codigo["P1"]
    assert parafuso["melhor"]["fornecedor"] == "LOJA B LTDA" and parafuso["melhor"]["preco"] == 0.30
    assert parafuso["pior"]["fornecedor"] == "LOJA A"
    assert parafuso["economia"] == pytest.approx(100 * (0.50 - 0.30))
    tinta = por_codigo["T1"]
    assert tinta["melhor"]["fornecedor"] == "LOJA A" and tinta["economia"] == pytest.approx(10.0)
    assert p["resumo"]["economia"] == pytest.approx(30.0)
    assert p["mais_comprados"][0]["codigo"] == "T1"  # R$ 250 em tinta x R$ 120 em parafuso


def test_supplier_detail_lists_every_nf_with_key_and_products(app):
    loja_b = FinanceSupplier.query.filter_by(razao_social="LOJA B LTDA").one()
    d = fornecedores_painel.detalhe(loja_b.id, "2026")
    assert [n["numero"] for n in d["nfs"]] == ["88", "4567"]
    assert d["nfs"][1]["chave"] == CHAVE_B1 and d["nfs"][0]["chave"] == "" and d["nfs"][0]["comprovado"] is False
    assert d["resumo"] == {"total": 150.0, "nfs": 2, "produtos": 2, "ticket_medio": 75.0, "sem_comprovacao": 90.0}
    assert fornecedores_painel.detalhe(999, "2026") is None


def test_reports_pdf_and_excel_carry_the_access_keys(app):
    from openpyxl import load_workbook

    loja_a = FinanceSupplier.query.filter_by(razao_social="LOJA A LTDA").one()
    d = fornecedores_painel.detalhe(loja_a.id, "2026")
    assert fornecedores_painel.pdf_fornecedor(d).startswith(b"%PDF")
    wb = load_workbook(BytesIO(fornecedores_painel.xlsx_fornecedor(d)))
    assert wb.sheetnames == ["NFs", "Produtos"]
    assert wb["NFs"]["E2"].value == CHAVE_A1
    assert wb["Produtos"].max_row == 3


# ---------- a página renderiza em todas as abas ----------

def _painel():
    fornecedor = {"id": 1, "nome": "LOJA A", "cnpj": "12.345.678/0001-90", "cidade": "SANTOS/SP", "total": 210.0, "sem_comprovacao": 0.0,
                  "lancamentos": 2, "ultima": date(2026, 5, 10), "nfs": 1, "itens": 2, "ticket_medio": 210.0, "participacao": 58.3}
    preco = {"fornecedor_id": 1, "fornecedor": "LOJA A", "preco": 0.5, "quantidade": 100, "total": 50.0, "compras": 1}
    return {
        "exercicio": {"label": "2026"}, "exercicios": [{"label": "2026"}, {"label": "2025"}], "fornecedores": [fornecedor],
        "comparacoes": [
            {"codigo": "P1", "descricao": "PARAFUSO", "unidade": "UN", "precos": [{**preco, "fornecedor": "LOJA B", "preco": 0.3}, preco],
             "melhor": preco, "pior": preco, "diferenca_pct": 66.7, "economia": 20.0, "conferir": []},
            # 16/12/2026: item fora de escala — sai com o chip e sem economia (ver test_fornecedores_painel_precos)
            {"codigo": "B1", "descricao": "BOCAL DE PORCELANA", "unidade": "UN", "precos": [{**preco, "preco": 5.0}, {**preco, "preco": 46.7}],
             "melhor": preco, "pior": preco, "diferenca_pct": 834.0, "economia": 0.0,
             "conferir": ["9x de diferença entre fornecedores"]},
        ],
        "mais_comprados": [{"codigo": "T1", "descricao": "TINTA", "unidade": "UN", "categoria": "Pintura", "total": 250.0, "quantidade": 3.0,
                            "compras": 2, "fornecedores": 2, "preco_medio": 83.33}],
        "resumo": {"total": 360.0, "sem_fornecedor": 10.0, "fornecedores": 1, "nfs": 1, "sem_comprovacao": 0.0, "economia": 20.0,
                   "conferir": 1},
    }


def _detalhe():
    return {
        "fornecedor": {"id": 1, "nome": "LOJA A", "razao_social": "LOJA A LTDA", "cnpj": "12.345.678/0001-90", "endereco_cidade": "SANTOS", "endereco_estado": "SP"},
        "exercicio": {"label": "2026"},
        "nfs": [{"numero": "1234", "tipo": "NF", "chave": CHAVE_A1, "emissao": date(2026, 5, 10), "recebimento": None, "total": 210.0, "itens": 2, "comprovado": False}],
        "produtos": [{"codigo": "P1", "descricao": "PARAFUSO", "unidade": "UN", "quantidade": 100.0, "total": 50.0, "compras": 1, "min": 0.5,
                      "max": 0.5, "ultimo": 0.5, "ultima": date(2026, 5, 10), "preco_medio": 0.5}],
        "resumo": {"total": 210.0, "nfs": 1, "produtos": 1, "ticket_medio": 210.0, "sem_comprovacao": 210.0},
    }


@pytest.mark.parametrize("aba", ["lista", "precos", "comprados", "fornecedor", "cadastro"])
def test_page_renders_in_every_tab(aba):
    app, chamados = _ambiente()
    cadastro = [{"id": 1, "razao_social": "LOJA A LTDA", "nome_fantasia": "LOJA A", "cnpj": "12.345.678/0001-90", "endereco_cidade": "SANTOS",
                 "endereco_estado": "SP", "telefone": "", "ativo": False}]
    with app.test_request_context("/estoque/fornecedores"):
        html = app.jinja_env.get_template("inventory/fornecedores.html").render(
            aba=aba, painel=_painel(), detalhe=_detalhe() if aba == "fornecedor" else None,
            cadastro=cadastro if aba == "cadastro" else [], supplier_edit=cadastro[0] if aba == "cadastro" else None)
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    esperado = {"lista": "LOJA A", "precos": "PARAFUSO", "comprados": "TINTA", "fornecedor": CHAVE_A1, "cadastro": 'name="razao_social"'}[aba]
    assert esperado in html
    if aba == "precos":
        # o item fora de escala aparece com o aviso e sem economia; o comparável mantém o melhor preço em destaque
        assert ">conferir<" in html and "9x de diferença entre fornecedores" in html
        assert "is-melhor" in html
    if aba == "cadastro":
        assert 'value="LOJA A LTDA"' in html and "inativo" in html
