"""Em que a retirada sai: só embalagem, só unidade ou os dois (24/12/2026).

Pedido do usuário, com três prints da Retirada do app e os botões riscados: "quero que remova os botões
marcados com X vermelho. estão retirando errado". SACO LIXO 100 LITROS e PAPEL TOALHA INTERFOLHAS só em
pacote; PAPEL HIGIÊNICO XANDY só em unidade (rolo). O servidor recusa a retirada que não fecha pacotes
inteiros (vale para o app antigo, o site e a retirada assistida). SQLite em memória, sem rota.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, ProductDimension, ProductUnit, ProductUnitConversion
from galint_flask.schema_compat import RUNTIME_SCHEMA_COMPAT_RULES
from galint_flask.services.inventory import MovimentoPayload, inventory_service
from galint_flask.services.sai_em import mensagem_sai_so_em_embalagem, normalizar_sai_em

TABLES = [Item.__table__, ProductUnit.__table__, ProductUnitConversion.__table__, ProductDimension.__table__]
RAIZ = Path(__file__).resolve().parents[1]


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    with app.app_context():
        db.init_app(app)
        db.metadata.create_all(bind=db.engine, tables=TABLES)
        db.session.add_all([
            Item(codigo_item="100L", descricao="SACO LIXO 100 LITROS", categoria="Materiais de Limpeza",
                 unidade="Unidade", setor="Estoque", tipo_embalagem_novo="pacote", unidades_por_embalagem=100,
                 sai_em="embalagem"),
            Item(codigo_item="7898180829107", descricao="PAPEL HIGIÊNICO XANDY", categoria="Materiais de Limpeza",
                 unidade="Unidade", setor="Estoque", tipo_embalagem_novo="caixa", unidades_por_embalagem=24,
                 sai_em="unidade"),
            Item(codigo_item="LUVA", descricao="LUVA LATEX", categoria="Materiais de Limpeza",
                 unidade="Unidade", setor="Estoque", tipo_embalagem_novo="caixa", unidades_por_embalagem=50),
        ])
        db.session.commit()
        yield app
        db.session.remove()
        db.metadata.drop_all(bind=db.engine, tables=TABLES)


def _valida(codigo, quantidade, **extra):
    item = db.session.get(Item, codigo)
    payload = MovimentoPayload(codigo=codigo, quantidade=float(quantidade), canal_saida="materiais", **extra)
    inventory_service.validate_exit_payload_policy(item, payload)


@pytest.mark.parametrize("quantidade, em_embalagens", [(60, None), (60, False), (160, None), (1.5, True)])
def test_so_pacote_recusa_sacos_soltos_com_o_motivo(app, quantidade, em_embalagens):
    with pytest.raises(ValueError) as erro:
        _valida("100L", quantidade, em_embalagens=em_embalagens)
    assert str(erro.value) == "SACO LIXO 100 LITROS SAI SÓ EM PACOTE: 1 PACOTE = 100 UNIDADES."


@pytest.mark.parametrize("quantidade, em_embalagens", [(100, None), (300, None), (2, True)])
def test_so_pacote_aceita_pacotes_inteiros(app, quantidade, em_embalagens):
    _valida("100L", quantidade, em_embalagens=em_embalagens)


def test_so_pacote_nao_trava_a_devolucao(app):
    _valida("100L", 60, em_embalagens=None, is_devolucao=True)


@pytest.mark.parametrize("codigo, quantidade", [("7898180829107", 6), ("7898180829107", 24), ("LUVA", 7)])
def test_so_unidade_e_os_dois_seguem_como_antes(app, codigo, quantidade):
    _valida(codigo, quantidade, em_embalagens=None)


def test_valores_aceitos_e_mensagem():
    assert normalizar_sai_em(" Embalagem ") == "embalagem"
    assert normalizar_sai_em("unidade") == "unidade"
    assert normalizar_sai_em("") is None and normalizar_sai_em("caixa") is None and normalizar_sai_em(None) is None
    item = SimpleNamespace(descricao="papel toalha interfolhas", tipo_embalagem_novo="pacote", unidade="Unidade")
    assert mensagem_sai_so_em_embalagem(item, 1000) == "PAPEL TOALHA INTERFOLHAS SAI SÓ EM PACOTE: 1 PACOTE = 1.000 UNIDADES."


def test_coluna_nasce_com_a_escolha_dos_tres_itens_do_print():
    regra = next(r for r in RUNTIME_SCHEMA_COMPAT_RULES if r.table_name == "itens" and "sai_em" in r.required_columns)
    assert regra.ddl_statements == ("ALTER TABLE itens ADD COLUMN IF NOT EXISTS sai_em varchar(10)",)
    assert "SET sai_em = 'embalagem' WHERE codigo_item IN ('100L', '7899682763500')" in regra.post_statements[0]
    assert "SET sai_em = 'unidade' WHERE codigo_item = '7898180829107'" in regra.post_statements[1]


def test_ficha_do_item_leva_o_campo(app):
    assert db.session.get(Item, "100L").to_dict(include_balance=False)["sai_em"] == "embalagem"


def test_editar_item_tem_a_escolha_da_retirada():
    from test_nf_index_template_render import _ambiente

    app, _ = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda *a, **k: True
    usuario = SimpleNamespace(is_authenticated=True, is_admin=True, pode_ajustar_estoque=False, nome="TESTE")
    with app.test_request_context("/itens/100L/editar"):
        html = app.jinja_env.get_template("inventory/form.html").render(
            item={"codigo": "100L", "tipo_embalagem_novo": "pacote", "unidades_por_embalagem": 100, "sai_em": "embalagem"},
            saldo_base=3460.0, current_user=usuario)
    assert 'name="sai_em" id="sai_em_embalagem" value="embalagem" checked' in html
    assert 'name="sai_em" id="sai_em_os_dois" value="" >' in html
    assert 'name="sai_em" id="sai_em_unidade" value="unidade" >' in html


def test_saida_do_site_esconde_o_botao_que_nao_vale():
    mako = (RAIZ / "galint_flask/templates_mako/movements/saida.mako").read_text(encoding="utf-8")
    assert "sai_em: data.sai_em || ''," in mako
    assert "btnEmbalagens.style.display = saiEm === 'unidade' ? 'none' : '';" in mako
    assert "btnUnidades.style.display = saiEm === 'embalagem' ? 'none' : '';" in mako
