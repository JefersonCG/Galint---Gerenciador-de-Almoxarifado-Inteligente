"""Ficha do item no modal da categoria (Itens cadastrados), 02/12/2026.

Pedido do usuário: "AO CLICAR NO ITEM ABRA NESSE MESMO MODAL AS INFORMAÇÕES DO ITEM, VALOR, NFS, CHAVE DE ACESSO, E NA
OUTRA METADE DA TELA DO MODAL, EXIBIRÁ TODOS OS LUGARES ONDE FOI INSTALADO E POR QUEM FOI ... PARA TODOS OS ITENS."
"""
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import FinanceLedgerEntry, FinanceSupplier, InventarioEvento, Item, RetiradaFerramenta, Saida, Usuario
from galint_flask.services import item_ficha

from test_paginas_02122026 import _render


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


CHAVE = "33260905953543000228550000024754561239936259"


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(SECRET_KEY="ficha", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        loja = FinanceSupplier(razao_social="L.L.E. FERRAGENS LTDA.", nome_fantasia="FERRAGENS KING OURO")
        db.session.add_all([
            loja,
            Usuario(matricula="111", nome="FELIPE", setor="ZELADORIA"),
            Usuario(matricula="222", nome="ISAÍAS", setor="ZELADORIA"),
            Item(codigo_item="B1", descricao="BOMBA PF-17 1/2 CV", setor="ALMOX", categoria="Equipamento", unidade="Unidade",
                 marca="DANCOR", preco_compra_unitario_base=900.0),
            Item(codigo_item="F1", descricao="FURADEIRA", setor="ALMOX", categoria="Ferramentas", unidade="Unidade",
                 preco_reposicao_unitario_base=450.0),
        ])
        db.session.flush()
        base = datetime(2026, 9, 10, 8, 0)
        junto = RetiradaFerramenta(codigo_item="F1", matricula="111", quantidade=1, local_servico="BLOCO 2")
        junto.data_retirada = base + timedelta(minutes=2)  # gravada com a saída: conta uma vez
        so_modulo = RetiradaFerramenta(codigo_item="F1", matricula="222", quantidade=1, local_servico="GUARITA")
        so_modulo.data_retirada = base + timedelta(days=3)
        db.session.add_all([
            FinanceLedgerEntry(codigo_item="B1", fornecedor_id=loja.id, categoria_nome="Equipamento", data_lancamento=datetime(2026, 9, 8),
                               quantidade=2, valor_unitario=900.0, valor_total=1800.0, tipo_documento="nf", numero_documento="2475456",
                               chave_acesso=CHAVE, data_emissao_documento=date(2026, 9, 8), comprovacao_status="comprovado"),
            FinanceLedgerEntry(codigo_item="B1", categoria_nome="Equipamento", data_lancamento=datetime(2026, 4, 1), quantidade=1,
                               valor_unitario=850.0, valor_total=850.0, tipo_documento="cupom", numero_documento="None"),
            Saida(codigo_item="B1", matricula="111", quantidade=1, data_saida=base, local_servico="piscina "),
            Saida(codigo_item="B1", matricula="222", quantidade=1, data_saida=base + timedelta(days=1), local_servico="PISCINA"),
            Saida(codigo_item="B1", matricula="222", quantidade=1, data_saida=base + timedelta(days=2), local_servico=None),
            InventarioEvento(codigo_item="B1", matricula="222", tipo="devolucao_material", quantidade=1.0, data_evento=base + timedelta(days=4)),
            Saida(codigo_item="F1", matricula="111", quantidade=1, data_saida=base, local_servico="BLOCO 2"),
            junto, so_modulo,
        ])
        db.session.commit()
        yield app
        db.session.remove()


def test_left_half_has_value_and_every_nf_with_access_key(app):
    f = item_ficha.ficha("B1", incluir_valores=True)
    assert f["item"]["preco"] == 900.0 and f["item"]["preco_estimado"] is False
    assert [n["numero"] for n in f["nfs"]] == ["2475456", "—"]  # "None" gravado como texto não aparece
    assert f["nfs"][0]["chave"] == CHAVE and f["nfs"][0]["fornecedor"] == "FERRAGENS KING OURO"
    assert f["nfs"][0]["valor_total"] == 1800.0 and f["nfs"][1]["comprovado"] is False
    assert f["resumo_nfs"] == {"nfs": 2, "lancamentos": 2, "total_comprado": 2650.0}


def test_values_only_for_admin(app):
    f = item_ficha.ficha("B1", incluir_valores=False)
    assert "preco" not in f["item"] and "valor_total" not in f["nfs"][0] and "total_comprado" not in f["resumo_nfs"]
    assert f["nfs"][0]["chave"] == CHAVE and f["valores"] is False


def test_right_half_lists_places_and_who_installed(app):
    f = item_ficha.ficha("B1", incluir_valores=True)
    assert [(m["local"], m["colaborador"]) for m in f["instalacoes"]] == [
        ("SEM LOCAL INFORMADO", "ISAÍAS"), ("PISCINA", "ISAÍAS"), ("PISCINA", "FELIPE")]
    piscina = f["locais"][0]
    assert piscina["local"] == "PISCINA" and piscina["quantidade"] == 2 and piscina["colaboradores"] == ["FELIPE", "ISAÍAS"]
    assert f["locais"][-1]["local"] == "SEM LOCAL INFORMADO"
    r = f["resumo_locais"]
    assert (r["saiu"], r["devolvido"], r["locais"], r["colaboradores"]) == (3, 1.0, 1, 2)
    assert r["saiu_txt"].startswith("3 ") and r["devolvido_txt"].startswith("1 ") and piscina["quantidade_txt"].startswith("2 ")


def test_tool_withdrawal_saved_with_the_exit_counts_once(app):
    f = item_ficha.ficha("F1", incluir_valores=True)
    assert sorted((m["local"], m["colaborador"], m["origem"]) for m in f["instalacoes"]) == [
        ("BLOCO 2", "FELIPE", "saida"), ("GUARITA", "ISAÍAS", "ferramenta")]
    assert f["item"]["preco_estimado"] is True and f["item"]["preco_fonte"] == "Reposição"
    assert item_ficha.ficha("NAO-EXISTE", incluir_valores=True) is None


def test_items_page_opens_the_sheet_in_the_same_modal(tmp_path):
    html = _render("inventory/list.html", category_cards=[], can_create=True, can_manage=True, pre_registered_counts={"documents": 0, "items": 0})
    assert "abrirFichaItem(card.getAttribute('data-item-codigo'));" in html
    assert "fetch(`/itens/api/${encodeURIComponent(codigo)}/ficha`" in html
    assert "Onde foi instalado" in html and "Notas fiscais" in html
    # Os scripts da página continuam válidos (node --check), como na Saída.
    node = next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)
    if node is None:
        pytest.skip("Node não instalado")
    for indice, script in enumerate(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)):
        arquivo = tmp_path / f"s{indice}.js"
        arquivo.write_text(script, encoding="utf-8")
        resultado = subprocess.run([str(node), "--check", str(arquivo)], capture_output=True, text=True)
        assert resultado.returncode == 0, resultado.stderr[:500]


# ---------- saldo do item pela contagem física (formulário de edição) ----------

def _form(admin: bool, pode_ajustar: bool = False):
    from types import SimpleNamespace

    from test_nf_index_template_render import _ambiente

    app, chamados = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda *a, **k: True
    usuario = SimpleNamespace(is_authenticated=True, is_admin=admin, pode_ajustar_estoque=pode_ajustar, nome="TESTE")
    with app.test_request_context("/itens/B1/editar"):
        html = app.jinja_env.get_template("inventory/form.html").render(
            item={"codigo": "B1"}, form_item=SimpleNamespace(codigo="B1", estoque_unidades_soltas=0, tipo_embalagem_novo=None),
            saldo_base=3.0, current_user=usuario)
    return html, chamados


@pytest.mark.parametrize("admin, pode_ajustar, abre", [(True, False, True), (False, True, True), (False, False, False)])
def test_item_balance_opens_the_physical_count_like_the_withdrawal(admin, pode_ajustar, abre):
    """02/12/2026, pedido do usuário: "PRECISO QUE SALDO DO ITEM FIQUE EDITÁVEL! OU APLIQUE O MESMO ESQUEMA QUE COLOCAMOS
    EM RETIRADA". O saldo abre a Contagem física (administrador ou "Pode alterar o estoque"); os demais só veem."""
    html, chamados = _form(admin, pode_ajustar)
    assert chamados == [], sorted(set(chamados))
    assert ('data-contar-codigo="B1"' in html) is abre
    assert ('type="button" data-contar-saldo' in html) is abre
    assert "window.galintTryOpenStockCountModal(codigo, { voltarParaBusca: false });" in html
    assert 'id="saldo-item-campos" data-rascunho-ignorar' in html  # o rascunho não devolve saldo velho
