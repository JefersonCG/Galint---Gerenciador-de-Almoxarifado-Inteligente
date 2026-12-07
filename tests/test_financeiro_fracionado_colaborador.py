"""Aba Fracionado do Financeiro por colaborador e consumo sem as cópias do backfill (07/12/2026).

Pedido do usuário (06/12/2026): "em fracionados no financeiro, temos divergências nos valores! o primeiro é o Álvaro
Bispo; ele tem mais valores em retiradas, pois as tintas esmalte cinza para as portas corta fogo ele usou todas".
A aba agrupava por local, com o último colaborador do local, e deixava de fora a lata inteira (26 latas de esmalte
cinza do Álvaro, R$ 2.975,70). O consumo também somava as cópias que a reconstrução do razão gravou (ledger_backfill).
"""
from datetime import datetime
from types import SimpleNamespace

from test_paginas_02122026 import _render

from galint_flask.services.finance_service import FinanceService, _sem_copias_do_backfill


def _linha(**kw):
    base = {
        "codigo_item": "7896155142008", "descricao_item": "TINTA ESMALTE CINZA BRILHANTE 3.6L", "matricula": "6408237499958",
        "colaborador_nome": "ALVARO BISPO", "cargo": "PINTOR", "local": "BLOCO 1 - PORTA CORTA FOGO",
        "quantidade_base": 7.2, "valor_total": 228.9, "tipo_consumo": "padrao", "medida_fracionada": "L",
        "embalagem_conteudo": 3.6, "embalagem_nome": "lata",
    }
    base.update(kw)
    return base


def test_lata_inteira_entra_e_a_linha_e_do_colaborador():
    resultado = FinanceService._consumo_fracionado_por_colaborador([
        _linha(),
        _linha(quantidade_base=3.6, valor_total=114.45, local="BLOCO 8 - PORTA CORTA FOGO"),
        _linha(codigo_item="BF18", descricao_item="BRANCO FOSCO 18L", quantidade_base=9.0, valor_total=256.28,
               tipo_consumo="fracionado", embalagem_conteudo=18.0, local="BLOCO 3"),
        _linha(matricula=None, colaborador_nome="Não informado", quantidade_base=4.5, valor_total=0.0),
        _linha(codigo_item="DETERGENTE", medida_fracionada=None),  # não é material fracionável
    ])
    alvaro, sem = resultado["colaboradores"]
    assert alvaro["nome"] == "ALVARO BISPO" and alvaro["litros"] == 19.8 and alvaro["valor"] == 599.63
    cinza = alvaro["materiais"][0]
    assert cinza["descricao"].startswith("TINTA ESMALTE CINZA") and cinza["equivalencia"] == "= 3 latas de 3,6 L"
    assert cinza["quantidade"] == 10.8 and cinza["valor"] == 343.35
    assert cinza["locais"] == ["BLOCO 1 - PORTA CORTA FOGO", "BLOCO 8 - PORTA CORTA FOGO"]
    assert alvaro["materiais"][1]["equivalencia"] == "= 0,5 latas de 18 L"
    assert sem["nome"] == "SEM COLABORADOR" and sem["matricula"] is None and sem["sem_preco"] == 1
    assert resultado["totais"]["colaboradores"] == 1 and resultado["totais"]["valor"] == 599.63


def _mov(id_, ref, qtd, hora, fonte=None, produto="P1"):
    return SimpleNamespace(id=id_, product_id=produto, reference_id=ref, quantity_base=qtd, created_at=hora,
                           metadata_json={"source": fonte} if fonte else {})


def test_copia_do_backfill_nao_soma_duas_vezes():
    hora = datetime(2026, 5, 6, 16, 49, 6)
    copia_hora = datetime(2026, 5, 6, 13, 49, 6)
    movimentos = [
        _mov(10001, "1954", -3.6, hora),                            # registro próprio (3,6 L = 1 lata)
        _mov(14165, "1954", -1.0, copia_hora, "ledger_backfill"),   # cópia sem converter a embalagem
        _mov(9000, "77", -24.0, datetime(2026, 4, 24, 10, 0)),      # abril: número diferente, mesma quantidade
        _mov(9001, "500", -24.0, datetime(2026, 4, 24, 7, 0), "ledger_backfill"),
        _mov(5, "12", -2.0, datetime(2026, 1, 15, 8, 0), "ledger_backfill"),  # janeiro: só existe a cópia
    ]
    ficam = sorted(m.id for m in _sem_copias_do_backfill(movimentos))
    assert ficam == [5, 9000, 10001]


def _pagina(**extra):
    return _render(
        "inventory/stock_value.html", itens=[], conferencia=None, category_cards=[], exercise={"label": "2026"},
        exercise_options=[{"label": "2026"}], total_compra=1, total_reposicao=2, missing_compra=0, missing_reposicao=0,
        total_investido_exercicio=3, total_consumido_exercicio=4, total_sem_comprovacao_exercicio=0,
        consumo_fracionado_por_local=[{"local": "PISCINA", "total_valor": 1, "total_litros": 2, "total_quilos": 0, "saidas": 1}],
        consumo_analitico={"overview": {}, "locations": [], "categories": [], "employees": [], "recent_entries": []},
        request={"args": {"aba": "fracionado"}}, **extra,
    )


def test_aba_por_colaborador_com_detalhe_e_pdf():
    resultado = FinanceService._consumo_fracionado_por_colaborador([_linha(), _linha(matricula=None)])
    html = _pagina(fracionado_colaboradores=resultado["colaboradores"], fracionado_totais=resultado["totais"])
    assert 'id="fin-fracionado"' in html and "ALVARO BISPO" in html and "SEM COLABORADOR" in html
    assert 'data-bs-target=".fin-fr-1"' in html and 'class="collapse fin-fr-1 fin-fr-mat"' in html
    assert "BLOCO 1 - PORTA CORTA FOGO" in html and "lata" in html
    assert "PISCINA" not in html  # a tabela antiga por local saiu


def test_antes_de_religar_fica_a_tabela_antiga():
    html = _pagina()
    assert 'id="fin-fracionado"' in html and "PISCINA" in html and 'data-bs-target=".fin-fr-' not in html


def test_equivalencia_em_embalagens_fala_claro():
    from galint_flask.services.finance_service import _equivalencia_em_embalagens, _nome_da_embalagem

    assert _equivalencia_em_embalagens(93.6, 3.6, "lata", "L") == "= 26 latas de 3,6 L"
    assert _equivalencia_em_embalagens(3.6, 3.6, "lata", "L") == "= 1 lata de 3,6 L"
    assert _equivalencia_em_embalagens(163, 18, "lata", "L") == "≈ 9,1 latas de 18 L"
    assert _equivalencia_em_embalagens(533, 10, "embalagem", "Kg") == "= 53,3 embalagens de 10 Kg"
    assert _equivalencia_em_embalagens(40, 20, "galão", "L") == "= 2 galões de 20 L"
    assert _equivalencia_em_embalagens(5, 1, "frasco", "L") == ""  # frasco de 1 L não tem o que converter
    assert _nome_da_embalagem(SimpleNamespace(tipo_embalagem="litro", descricao="MASSA CORRIDA BALDE 25KG")) == "balde"
    assert _nome_da_embalagem(SimpleNamespace(tipo_embalagem="", descricao="CLORO GRANULADO 10KG")) == "embalagem"
