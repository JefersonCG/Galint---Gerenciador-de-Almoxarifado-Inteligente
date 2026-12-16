"""Fornecedores: preço por unidade base coerente e comparação só do que é comparável (16/12/2026).

Pedido do usuário, com o print da aba Melhores preços: "preciso saber se esses valores estão sendo calculados de
acordo com a quantidade unitária ou se só a embalagem? ... olha o bocal de porcelana, entre o espiguinha e o
kingouro. 5 reais é um preço excelente, mas o do kingouro é discrepante demais... verifica e corrija se realmente
for isso ou algo pior na aritmética... não podemos falhar na matemática".

Erros que originaram:
1. O COPO DESCARTÁVEL 200ML (lançamento 853 da produção) entrou com 2 pacotes = 200 unidades, mas o preço ficou em
   R$ 14,99 "por unidade" porque a unidade do preço veio diferente da unidade da quantidade. A mesma compra aparecia
   por R$ 0,15 no preço médio e por R$ 14,99 em Menor/Maior/Último: 200 x 14,99 = R$ 2.998 para uma nota de R$ 29,98.
2. O BOCAL DE PORCELANA aparecia por R$ 5,00 (ESPIGUINHA) e R$ 46,70 (FERRAGENS KING OURO) e a diferença virava
   "economia possível" — preço fora de escala não é barganha, é unidade trocada no lançamento.
3. Item comprado na embalagem sem o conteúdo cadastrado (CABO FLEXÍVEL em rolo) mostrava o preço do ROLO na coluna
   rotulada "Metro".
"""
from datetime import datetime
from types import SimpleNamespace

import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import FinanceLedgerEntry, FinanceSupplier, Item
from galint_flask.services import fornecedores_painel
from galint_flask.services.finance_service import _resolve_financial_entry_metrics

COPO = "7898918330226"
BOCAL = "7898105774222"
CABO = "213513779879"
ALGICIDA = "7897432700010"
LUVA = "LUVA01"
EXERCICIO = "2026"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path / "instance"), root_path=str(tmp_path))
    app.config.update(
        SECRET_KEY="fornecedores",
        TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            FinanceSupplier(id=1, razao_social="ALMEIDAS MATERIAIS LTDA", nome_fantasia="ESPIGUINHA"),
            FinanceSupplier(id=2, razao_social="L.L.E. FERRAGENS LTDA.", nome_fantasia="FERRAGENS KING OURO"),
            Item(codigo_item=COPO, descricao="COPO DESCARTÁVEL 200ML", setor="ALMOX", unidade="Unidade",
                 tipo_embalagem_novo="pacote"),
            Item(codigo_item=BOCAL, descricao="BOCAL DE PORCELANA", setor="ALMOX", unidade="Unidade"),
            Item(codigo_item=CABO, descricao="CABO FLEXÍVEL 1KV 95,0MM", setor="ALMOX", unidade="Metro",
                 tipo_embalagem_novo="rolo", grandeza_referencia=1),
            Item(codigo_item=ALGICIDA, descricao="ALGICIDA DE MANUTENÇÃO 1L", setor="ALMOX", unidade="Litro",
                 tipo_embalagem_novo="litro", litros_por_embalagem=1),
            Item(codigo_item=LUVA, descricao="LUVA DE RASPA", setor="ALMOX", unidade="Unidade"),
        ])
        db.session.commit()
        yield app


def _lancamento(**campos):
    base = {
        "categoria_nome": "Material",
        "data_lancamento": datetime(2026, 9, 4),
        "origem_valor": "nota_fiscal",
        "comprovacao_status": "comprovado",
    }
    return FinanceLedgerEntry(**(base | campos))


def _grava(*lancamentos):
    db.session.add_all(lancamentos)
    db.session.commit()


def _comparacao(painel, codigo):
    return next((c for c in painel["comparacoes"] if c["codigo"] == codigo), None)


# --------------------------------------------------------------- a identidade quantidade x preço = total

def test_preco_por_unidade_base_fecha_com_o_total_da_nota(app):
    """O copo: 2 pacotes = 200 unidades por R$ 29,98 dá R$ 0,15 cada, não R$ 14,99."""
    entrada = SimpleNamespace(
        quantidade=2.0, unidade_quantidade="pacote", quantidade_base=200.0,
        valor_unitario=14.99, unidade_preco="unidade", valor_unitario_base=14.99,
        valor_total=29.98, item=None,
    )
    metricas = _resolve_financial_entry_metrics(entrada)
    assert metricas["quantity_base"] == 200.0
    assert round(metricas["unit_price_base"], 4) == 0.1499
    assert round(metricas["quantity_base"] * metricas["unit_price_base"], 2) == 29.98


def test_lancamento_que_ja_fechava_nao_e_mexido(app):
    entrada = SimpleNamespace(
        quantidade=10.0, unidade_quantidade="balde", quantidade_base=100.0,
        valor_unitario=272.0, unidade_preco="balde", valor_unitario_base=27.2,
        valor_total=2720.0, item=None,
    )
    metricas = _resolve_financial_entry_metrics(entrada)
    assert metricas["quantity_base"] == 100.0
    assert metricas["unit_price_base"] == 27.2


def test_lancamento_sem_total_nao_inventa_preco(app):
    entrada = SimpleNamespace(
        quantidade=5.0, unidade_quantidade="unidade", quantidade_base=5.0,
        valor_unitario=None, unidade_preco="unidade", valor_unitario_base=None,
        valor_total=None, item=None,
    )
    metricas = _resolve_financial_entry_metrics(entrada)
    assert metricas["unit_price_base"] == 0.0


# --------------------------------------------------------------- o que entra e o que não entra na economia

def test_item_com_precos_na_mesma_escala_segue_comparado(app):
    _grava(
        _lancamento(codigo_item=LUVA, fornecedor_id=1, quantidade=10, unidade_quantidade="unidade",
                    quantidade_base=10, valor_unitario=12.0, unidade_preco="unidade", valor_unitario_base=12.0,
                    valor_total=120.0),
        _lancamento(codigo_item=LUVA, fornecedor_id=2, quantidade=10, unidade_quantidade="unidade",
                    quantidade_base=10, valor_unitario=18.0, unidade_preco="unidade", valor_unitario_base=18.0,
                    valor_total=180.0),
    )
    comparacao = _comparacao(fornecedores_painel.painel(EXERCICIO), LUVA)
    assert comparacao["conferir"] == []
    assert comparacao["economia"] == 60.0
    assert comparacao["unidade"] == "Unidade"


def test_bocal_fora_de_escala_vira_conferir_e_nao_conta_economia(app):
    """ESPIGUINHA R$ 5,00 contra KING OURO R$ 46,70: 9x não é barganha, é unidade trocada."""
    _grava(
        _lancamento(codigo_item=BOCAL, fornecedor_id=1, quantidade=20, unidade_quantidade="unidade",
                    quantidade_base=20, valor_unitario=5.0, unidade_preco="unidade", valor_unitario_base=5.0,
                    valor_total=100.0),
        _lancamento(codigo_item=BOCAL, fornecedor_id=2, quantidade=2, unidade_quantidade="unidade",
                    quantidade_base=2, valor_unitario=46.7, unidade_preco="unidade", valor_unitario_base=46.7,
                    valor_total=93.4),
    )
    painel = fornecedores_painel.painel(EXERCICIO)
    comparacao = _comparacao(painel, BOCAL)
    assert comparacao["conferir"] == ["9x de diferença entre fornecedores"]
    assert comparacao["economia"] == 0.0
    assert painel["resumo"]["economia"] == 0.0
    assert painel["resumo"]["conferir"] == 1
    # o preço de cada fornecedor continua à vista, com a conta de cada um
    assert [p["preco"] for p in comparacao["precos"]] == [5.0, 46.7]


def test_compras_convertidas_de_formas_diferentes_sao_marcadas(app):
    """O mesmo pacote virou 100 unidades numa compra e 1 unidade na outra."""
    _grava(
        _lancamento(codigo_item=COPO, fornecedor_id=1, quantidade=75, unidade_quantidade="pacote",
                    quantidade_base=7500, valor_unitario=4.85, unidade_preco="pacote", valor_unitario_base=0.0485,
                    valor_total=363.75),
        _lancamento(codigo_item=COPO, fornecedor_id=2, quantidade=50, unidade_quantidade="pacote",
                    quantidade_base=50, valor_unitario=6.10, unidade_preco="pacote", valor_unitario_base=6.10,
                    valor_total=305.0),
    )
    comparacao = _comparacao(fornecedores_painel.painel(EXERCICIO), COPO)
    assert "Compras convertidas de formas diferentes" in comparacao["conferir"]
    assert comparacao["economia"] == 0.0


def test_preco_por_embalagem_aparece_com_o_nome_da_embalagem(app):
    """Comprado em pacote sem o conteúdo cadastrado: o preço é do PACOTE, não da unidade."""
    _grava(
        _lancamento(codigo_item=COPO, fornecedor_id=1, quantidade=50, unidade_quantidade="pacote",
                    quantidade_base=50, valor_unitario=6.10, unidade_preco="pacote", valor_unitario_base=6.10,
                    valor_total=305.0),
        _lancamento(codigo_item=COPO, fornecedor_id=2, quantidade=20, unidade_quantidade="pacote",
                    quantidade_base=20, valor_unitario=7.40, unidade_preco="pacote", valor_unitario_base=7.40,
                    valor_total=148.0),
    )
    comparacao = _comparacao(fornecedores_painel.painel(EXERCICIO), COPO)
    assert comparacao["unidade"] == "PACOTE"
    assert comparacao["conferir"] == ["Preço por PACOTE: falta o conteúdo no cadastro"]
    assert comparacao["economia"] == 0.0


def test_embalagem_que_contem_uma_unidade_nao_e_marcada(app):
    """Frasco de 1 L comprado em litro: R$/litro está certo, não há nada a conferir."""
    _grava(
        _lancamento(codigo_item=ALGICIDA, fornecedor_id=1, quantidade=15, unidade_quantidade="litro",
                    quantidade_base=15, valor_unitario=20.98, unidade_preco="litro", valor_unitario_base=20.98,
                    valor_total=314.70),
        _lancamento(codigo_item=ALGICIDA, fornecedor_id=2, quantidade=13, unidade_quantidade="litro",
                    quantidade_base=13, valor_unitario=27.61, unidade_preco="litro", valor_unitario_base=27.61,
                    valor_total=358.93),
    )
    comparacao = _comparacao(fornecedores_painel.painel(EXERCICIO), ALGICIDA)
    assert comparacao["conferir"] == []
    assert comparacao["unidade"] == "Litro"
    assert comparacao["economia"] == round(13 * (27.61 - 20.98), 2)


def test_rolo_com_conteudo_declarado_de_um_nao_vira_aviso(app):
    """O cadastro afirma 1 metro por rolo; o sistema não adivinha outro número — e não inventa aviso."""
    _grava(
        _lancamento(codigo_item=CABO, fornecedor_id=1, quantidade=20, unidade_quantidade="rolo",
                    quantidade_base=20, valor_unitario=103.0, unidade_preco="rolo", valor_unitario_base=103.0,
                    valor_total=2060.0),
        _lancamento(codigo_item=CABO, fornecedor_id=2, quantidade=10, unidade_quantidade="rolo",
                    quantidade_base=10, valor_unitario=118.0, unidade_preco="rolo", valor_unitario_base=118.0,
                    valor_total=1180.0),
    )
    comparacao = _comparacao(fornecedores_painel.painel(EXERCICIO), CABO)
    assert comparacao["conferir"] == []
    assert comparacao["unidade"] == "Metro"


def test_mais_comprados_usa_a_mesma_unidade_da_conta(app):
    _grava(
        _lancamento(codigo_item=COPO, fornecedor_id=1, quantidade=50, unidade_quantidade="pacote",
                    quantidade_base=50, valor_unitario=6.10, unidade_preco="pacote", valor_unitario_base=6.10,
                    valor_total=305.0),
    )
    painel = fornecedores_painel.painel(EXERCICIO)
    linha = next(i for i in painel["mais_comprados"] if i["codigo"] == COPO)
    assert linha["unidade"] == "PACOTE"
    assert "fatores" not in linha and "por_fornecedor" not in linha


def test_um_fornecedor_so_nao_entra_na_comparacao(app):
    _grava(
        _lancamento(codigo_item=LUVA, fornecedor_id=1, quantidade=10, unidade_quantidade="unidade",
                    quantidade_base=10, valor_unitario=12.0, unidade_preco="unidade", valor_unitario_base=12.0,
                    valor_total=120.0),
    )
    painel = fornecedores_painel.painel(EXERCICIO)
    assert painel["comparacoes"] == []
    assert painel["resumo"]["economia"] == 0.0
    assert painel["resumo"]["conferir"] == 0
