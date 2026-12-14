"""Saída de item em grupo: saldo das NFs somado numa linha só e baixa do mais antigo primeiro (14/12/2026).

Pedido do usuário: "o item está em grupo, o saldo dos 2 itens das NFs distintas tem que ser somado e mostrado
como se fosse uma NF" e "tem 3 no total com as duas NFs e o pedido de saída é 3: coloco 3 e saem as três,
1 de uma NF e 2 da outra". Antes, cada NF era um item separado na busca da saída e era preciso dar saída duas
vezes no mesmo material.

Aqui: PLUG FÊMEA 20A em duas NFs — 1 unidade na NF mais antiga (621600) e 2 na mais nova (700112).
"""
from datetime import date

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import (
    DocumentoEntradaEstoque,
    DocumentoEntradaEstoqueItem,
    Item,
    ItemGrupo,
    ItemGrupoMembro,
)
from galint_flask.services import item_grupo_service

ANTIGO = "7898322648313"   # NF 621600, 1 unidade — sai primeiro
NOVO = "7898322649999"     # NF 700112, 2 unidades
NOME = "PLUG FÊMEA 20A"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="grupo", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Item(codigo_item=ANTIGO, descricao=NOME, unidade="Unidade", categoria="Material Elétrico",
                 setor="ALMOXARIFADO", marca="ILUMI"),
            Item(codigo_item=NOVO, descricao=NOME, unidade="Unidade", categoria="Material Elétrico",
                 setor="ALMOXARIFADO", marca="TRAMONTINA"),
        ])
        db.session.flush()
        for numero, codigo, recebimento in (
            ("621600", ANTIGO, date(2026, 1, 10)),
            ("700112", NOVO, date(2026, 6, 10)),
        ):
            documento = DocumentoEntradaEstoque(tipo_documento="nf", numero_documento=numero,
                                                data_emissao=recebimento, data_recebimento=recebimento)
            db.session.add(documento)
            db.session.flush()
            db.session.add(DocumentoEntradaEstoqueItem(documento_id=documento.id_documento, codigo_item=codigo,
                                                       quantidade=1))
        grupo = ItemGrupo(nome=NOME, unidade="Unidade")
        grupo.membros = [ItemGrupoMembro(codigo_item=ANTIGO), ItemGrupoMembro(codigo_item=NOVO)]
        db.session.add(grupo)
        db.session.commit()

        # O motor de saldo não é o que está em teste aqui: 1 na NF antiga, 2 na nova.
        saldos = {ANTIGO: 1.0, NOVO: 2.0}
        monkeypatch.setattr(item_grupo_service, "_saldo", lambda item: saldos.get(item.codigo_item, 0.0))
        app.saldos = saldos
        app.grupo_id = grupo.id
        yield app
        db.session.remove()


def test_grupo_soma_o_saldo_das_duas_nfs_e_ordena_do_mais_antigo(app):
    with app.app_context():
        info = item_grupo_service.groups_for_codes([ANTIGO])
        grupo = info["grupos"][app.grupo_id]

        assert grupo["saldo_total"] == 3.0  # 1 + 2, como se fosse uma NF só
        assert grupo["ordem"] == [ANTIGO, NOVO]  # mais antigo (NF 621600) primeiro
        assert info["por_codigo"] == {ANTIGO: app.grupo_id}


def test_busca_da_saida_mostra_uma_linha_so_com_o_saldo_somado(app):
    """Os dois itens do grupo viram UMA linha com o saldo somado (antes vinham duas, com 1 e 2)."""
    from galint_flask.services import item_lookup_service

    with app.app_context():
        resultados = [
            {"codigo": ANTIGO, "descricao": NOME, "saldo": 1.0, "saldo_display": "1 unidade"},
            {"codigo": NOVO, "descricao": NOME, "saldo": 2.0, "saldo_display": "2 unidades"},
        ]
        juntados = item_lookup_service.juntar_grupos(resultados)

        assert len(juntados) == 1
        linha = juntados[0]
        assert linha["saldo"] == 3.0 and linha["saldo_unidades_total"] == 3.0
        assert linha["grupo_id"] == app.grupo_id and linha["grupo_itens"] == 2
        assert linha["descricao"] == NOME
        assert "saldo_display" not in linha  # a tela refaz pelo saldo somado


def test_saida_de_3_sai_1_de_uma_nf_e_2_da_outra(app):
    """O exemplo do usuário: pede 3, sai 1 do lote mais antigo e 2 do mais novo."""
    from galint_flask.views.movements import _expandir_saidas_de_grupo

    with app.app_context():
        partes = _expandir_saidas_de_grupo([
            {"codigo": ANTIGO, "quantidade": 3, "grupo_id": app.grupo_id, "observacao": "OBRA"},
        ])

        assert [(parte["codigo"], parte["quantidade"]) for parte in partes] == [(ANTIGO, 1.0), (NOVO, 2.0)]
        assert all(parte["grupo_id"] is None for parte in partes)  # já repartido: não reparte de novo
        assert all(parte["observacao"] == "OBRA" for parte in partes)  # o resto da linha segue junto


def test_sem_saldo_no_grupo_nao_reparte_pela_metade(app):
    """Pedindo mais do que o grupo tem, nada é repartido: a linha original falha com a mensagem de saldo."""
    from galint_flask.views.movements import _expandir_saidas_de_grupo

    with app.app_context():
        partes = _expandir_saidas_de_grupo([
            {"codigo": ANTIGO, "quantidade": 10, "grupo_id": app.grupo_id},
        ])

        assert len(partes) == 1 and partes[0]["quantidade"] == 10
        assert partes[0]["grupo_id"] == app.grupo_id  # não virou baixa parcial


def test_pesquisa_geral_tambem_mostra_o_saldo_somado(app):
    """A busca do topo (com valor e NF) junta o grupo na mesma linha, somando saldo e valor em estoque."""
    from galint_flask.services.general_search_service import general_search_service

    with app.app_context():
        db.session.get(Item, ANTIGO).preco_compra_unitario_base = 7.30
        db.session.get(Item, NOVO).preco_compra_unitario_base = 10.00
        db.session.commit()
        results = [
            {"entity_type": "item", "codigo_item": ANTIGO, "title": NOME, "saldo": 1.0, "valor_estoque": 7.30},
            {"entity_type": "item", "codigo_item": NOVO, "title": NOME, "saldo": 2.0, "valor_estoque": 20.0},
        ]
        juntados = general_search_service._juntar_grupos(results, incluir_valores=True)

        assert len(juntados) == 1
        assert juntados[0]["saldo"] == 3.0
        assert juntados[0]["valor_estoque"] == 27.30  # 1 x 7,30 + 2 x 10,00
        assert juntados[0]["grupo_itens"] == 2


def test_item_fora_de_grupo_segue_igual(app):
    from galint_flask.services import item_lookup_service
    from galint_flask.views.movements import _expandir_saidas_de_grupo

    with app.app_context():
        db.session.add(Item(codigo_item="9999", descricao="FITA", unidade="Unidade", categoria="Material Elétrico",
                            setor="ALMOXARIFADO"))
        db.session.commit()
        sozinho = [{"codigo": "9999", "descricao": "FITA", "saldo": 5.0, "saldo_display": "5 unidades"}]

        assert item_lookup_service.juntar_grupos(sozinho) == sozinho
        assert _expandir_saidas_de_grupo([{"codigo": "9999", "quantidade": 2}]) == [{"codigo": "9999", "quantidade": 2}]
