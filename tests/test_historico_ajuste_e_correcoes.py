"""Número do ajuste e correções que faltavam no histórico do item (18/12/2026).

BOCAL DE PORCELANA (7898105774222). O usuário contou 32 na prateleira e registrou a contagem; o saldo baixou de 50
para 32. Na aba Histórico a linha saiu como "Ajuste de saldo **+34 UN** — CONTAGEM FÍSICA...: DE 50 PARA 32": um
ajuste que TIROU 18 unidades aparecendo como entrada de 34. Ao ver isso ele respondeu "discordo!!!! tem registro
sim.... e tem erro nas saidas".

Duas causas, as duas aqui:

1. O número vinha de InventarioEvento.quantidade, que services/inventory.py grava como o delta do saldo LEGADO
   (legacy_delta), enquanto o movimento do razão guarda o delta real (ledger_delta). O legado do bocal estava em -2,
   e 32 - (-2) = 34. No banco de produção eram 209 ajustes com o número errado e 95 com o SINAL TROCADO (o PARAFUSO
   DRYWALL mostrava "+1900" numa baixa de 998.100). O campo gravado não pode mudar de sentido — balance_provider soma
   esses eventos para refazer o saldo legado —, então a tela passa a usar o par "exibido X -> Y" da descrição.

2. A lista do razão só trazia "entrada_documento_item" e "correcao_saida_dobrada", então a correção da entrada em
   caixa (os +30 e +18 que levaram o bocal de 2 a 50) sumia: o histórico pulava da entrada "+2 UN" para o ajuste,
   sem nada que explicasse o salto.
"""
from datetime import datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Entrada, InventarioEvento, Item, Saida, StockBalance, StockMovement, Usuario

BOCAL = "7898105774222"
MATRICULA = "9840737226325"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="bocal", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add(Usuario(matricula=MATRICULA, nome="JEFERSON DOS SANTOS"))
        db.session.add(Item(codigo_item=BOCAL, descricao="BOCAL DE PORCELANA", unidade="Unidade",
                            categoria="Material/Uso geral", setor="ALMOXARIFADO"))
        db.session.add(StockBalance(product_id=BOCAL, quantity_base=31.0, read_model_ready=True))
        db.session.commit()
        from galint_flask.services import notification_router

        monkeypatch.setattr(notification_router.NotificationRouterService, "route_inventory_event",
                            staticmethod(lambda *a, **k: None))
        yield app
        db.session.remove()


def _movimento_de_base():
    """A entrada de 16/03 e uma saída, para que a lista tenha linhas (detalhar só roda se houver movimento)."""
    db.session.add(Entrada(codigo_item=BOCAL, matricula=MATRICULA, quantidade=20.0,
                           data_entrada=datetime(2026, 3, 16, 20, 54)))
    db.session.add(Saida(codigo_item=BOCAL, matricula=MATRICULA, quantidade=6.0,
                         data_saida=datetime(2026, 3, 19, 18, 30)))
    db.session.commit()


def _ajuste_admin(*, gravado, exibido_de, exibido_para, legado_de, ledger_de, quando):
    """O evento como services/inventory.py grava: quantidade = delta do legado, descrição com os quatro saldos."""
    db.session.add(InventarioEvento(
        codigo_item=BOCAL, matricula=MATRICULA, tipo="ajuste_admin_saldo", quantidade=gravado,
        descricao=(f"Ajuste administrativo de saldo [Contagem física pelo modal de código de barras]: "
                   f"exibido {exibido_de:g} -> {exibido_para:g}; legado {legado_de:g} -> {exibido_para:g}; "
                   f"ledger {ledger_de:g} -> {exibido_para:g}; cache {ledger_de:g} -> {exibido_para:g}"),
        data_evento=quando))
    db.session.commit()


def _linhas():
    from galint_flask.services.inventory import inventory_service

    return inventory_service.list_item_movements(BOCAL, limit=20)


def _linha(tipo, *, contendo=None):
    achadas = [m for m in _linhas() if m["tipo"] == tipo
               and (contendo is None or contendo in (m.get("detalhe") or ""))]
    assert achadas, f"nenhuma linha {tipo!r} com {contendo!r} em {[(m['tipo'], m.get('detalhe')) for m in _linhas()]}"
    return achadas[0]


def test_contagem_que_baixou_o_saldo_nao_aparece_como_entrada(app):
    """O caso do bocal: evento gravado com +34 (delta do legado -2 -> 32), saldo foi de 50 para 32."""
    with app.app_context():
        _movimento_de_base()
        _ajuste_admin(gravado=34.0, exibido_de=50, exibido_para=32, legado_de=-2, ledger_de=50,
                      quando=datetime(2026, 12, 18, 9, 41))
        linha = _linha("Ajuste de saldo")
        assert linha["quantidade_texto"] == "-18 UN"
        assert linha["detalhe"] == "CONTAGEM FÍSICA PELO MODAL DE CÓDIGO DE BARRAS: DE 50 PARA 32"


def test_sinal_trocado_do_parafuso_drywall(app):
    """Pior caso de produção (30/11): evento +1900, saldo exibido caiu de 999.970 para 1.870."""
    with app.app_context():
        _movimento_de_base()
        _ajuste_admin(gravado=1900.0, exibido_de=999970, exibido_para=1870, legado_de=-30, ledger_de=999970,
                      quando=datetime(2026, 11, 30, 16, 50))
        assert _linha("Ajuste de saldo")["quantidade_texto"] == "-998100 UN"


def test_ajuste_em_que_os_dois_saldos_batem_continua_igual(app):
    """Quando legado e exibido andam juntos, nada muda: o número já estava certo."""
    with app.app_context():
        _movimento_de_base()
        _ajuste_admin(gravado=-10.0, exibido_de=11, exibido_para=1, legado_de=11, ledger_de=11,
                      quando=datetime(2026, 12, 18, 9, 56))
        assert _linha("Ajuste de saldo")["quantidade_texto"] == "-10 UN"


def test_ajuste_sem_a_descricao_padrao_usa_o_numero_gravado(app):
    """Ajuste antigo, com descrição livre: sem o par "exibido X -> Y" não há o que recalcular."""
    with app.app_context():
        _movimento_de_base()
        db.session.add(InventarioEvento(codigo_item=BOCAL, matricula=MATRICULA, tipo="ajuste_admin_saldo",
                                        quantidade=7.0, descricao="Contagem",
                                        data_evento=datetime(2026, 11, 1, 8, 0)))
        db.session.commit()
        assert _linha("Ajuste de saldo")["quantidade_texto"] == "+7 UN"


def test_ajuste_que_nao_mexeu_no_saldo_exibido_nao_ganha_sinal(app):
    """19/08 do bocal: só o legado mudou (8 -> 6) e o razão já estava em 6; o saldo da tela não se moveu."""
    with app.app_context():
        _movimento_de_base()
        _ajuste_admin(gravado=-2.0, exibido_de=6, exibido_para=6, legado_de=8, ledger_de=6,
                      quando=datetime(2026, 8, 19, 11, 42))
        assert _linha("Ajuste de saldo")["quantidade_texto"] == "0 UN"


def test_devolucao_de_material_nao_e_tocada(app):
    """Só o ajuste administrativo tem os dois deltas; os demais eventos seguem com o número gravado."""
    with app.app_context():
        _movimento_de_base()
        db.session.add(InventarioEvento(codigo_item=BOCAL, matricula=MATRICULA, tipo="devolucao_material",
                                        quantidade=3.0, descricao="Devolução",
                                        data_evento=datetime(2026, 12, 1, 9, 0)))
        db.session.commit()
        assert _linha("Devolução")["quantidade_texto"] == "+3 UN"


def _correcao_do_razao(referencia, quantidade, observacao, quando):
    db.session.add(StockMovement(
        product_id=BOCAL, movement_type="ajuste", quantity_base=quantidade, unit_base="un",
        reference_type=referencia, reference_id="839",
        metadata_json={"source": "entrada_em_caixa", "user_id": MATRICULA, "input_unit": "unidade",
                       "input_quantity": quantidade, "observacao": observacao},
        created_at=quando))
    db.session.commit()


def test_correcao_da_entrada_em_caixa_aparece_no_historico(app):
    """Os +30 e +18 que levaram o bocal de 2 a 50 precisam estar na tela: sem eles o salto fica sem explicação."""
    with app.app_context():
        _movimento_de_base()
        _correcao_do_razao("correcao_entrada_em_caixa", 30.0, "NF 2474603: 2 x 16 por caixa",
                           datetime(2026, 12, 18, 9, 32))
        _correcao_do_razao("correcao_entrada_em_caixa", 18.0, "NF 2474603: 2 x 25 por caixa (antes 16 por caixa)",
                           datetime(2026, 12, 18, 9, 37))
        primeira = _linha("Correção", contendo="2 X 16")
        segunda = _linha("Correção", contendo="2 X 25")
        assert primeira["quantidade_texto"] == "+30 UN"
        assert segunda["quantidade_texto"] == "+18 UN"
        assert segunda["detalhe"] == "NF 2474603: 2 X 25 POR CAIXA (ANTES 16 POR CAIXA)"


def test_saida_em_dobro_continua_na_lista(app):
    """A correção que já aparecia não pode sumir com a mudança."""
    with app.app_context():
        _movimento_de_base()
        db.session.add(StockMovement(
            product_id=BOCAL, movement_type="ajuste", quantity_base=1.0, unit_base="un",
            reference_type="correcao_saida_dobrada", reference_id="14661",
            metadata_json={"source": "saida_dobrada", "user_id": MATRICULA, "input_unit": "un",
                           "input_quantity": 1.0, "observacao": "Saída de 29/04/2026 contada duas vezes"},
            created_at=datetime(2026, 12, 18, 8, 56)))
        db.session.commit()
        assert _linha("Correção", contendo="SAÍDA EM DOBRO")["quantidade_texto"] == "+1 UN"


def test_entrada_da_nf_continua_na_lista(app):
    """A entrada pelo documento fiscal é a outra linha que só existe no razão."""
    with app.app_context():
        _movimento_de_base()
        db.session.add(StockMovement(
            product_id=BOCAL, movement_type="entrada", quantity_base=2.0, unit_base="un",
            reference_type="entrada_documento_item", reference_id="839",
            metadata_json={"source": "documento_fiscal", "user_id": MATRICULA, "input_unit": "unidade",
                           "input_quantity": 2.0, "numero_documento": "2474603"},
            created_at=datetime(2026, 9, 8, 15, 42)))
        db.session.commit()
        assert _linha("Entrada", contendo="NF 2474603")["quantidade_texto"] == "+2 UN"


def _override(quantidade, de, para, quando):
    """Movimento do ajuste administrativo no razão, como services/inventory.py grava."""
    db.session.add(StockMovement(
        product_id=BOCAL, movement_type="ajuste", quantity_base=quantidade, unit_base="un",
        reference_type="admin_balance_override", reference_id=None,
        metadata_json={"source": "admin_balance_portal", "user_id": MATRICULA,
                       "reason": "Contagem física pelo modal de código de barras",
                       "description": (f"Ajuste administrativo de saldo [Contagem física pelo modal de código de barras]: "
                                       f"exibido {de:g} -> {para:g}; legado {para:g} -> {para:g}; "
                                       f"ledger {de:g} -> {para:g}; cache {de:g} -> {para:g}")},
        created_at=quando))
    db.session.commit()


def test_contagem_que_so_mexeu_no_razao_aparece(app):
    """Sem evento (o legado já estava no número contado), a contagem não tinha linha nenhuma — PLUG MACHO 10A, 14/12."""
    with app.app_context():
        _movimento_de_base()
        _override(-20.0, 34, 14, datetime(2026, 12, 14, 16, 0))
        linha = _linha("Ajuste de saldo")
        assert linha["quantidade_texto"] == "-20 UN"
        assert linha["detalhe"] == "CONTAGEM FÍSICA PELO MODAL DE CÓDIGO DE BARRAS: DE 34 PARA 14"


def test_contagem_com_evento_nao_aparece_duas_vezes(app):
    """O evento e o movimento do mesmo instante são a mesma contagem: uma linha só."""
    with app.app_context():
        _movimento_de_base()
        quando = datetime(2026, 12, 18, 9, 41, 14)
        _ajuste_admin(gravado=34.0, exibido_de=50, exibido_para=32, legado_de=-2, ledger_de=50, quando=quando)
        _override(-18.0, 50, 32, quando)
        ajustes = [m for m in _linhas() if m["tipo"] == "Ajuste de saldo"]
        assert [m["quantidade_texto"] for m in ajustes] == ["-18 UN"]


def test_linha_de_nf_excluida_aparece(app):
    """A baixa de uma linha de NF excluída também só existe no razão."""
    with app.app_context():
        _movimento_de_base()
        db.session.add(StockMovement(
            product_id=BOCAL, movement_type="ajuste", quantity_base=-2.0, unit_base="un",
            reference_type="entrada_documento_item_exclusao", reference_id="839",
            metadata_json={"source": "documento_fiscal", "user_id": MATRICULA, "input_unit": "unidade",
                           "input_quantity": 2.0},
            created_at=datetime(2026, 12, 2, 10, 0)))
        db.session.commit()
        assert _linha("Correção", contendo="NF EXCLUÍDA")["quantidade_texto"] == "-2 UN"
