"""BOCAL DE PORCELANA com 2 em estoque e 32 na prateleira (18/12/2026).

A NF 2474603 trazia 2 CAIXAS de 16 bocais por R$ 93,40 e entrou como "2 unidades a R$ 46,70". O saldo ficou 16
vezes menor que o real — e por causa dele foram compradas mais 50 — e o preço de compra do item, usado no valor
do estoque e na projeção, ficou 16 vezes maior.

Aqui: a linha é reconhecida pelo preço por unidade (contra outra nota do mesmo item ou contra o preço pesquisado
nas lojas), a correção põe no estoque o que veio dentro das caixas, acerta o preço da linha e o do item, vale uma
vez só, e o que já entrou convertido ou é caro de verdade fica de fora.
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
    ProductUnit,
    StockBalance,
    StockMovement,
    Usuario,
)

BOCAL = "7898105774222"
LIXA = "7896234510015"
BOMBA = "7891000100103"
SACO = "7891000200204"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="entrada-em-caixa", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add(Usuario(matricula="9001", nome="ADMINISTRADOR", is_admin=True))
        db.session.commit()
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event", staticmethod(lambda *a, **k: None))
        yield app
        db.session.remove()


def _item(codigo, descricao, *, saldo=0.0, preco_compra=None, documento=None, reposicao=None):
    db.session.add(Item(codigo_item=codigo, descricao=descricao, unidade="Unidade", categoria="Material Elétrico",
                        setor="ALMOXARIFADO", preco_compra_unitario=preco_compra, preco_compra_unitario_base=preco_compra,
                        preco_compra_documento=documento, preco_compra_fator_base=1.0 if preco_compra else None,
                        preco_reposicao_unitario_base=reposicao))
    db.session.add(ProductUnit(product_id=codigo, unit_code="unidade", unit_label="Unidade", dimension="unit", is_base=True, active=True))
    db.session.add(StockBalance(product_id=codigo, quantity_base=saldo, read_model_ready=True))


def _nota(id_documento, numero, *, data=date(2026, 9, 4), fornecedor="FERRAGENS KING OURO"):
    db.session.add(DocumentoEntradaEstoque(id_documento=id_documento, numero_documento=numero, tipo_documento="nf",
                                           data_emissao=data, data_recebimento=data, fornecedor_nome=fornecedor,
                                           movimenta_estoque=True))


def _linha(id_linha, documento_id, codigo, *, quantidade, unidade="unidade", base=None, unitario=None, total=None):
    db.session.add(DocumentoEntradaEstoqueItem(
        id_documento_item=id_linha, documento_id=documento_id, codigo_item=codigo, quantidade=quantidade,
        unidade_quantidade=unidade, quantidade_base=quantidade if base is None else base,
        valor_unitario=unitario, valor_total=total if total is not None else (unitario or 0) * quantidade,
        status_processamento="processado"))


def _como_em_producao():
    """O bocal como estava no banco em 18/12/2026, mais os vizinhos que NÃO podem virar suspeita."""
    _item(BOCAL, "BOCAL DE PORCELANA", saldo=2.0, preco_compra=46.7, documento="2474603", reposicao=2.92)
    _item(LIXA, "LIXA A180", saldo=37.0)
    _item(BOMBA, "BOMBA PF-17 CV2.0", saldo=0.0)
    _item(SACO, "SACO LIXO 200 LITROS", saldo=9597.0)
    _nota(215, "2474603")
    _nota(214, "2474594")
    _nota(300, "127455", data=date(2026, 12, 2), fornecedor="HIMATER")
    _nota(301, "7186", data=date(2026, 6, 16), fornecedor="CASA DA VASSOURA")
    # o caso: 2 caixas de 16 lançadas como 2 unidades
    _linha(839, 215, BOCAL, quantidade=2, unitario=46.7, total=93.4)
    # a lixa tem outra nota com o preço de uma lixa só: a referência vem da própria casa
    _linha(840, 214, LIXA, quantidade=2, unitario=26.33, total=52.66)
    _linha(841, 300, LIXA, quantidade=10, unitario=1.59, total=15.9)
    # bomba: cara de verdade, uma nota só e nenhuma referência -> não pode virar suspeita
    _linha(842, 300, BOMBA, quantidade=1, unitario=1816.0, total=1816.0)
    # saco de lixo: entrou convertido (80 fardos = 8000 sacos) -> já está certo
    _linha(843, 301, SACO, quantidade=80, unidade="fardo", base=8000, unitario=52.78, total=4222.4)
    db.session.commit()


def _saldo(codigo):
    from galint_flask.services.balance_provider import balance_provider

    return float(balance_provider.get_balance(codigo).quantity_base)


def test_a_nf_do_bocal_aparece_com_a_caixa_de_16(app):
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    achados = {a["codigo"]: a for a in entrada_em_caixa.analisar()}

    bocal = achados[BOCAL]
    assert (bocal["por_caixa"], bocal["quantidade_corrigida"], bocal["faltando"]) == (16, 32, 30)
    assert (bocal["preco_por_unidade"], bocal["preco_corrigido"]) == (46.7, 2.92)
    assert bocal["documento"] == "2474603"
    assert bocal["referencia_veio_de"] == "preço pesquisado nas lojas"


def test_a_referencia_pode_vir_de_outra_nota_do_mesmo_item(app):
    """A lixa não tem preço pesquisado: a prova vem da nota em que ela custou R$ 1,59."""
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    lixa = next(a for a in entrada_em_caixa.analisar() if a["codigo"] == LIXA)
    assert (lixa["linha_id"], lixa["por_caixa"], lixa["faltando"]) == (840, 16, 30)
    assert lixa["referencia_veio_de"] == "outras notas deste item"


def test_item_caro_de_verdade_e_entrada_ja_convertida_ficam_de_fora(app):
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    codigos = {a["codigo"] for a in entrada_em_caixa.analisar()}
    assert BOMBA not in codigos, "bomba de R$ 1.816 a unidade não é caixa"
    assert SACO not in codigos, "o fardo de sacos já entrou convertido"
    assert codigos == {BOCAL, LIXA}


def test_corrigir_poe_as_30_unidades_no_estoque_e_acerta_os_precos(app):
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    assert _saldo(BOCAL) == pytest.approx(2)

    resultado = entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    assert (resultado["saldo_antes"], resultado["saldo_depois"]) == (2, 32)
    assert resultado["quantidade_corrigida"] == 32
    assert _saldo(BOCAL) == pytest.approx(32)

    linha = db.session.get(DocumentoEntradaEstoqueItem, 839)
    assert (linha.quantidade, linha.quantidade_base) == (2, 32), "a nota continua dizendo 2 caixas"
    assert linha.valor_unitario_base == pytest.approx(2.9187, abs=1e-4)

    item = db.session.get(Item, BOCAL)
    # 23/12/2026: o preço de compra também vira o de uma unidade. Antes ficava R$ 46,70 marcado como de uma unidade
    # (fator 16 só no base), e a listagem do estoque refazia o base com ele (test_o_preco_corrigido_nao_volta...).
    assert item.preco_compra_unitario_base == pytest.approx(2.9187, abs=1e-4)
    assert item.preco_compra_unitario == pytest.approx(2.9187, abs=1e-4)
    assert item.preco_compra_fator_base == 1

    movimento = StockMovement.query.filter_by(product_id=BOCAL, reference_type=entrada_em_caixa.REFERENCIA).one()
    assert float(movimento.quantity_base) == 30
    assert movimento.reference_id == "839"
    assert "2474603" in str(movimento.metadata_json.get("observacao"))


def test_a_mesma_linha_nao_e_corrigida_duas_vezes(app):
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")

    # some da lista por dois caminhos: a linha passou a ter conversão e o preço por unidade virou R$ 2,92
    assert BOCAL not in entrada_em_caixa.resumo_por_item()
    assert 839 not in {a["linha_id"] for a in entrada_em_caixa.analisar()}

    # e, se alguém desfizer a conversão na mão, a marca da correção ainda barra a segunda vez
    linha = db.session.get(DocumentoEntradaEstoqueItem, 839)
    linha.quantidade_base = 2
    db.session.commit()
    assert next(a for a in entrada_em_caixa.analisar() if a["linha_id"] == 839)["corrigida"] is True
    assert BOCAL not in entrada_em_caixa.resumo_por_item()
    with pytest.raises(ValueError, match="já foi corrigida"):
        entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    assert _saldo(BOCAL) == pytest.approx(32)


def test_preco_so_um_pouco_acima_nao_vira_caixa(app):
    """Nota mais cara que a outra é negociação, não embalagem: só vira suspeita a partir de 2,5x."""
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    _linha(850, 300, BOCAL, quantidade=5, unitario=5.2, total=26.0)  # vira a referência do bocal
    db.session.commit()

    achados = {a["codigo"]: a for a in entrada_em_caixa.analisar()}
    assert achados[BOCAL]["razao"] == pytest.approx(46.7 / 5.2, abs=0.01)
    assert BOCAL in achados, "46,70 contra 5,20 ainda é caixa (9x)"

    db.session.delete(db.session.get(DocumentoEntradaEstoqueItem, 850))
    _linha(851, 300, BOCAL, quantidade=5, unitario=23.0, total=115.0)  # 46,70 / 23,00 = 2,03
    db.session.commit()
    assert BOCAL not in {a["codigo"] for a in entrada_em_caixa.analisar()}


def test_preco_do_item_nao_e_trocado_por_nota_que_nao_o_gravou(app):
    """Se o preço de compra do item veio de outra nota, a correção não passa por cima dele."""
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    item = db.session.get(Item, BOCAL)
    item.preco_compra_documento = "9999"
    item.preco_compra_unitario_base = 3.5
    db.session.commit()

    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    assert db.session.get(Item, BOCAL).preco_compra_unitario_base == 3.5
    assert db.session.get(DocumentoEntradaEstoqueItem, 839).valor_unitario_base == pytest.approx(2.9187, abs=1e-4)


def _cabe_nas_colunas(modelo, linhas):
    """O SQLite não confere o tamanho do texto; o PostgreSQL recusa (StringDataRightTruncation)."""
    for linha in linhas:
        for coluna in modelo.__table__.columns:
            tamanho = getattr(coluna.type, "length", None)
            valor = getattr(linha, coluna.key, None)
            if tamanho and isinstance(valor, str):
                assert len(valor) <= tamanho, f"{modelo.__tablename__}.{coluna.key} = {valor!r} passa de {tamanho}"


def test_a_correcao_cabe_nas_colunas_do_postgres(app):
    """Em 27/11/2026 o primeiro CORRIGIR da saída em dobro falhou no PostgreSQL: operation_logs.source tem 20."""
    from galint_flask.models import OperationLog
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    _cabe_nas_colunas(OperationLog, OperationLog.query.all())
    _cabe_nas_colunas(StockMovement, StockMovement.query.filter_by(reference_type=entrada_em_caixa.REFERENCIA).all())
    assert {log.source for log in OperationLog.query.all()} >= {entrada_em_caixa.FONTE}


def test_trocar_o_numero_por_caixa_lanca_so_a_diferenca(app):
    """18/12/2026: a conta do preço indicava 16 por caixa e a caixa do bocal era de 25. Quem tem a embalagem na
    mão é quem sabe, então o número pode ser trocado — e a segunda correção lança 18, não 50 de novo."""
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    assert _saldo(BOCAL) == pytest.approx(32)

    resultado = entrada_em_caixa.corrigir_linha(839, por_caixa=25, matricula="9001")
    assert (resultado["saldo_antes"], resultado["saldo_depois"]) == (32, 50)
    assert resultado["quantidade_corrigida"] == 50

    correcoes = StockMovement.query.filter_by(product_id=BOCAL, reference_type=entrada_em_caixa.REFERENCIA).order_by(StockMovement.id).all()
    assert [float(m.quantity_base) for m in correcoes] == [30, 18], "a segunda vez põe só o que faltava"
    assert "antes 16 por caixa" in str(correcoes[-1].metadata_json.get("observacao"))

    linha = db.session.get(DocumentoEntradaEstoqueItem, 839)
    assert (linha.quantidade_base, linha.fator_preco_base) == (50, 25)
    assert linha.valor_unitario_base == pytest.approx(93.4 / 50, abs=1e-4)
    assert db.session.get(Item, BOCAL).preco_compra_unitario_base == pytest.approx(93.4 / 50, abs=1e-4)


def test_a_nota_que_entra_com_preco_de_caixa_avisa_na_hora(app):
    """A NF do bocal entrou calada em setembro e o erro só apareceu em dezembro, na contagem da prateleira."""
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    aviso = entrada_em_caixa.aviso_da_linha(839)
    assert aviso is not None
    assert "BOCAL DE PORCELANA" in aviso
    assert "R$ 46.70" in aviso.replace(",", ".")
    assert "R$ 2.92" in aviso.replace(",", ".")
    assert "CAIXA DE 16" in aviso and "SÃO 32" in aviso

    assert entrada_em_caixa.aviso_da_linha(842) is None, "bomba cara de verdade não avisa nada"
    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    assert entrada_em_caixa.aviso_da_linha(839) is None, "depois de corrigida, a linha para de avisar"


def test_caixa_tem_de_ter_pelo_menos_duas_unidades(app):
    from galint_flask.services import entrada_em_caixa

    _como_em_producao()
    with pytest.raises(ValueError, match="pelo menos 2"):
        entrada_em_caixa.corrigir_linha(839, por_caixa=1, matricula="9001")
    assert _saldo(BOCAL) == pytest.approx(2)


def test_o_preco_corrigido_nao_volta_na_listagem(app):
    """23/12/2026: a listagem do estoque roda a conciliação de preços em cada item e grava. Com o preço de compra
    ainda em R$ 46,70 "por unidade", ela refazia o base com ele e o preço da caixa voltava."""
    from galint_flask.services import entrada_em_caixa
    from galint_flask.services.inventory import _reconcile_normalized_item_prices

    _como_em_producao()
    entrada_em_caixa.corrigir_linha(839, por_caixa=16, matricula="9001")
    item = db.session.get(Item, BOCAL)
    _reconcile_normalized_item_prices(item)
    assert item.preco_compra_unitario_base == pytest.approx(2.9187, abs=1e-4)


BUCHA_8 = "228928819027"
BUCHA_10 = "231905071424"


def _nf_115725():
    """As BUCHAS da NF 115725 como estavam em 23/12/2026: a 8 só documentou a entrada de 28/07 ("Já estava no
    estoque"), a 10 entrou com +2 pela própria linha. As duas com o preço do pacote como preço de uma bucha."""
    _item(BUCHA_8, "BUCHA 8", saldo=711.0, preco_compra=31.9, documento="115725")
    _item(BUCHA_10, "BUCHA 10", saldo=604.0, preco_compra=24.99, documento="115725")
    _nota(330, "NOTA INTERNA", data=date(2026, 7, 28), fornecedor="")
    _nota(331, "115725", data=date(2026, 2, 25), fornecedor="OBRAMAX")
    _linha(715, 330, BUCHA_8, quantidade=780, unitario=0.07)
    db.session.flush()
    antiga = StockMovement(product_id=BUCHA_8, movement_type="entrada", quantity_base=780, reference_type="entrada_documento_item",
                           reference_id="715")
    propria = StockMovement(product_id=BUCHA_10, movement_type="entrada", quantity_base=2, reference_type="entrada_documento_item",
                            reference_id="1142")
    db.session.add_all([antiga, propria])
    db.session.flush()
    db.session.add(DocumentoEntradaEstoqueItem(
        id_documento_item=1141, documento_id=331, codigo_item=BUCHA_8, quantidade=2, unidade_quantidade="unidade",
        quantidade_base=2, valor_unitario=31.9, valor_total=63.8, status_processamento="processado",
        descricao_nf="BUCHA PLASTICA CABA 8MM 500PC GRANEL", stock_movement_id=antiga.id,
        observacao="Já estava no estoque: entrada de 28/07/2026."))
    db.session.add(DocumentoEntradaEstoqueItem(
        id_documento_item=1142, documento_id=331, codigo_item=BUCHA_10, quantidade=2, unidade_quantidade="unidade",
        quantidade_base=2, valor_unitario=24.99, valor_total=49.98, status_processamento="processado",
        descricao_nf="BUCHA PLASTICA CABA 10MM 250PC GRANEL", stock_movement_id=propria.id))
    db.session.commit()


def test_a_descricao_da_nf_diz_o_tamanho_do_pacote(app):
    """A conta dos preços não achava a BUCHA 10 (R$ 24,99 ÷ R$ 0,07 = 357, longe de 250 e de 500); "250PC" na NF acha."""
    from galint_flask.services import entrada_em_caixa

    _nf_115725()
    achados = {a["linha_id"]: a for a in entrada_em_caixa.analisar()}
    dez = achados[1142]
    assert (dez["por_caixa"], dez["referencia_veio_de"], dez["somou_no_estoque"], dez["faltando"]) == (250, "descrição da NF", True, 498)
    oito = achados[1141]
    assert (oito["por_caixa"], oito["somou_no_estoque"], oito["faltando"]) == (500, False, 0)


def test_linha_que_ja_estava_no_estoque_so_acerta_o_preco(app):
    """Corrigir a BUCHA 8 pondo 998 buchas no estoque criaria mercadoria que nunca chegou: a linha só documentou."""
    from galint_flask.services import entrada_em_caixa
    from galint_flask.services.inventory import _reconcile_normalized_item_prices

    _nf_115725()
    resultado = entrada_em_caixa.corrigir_linha(1141, por_caixa=500, matricula="9001")
    assert (resultado["saldo_antes"], resultado["saldo_depois"]) == (711, 711)
    assert not StockMovement.query.filter_by(product_id=BUCHA_8, reference_type=entrada_em_caixa.REFERENCIA).count()

    linha = db.session.get(DocumentoEntradaEstoqueItem, 1141)
    assert (linha.quantidade, linha.quantidade_base) == (2, 1000)
    assert linha.valor_unitario_base == pytest.approx(0.0638)
    assert "SÓ O PREÇO" in linha.observacao and "Já estava no estoque" in linha.observacao

    item = db.session.get(Item, BUCHA_8)
    _reconcile_normalized_item_prices(item)
    assert (item.preco_compra_unitario, item.preco_compra_unitario_base) == (pytest.approx(0.0638), pytest.approx(0.0638))
