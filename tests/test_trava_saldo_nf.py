"""Trava do saldo pela NF (23/12/2026).

"o que for cadastrado via NF é a quantidade que tem que ser em editar item ... se tentarmos colocar um valor maior ou
menor <10, >10 o sistema busca na NF se a quantidade bate" e "depois que salva é só retirada e devolução que muda alguma
coisa." Aqui: um item que entrou por NF (10), teve retirada (-3) e devolução (+1); um ajuste manual depois da NF não
conta para o saldo pela NF; correção de defeito do sistema conta; item sem documento não tem trava.
"""
from datetime import date, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import DocumentoEntradaEstoque, DocumentoEntradaEstoqueItem, Item, StockMovement
from galint_flask.services import trava_saldo_nf

COM_NF = "7894174232236"
SEM_NF = "7890000000001"
INICIO = datetime(2026, 12, 16, 15, 0)


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _mov(codigo, tipo, quantidade, referencia, minutos, **meta):
    db.session.add(StockMovement(product_id=codigo, movement_type=tipo, quantity_base=quantidade, unit_base="un",
                                 reference_type=referencia, reference_id=None, metadata_json=meta,
                                 created_at=INICIO + timedelta(minutes=minutos)))


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="trava", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Item(codigo_item=COM_NF, descricao="TECHPLUS TOP 1000 18KG", unidade="Unidade", categoria="Material Construção",
                 setor="ALMOXARIFADO"),
            Item(codigo_item=SEM_NF, descricao="ITEM SEM NF", unidade="Unidade", categoria="Material Construção",
                 setor="ALMOXARIFADO"),
        ])
        documento = DocumentoEntradaEstoque(tipo_documento="nf", numero_documento="1174857", data_emissao=date(2026, 12, 15),
                                            data_recebimento=date(2026, 12, 16))
        db.session.add(documento)
        db.session.flush()
        db.session.add(DocumentoEntradaEstoqueItem(documento_id=documento.id_documento, codigo_item=COM_NF, quantidade=10,
                                                   unidade_quantidade="unidade"))
        _mov(COM_NF, "entrada", 10, "entrada_documento_item", 0)
        _mov(COM_NF, "saida", -3, "movements_saida_multipla", 10)
        _mov(COM_NF, "devolucao", 1, "api_mobile_devolver", 20)
        _mov(SEM_NF, "ajuste", 4, "admin_balance_override", 0, reason="Contagem física")
        db.session.commit()
        yield app
        db.session.remove()


def test_saldo_pela_nf_soma_entrada_retirada_e_devolucao(app):
    with app.app_context():
        contas = trava_saldo_nf.saldo_pela_nf(COM_NF)
        assert contas["saldo"] == 8 and contas["entradas"] == 10 and contas["retiradas"] == -3 and contas["devolucoes"] == 1
        assert trava_saldo_nf.saldo_pela_nf(SEM_NF) is None  # nunca entrou por documento: sem trava


def test_valor_que_nao_bate_com_a_nf_e_recusado_com_o_motivo(app):
    with app.app_context():
        with pytest.raises(ValueError) as erro:
            trava_saldo_nf.conferir(COM_NF, 90, 8)
        mensagem = str(erro.value)
        assert mensagem.startswith("NÃO ALTERADO: NF 1174857 DE 16/12/2026")
        assert "PELA NF O SALDO É 8" in mensagem and "SÓ RETIRADA E DEVOLUÇÃO MUDAM O SALDO." in mensagem
        with pytest.raises(ValueError):
            trava_saldo_nf.conferir(COM_NF, 7, 8)  # menor também


def test_valor_igual_ao_atual_ou_ao_da_nf_passa(app):
    with app.app_context():
        trava_saldo_nf.conferir(COM_NF, 8, 8)
        trava_saldo_nf.conferir(SEM_NF, 50, 4)  # sem NF, o ajuste segue como antes


def test_ajuste_manual_depois_da_nf_nao_conta_e_correcao_do_sistema_conta(app):
    with app.app_context():
        _mov(COM_NF, "ajuste", 82, "admin_balance_override", 30, reason="Contagem física pelo modal de código de barras")
        _mov(COM_NF, "ajuste", -1, "correcao_saida_dobrada", 40, reason="saida_dobrada")
        db.session.commit()

        contas = trava_saldo_nf.saldo_pela_nf(COM_NF)
        assert contas["saldo"] == 7 and contas["ajustes_manuais"] == 82
        trava_saldo_nf.conferir(COM_NF, 89, 89)  # o que já está gravado não é recusado
        trava_saldo_nf.conferir(COM_NF, 7, 89)  # volta ao que a NF diz
        with pytest.raises(ValueError):
            trava_saldo_nf.conferir(COM_NF, 50, 89)


def test_contagem_pelo_site_ou_app_e_recusada_antes_de_gravar(app):
    """O mesmo caminho do Editar item (Ajustar quantidade), do modal da contagem e da conferência do app."""
    from galint_flask.services import stock_count_service

    with app.app_context():
        antes = StockMovement.query.filter_by(product_id=COM_NF).count()
        with pytest.raises(stock_count_service.StockCountError) as erro:
            stock_count_service.apply_count(COM_NF, {"mode": "direct", "quantity": 90}, user_id="1", user_name="TESTE",
                                            source=stock_count_service.SOURCE_WEB_MODAL)
        assert "PELA NF O SALDO É 8" in str(erro.value)
        assert StockMovement.query.filter_by(product_id=COM_NF).count() == antes
