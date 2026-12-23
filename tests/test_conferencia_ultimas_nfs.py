"""Conferência física: depois de achar o item, as últimas NFs de entrada dele (15/12/2026).

Pedido do usuário: "coloque na conferência, após achar o item, as últimas NFs de entrada do item em
questão". Antes o modal mostrava só foto e saldo, e para saber de onde veio o material da prateleira
era preciso sair da conferência e abrir Documentos Fiscais.

A lista sai do `stock_count_service`, que é o ponto comum do site e do app: o que mudar aqui vale nos
dois. Aqui: um item em 4 NFs (uma delas sem data de recebimento) e um item sem nenhuma entrada.
"""
from datetime import date

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem, Item
from galint_flask.services import stock_count_service

COM_NF = "7898322648313"   # FITA ISOLANTE: 4 NFs
SEM_NF = "7898322649999"   # item cadastrado à mão, nunca entrou por documento


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="conferencia", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Item(codigo_item=COM_NF, descricao="FITA ISOLANTE 20M", unidade="Unidade", categoria="Material Elétrico",
                 setor="ALMOXARIFADO"),
            Item(codigo_item=SEM_NF, descricao="PLUG FÊMEA 20A", unidade="Unidade", categoria="Material Elétrico",
                 setor="ALMOXARIFADO"),
        ])
        db.session.flush()
        # Fora de ordem de propósito: a lista tem que ordenar pela data, não pela ordem do cadastro.
        for numero, recebimento, quantidade, unidade, fornecedor in (
            ("617377", date(2026, 2, 3), 10, "Unidade", "Casa do Eletricista"),
            ("700112", date(2026, 6, 10), 1.5, "Rolo", "Ferragem Central"),
            ("621600", date(2026, 1, 10), 4, "Unidade", None),
            ("655000", date(2026, 4, 20), 2, "Unidade", "Depósito Norte"),
        ):
            documento = DocumentoEntradaEstoque(
                tipo_documento="nf",
                numero_documento=numero,
                data_emissao=recebimento,
                data_recebimento=recebimento,
                fornecedor_nome=fornecedor,
            )
            db.session.add(documento)
            db.session.flush()
            db.session.add(DocumentoEntradaEstoqueItem(
                documento_id=documento.id_documento,
                codigo_item=COM_NF,
                quantidade=quantidade,
                unidade_quantidade=unidade,
            ))
        db.session.commit()
        yield app
        db.session.remove()


def test_lista_as_ultimas_nfs_da_mais_nova_para_a_mais_antiga(app):
    with app.app_context():
        entradas = stock_count_service.ultimas_entradas(COM_NF)

        assert [nf["numero"] for nf in entradas] == ["700112", "655000", "617377"]
        assert len(entradas) == stock_count_service.ULTIMAS_NFS_LIMITE  # a 4ª (621600) fica de fora


def test_cada_linha_traz_data_quantidade_e_fornecedor_prontos_para_a_tela(app):
    with app.app_context():
        primeira = stock_count_service.ultimas_entradas(COM_NF)[0]

        assert primeira["data_display"] == "10/06/2026"
        assert primeira["data"] == "2026-06-10"
        assert primeira["quantidade_display"] == "1,5 Rolo"  # sem zeros à toa e com a unidade da NF
        assert primeira["fornecedor"] == "Ferragem Central"
        assert primeira["tipo_documento"] == "nf"


def test_item_sem_nenhuma_entrada_nao_quebra_a_conferencia(app):
    with app.app_context():
        assert stock_count_service.ultimas_entradas(SEM_NF) == []
        assert stock_count_service.ultimas_entradas("") == []


def test_documento_sem_data_de_recebimento_usa_a_emissao(app):
    with app.app_context():
        documento = DocumentoEntradaEstoque(
            tipo_documento="cupom",
            numero_documento="999999",
            data_emissao=date(2026, 12, 1),
            data_recebimento=None,
        )
        db.session.add(documento)
        db.session.flush()
        db.session.add(DocumentoEntradaEstoqueItem(documento_id=documento.id_documento, codigo_item=COM_NF,
                                                   quantidade=3, unidade_quantidade="Unidade"))
        db.session.commit()

        primeira = stock_count_service.ultimas_entradas(COM_NF)[0]
        assert primeira["numero"] == "999999" and primeira["data_display"] == "01/12/2026"
        assert primeira["tipo_documento"] == "cupom"


def _snapshot_fixo(monkeypatch, descricao: str) -> None:
    monkeypatch.setattr(
        stock_count_service.inventory_service,
        "get_stock_count_snapshot",
        lambda codigo: {
            "codigo": COM_NF,
            "descricao": descricao,
            "unidade": "Unidade",
            "saldo_exibido": 7.0,
            "saldo_display": "7 unidades",
            "pre_cadastro_pendente": False,
            "admin_balance_input": {"supports_packaging": False},
        },
    )


def test_snapshot_da_contagem_leva_as_nfs_para_o_site_e_para_o_app(app, monkeypatch):
    """O modal do site e a tela do app leem o mesmo snapshot: as NFs têm que vir nele."""
    with app.app_context():
        item = db.session.get(Item, COM_NF)
        _snapshot_fixo(monkeypatch, item.descricao)

        payload = stock_count_service.item_snapshot(item)

        assert [nf["numero"] for nf in payload["ultimas_nfs"]] == ["700112", "655000", "617377"]
        assert payload["saldo_display"] == "7 unidades"  # o resto do snapshot continua igual


def test_falha_ao_buscar_as_nfs_nao_derruba_a_conferencia(app, monkeypatch):
    """A lista de NFs é um extra: quem está com o material na mão precisa do saldo e da foto.

    Erro que originou (15/12/2026): na primeira versão a consulta das NFs ficou dentro do snapshot sem
    proteção e qualquer falha dela virava HTTP 500 na conferência inteira, site e app.
    """
    with app.app_context():
        item = db.session.get(Item, COM_NF)
        _snapshot_fixo(monkeypatch, item.descricao)

        def explode(*args, **kwargs):
            raise RuntimeError("banco fora do ar")

        monkeypatch.setattr(stock_count_service, "ultimas_entradas", explode)

        payload = stock_count_service.item_snapshot(item)

        assert payload["ultimas_nfs"] == []
        assert payload["saldo_display"] == "7 unidades"


def test_varios_itens_numa_consulta_so_dao_a_mesma_lista(app):
    """Relatório da categoria em imagem (23/12/2026, "coloque numero das NF e chave de acesso!!!"): as NFs de todos
    os itens saem de uma consulta; a lista de cada um tem que ser a mesma da conferência."""
    with app.app_context():
        varios = stock_count_service.ultimas_entradas_de_varios([COM_NF, SEM_NF, "", COM_NF])

        assert varios[COM_NF] == stock_count_service.ultimas_entradas(COM_NF)
        assert varios[SEM_NF] == []
        assert "" not in varios
        assert stock_count_service.ultimas_entradas_de_varios([]) == {}
        assert [nf["numero"] for nf in stock_count_service.ultimas_entradas_de_varios([COM_NF], limite=1)[COM_NF]] == ["700112"]
