"""Valor gasto por local no dia (22/12/2026, services/valor_local.py).

Regra do usuário: "ferramentas e materiais que retornam o valor retorna. agora ferramentas que quebram e se perdem o valor
é subtraido. matriais não serão usados novamente". Banco SQLite em memória: nada aqui toca a produção.
"""
from datetime import date, datetime

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, RetiradaFerramenta, Saida
from galint_flask.services import valor_local

DIA = date(2026, 12, 16)


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Item(codigo_item="ALG", descricao="ALGICIDA DE MANUTENÇÃO 1L", setor="PISCINA", categoria="Material Piscina",
                 unidade="Litro", preco_compra_unitario_base=29.0),
            Item(codigo_item="TUBO", descricao="TUBO ESGOTO", setor="HIDRAULICA", categoria="Material Hidráulico",
                 unidade="Metro", preco_reposicao_unitario_base=46.0),
            Item(codigo_item="MART", descricao="MARTELO", setor="FERRAMENTAS", categoria="Ferramentas", preco_compra_unitario_base=33.22),
            Item(codigo_item="SEMPRECO", descricao="SEM PREÇO", setor="X", categoria="Material/Uso geral"),
        ])
        db.session.commit()
        yield app
        db.session.remove()


def _saida(codigo, quantidade, local, quando, matricula="111"):
    saida = Saida(codigo_item=codigo, quantidade=quantidade, local_servico=local, data_saida=quando, matricula=matricula)
    db.session.add(saida)
    db.session.commit()
    return saida


def _evento(tipo, codigo, quantidade, quando, descricao="", matricula="999"):
    db.session.add(InventarioEvento(tipo=tipo, codigo_item=codigo, quantidade=quantidade, data_evento=quando,
                                    descricao=descricao, matricula=matricula))
    db.session.commit()


def test_material_conta_no_local_do_dia_e_o_local_junta_espacos_e_maiusculas(app):
    _saida("ALG", 2, "piscina", datetime(2026, 12, 16, 15, 19))
    _saida("ALG", 1, "  PISCINA ", datetime(2026, 12, 16, 9, 0))
    _saida("TUBO", 3, "BLOCO 4 - CAIXA D'ÁGUA", datetime(2026, 12, 16, 15, 19))
    _saida("ALG", 5, "PISCINA", datetime(2026, 12, 15, 10, 0))  # outro dia
    _saida("SEMPRECO", 4, "PISCINA", datetime(2026, 12, 16, 10, 0))  # sem preço: não soma nada
    assert valor_local.valores_do_dia(DIA) == {"PISCINA": 87.0, "BLOCO 4 - CAIXA D'ÁGUA": 138.0}
    assert valor_local.valores_do_dia(DIA, ["Piscina"]) == {"PISCINA": 87.0}


def test_ferramenta_que_sai_nao_conta_porque_volta(app):
    _saida("MART", 1, "BLOCO 9 - 405", datetime(2026, 12, 16, 15, 19))
    assert valor_local.valores_do_dia(DIA) == {}


def test_material_devolvido_devolve_o_valor_a_saida_de_origem(app):
    _saida("ALG", 2, "PISCINA", datetime(2026, 12, 16, 8, 0), matricula="8674570533699")
    _saida("ALG", 3, "JARDINS", datetime(2026, 12, 16, 9, 0), matricula="5555")
    _evento("devolucao_material", "ALG", 1, datetime(2026, 12, 16, 11, 36),
            "Devolução de Material: ALGICIDA | Devolvido: 1 L | Retirado por: MARCELO (Mat. 8674570533699) | Devolvido por")
    assert valor_local.valores_do_dia(DIA) == {"PISCINA": 29.0, "JARDINS": 87.0}


def test_devolucao_nao_tira_mais_do_que_saiu_nem_mexe_em_saida_de_outro_dia(app):
    _saida("ALG", 5, "PISCINA", datetime(2026, 12, 15, 10, 0))  # ontem
    _saida("ALG", 2, "PISCINA", datetime(2026, 12, 16, 8, 0))
    _evento("devolucao_material", "ALG", 9, datetime(2026, 12, 16, 12, 0), matricula="111")
    assert valor_local.valores_do_dia(DIA) == {"PISCINA": 0.0}
    assert valor_local.valores_do_dia(date(2026, 12, 15)) == {"PISCINA": 145.0}


def test_ferramenta_quebrada_ou_perdida_conta_no_local_da_retirada(app):
    retirada_antiga = _saida("MART", 1, "BLOCO 9 - 405", datetime(2026, 12, 10, 8, 0))
    _evento("quebra_ferramenta", "MART", 1, datetime(2026, 12, 16, 14, 0), f"Tipo: Quebrada | Motivo: quebrou | saida:{retirada_antiga.id_saida}")
    pelo_modulo = RetiradaFerramenta(codigo_item="MART", matricula="111", quantidade=1, local_servico="SAUNA")
    pelo_modulo.data_retirada = datetime(2026, 12, 1, 8, 0)
    db.session.add(pelo_modulo)
    db.session.commit()
    _evento("quebra_ferramenta", "MART", 1, datetime(2026, 12, 16, 15, 0),
            f"Tipo: Perdida | Motivo: saiu do condominio | retirada_ferramenta:{pelo_modulo.id}")
    _evento("quebra_ferramenta", "MART", 1, datetime(2026, 12, 16, 16, 0), "Tipo: Perdida | Motivo: registro antigo")
    assert valor_local.valores_do_dia(DIA) == {"BLOCO 9 - 405": 33.22, "SAUNA": 33.22}
