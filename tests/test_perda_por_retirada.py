"""Cada perda fecha só a retirada dela (07/12/2026).

Decisão do usuário: ele pega o ponteiro no dia 7, devolve no dia 14 e pega de novo; perde ("não sei onde coloquei"),
recebe outro do estoque ("no estoque não vai ter só uma, sempre tem 2 ou 3") e perde de novo. "A mesma ferramenta vai
contar como 2 perdas em dias diferentes ... Mas então a gente pega os dados mais precisos, que é a mesma ferramenta, e
as datas diferentes e os locais que são diferentes".

Antes, qualquer evento do mesmo item e da mesma pessoa fechava todas as retiradas abertas antes dele: com duas iguais
abertas, um registro de perda fechava as duas (perda contada duas vezes e a outra sumia da ficha).
"""
from datetime import datetime

import pytest

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, RetiradaFerramenta, Usuario
from galint_flask.utils.time_service import TimeService
from test_custodia_ferramentas import AGORA, _evento, _retirada, _saida, app  # noqa: F401 - fixture

PONTEIRO, JOAO = "PON", "2001"


@pytest.fixture
def base(app, monkeypatch):
    db.session.add_all([
        Usuario(matricula=JOAO, nome="JOAO", setor="MANUTENCAO"),
        Item(codigo_item=PONTEIRO, descricao="PONTEIRO SEXTAVADO", unidade="Unidade", categoria="Ferramentas",
             setor="ALMOX", preco_compra_unitario=40.0),
    ])
    db.session.flush()
    monkeypatch.setattr(TimeService, "now_db", classmethod(lambda cls: AGORA))
    from galint_flask.services import tool_custody_service as modulo

    monkeypatch.setattr(modulo.inventory_service, "mirror_legacy_movement", lambda **kw: None)
    return modulo


def _perda(registro, quando, motivo, origem="saida"):
    ident = registro.id_saida if origem == "saida" else registro.id
    _evento(PONTEIRO, JOAO, quando, tipo="quebra_ferramenta", descricao=f"Tipo: Perdida | Motivo: {motivo} | {origem}:{ident}")


def _custodia():
    from galint_flask.services import custodia_ferramentas as cf

    return {(c.origem, c.registro): c for c in cf.carregar(AGORA, matricula=JOAO)}


def _em_posse():
    """Em posse pela custódia e pela ficha: têm de ser iguais."""
    from galint_flask.services.tool_custody_service import ToolCustodyService

    custodia = {registro for (origem, registro), c in _custodia().items() if origem == "saida" and c.em_posse}
    ficha = {t["saida_id"] for t in ToolCustodyService._get_active_tools_for_employee(JOAO)}
    assert custodia == ficha
    return custodia


def test_duas_perdas_da_mesma_ferramenta_em_dias_e_locais_diferentes(base):
    from galint_flask.services import custodia_ferramentas as cf
    from galint_flask.services.central_kits_service import CentralKitsService
    from galint_flask.services.inventory import inventory_service

    s1 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 7, 8), local="BLOCO A")
    _evento(PONTEIRO, JOAO, datetime(2026, 12, 14, 8))  # devolveu no dia 14
    s2 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 14, 9), local="BLOCO B")  # pegou de novo no mesmo dia
    s3 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 15, 10), local="BLOCO C")  # outro do estoque antes de avisar
    _perda(s2, datetime(2026, 12, 16, 9), "não sei onde coloquei")
    db.session.commit()

    custodia = _custodia()
    assert custodia[("saida", s1.id_saida)].situacao == "devolvida"
    assert (custodia[("saida", s2.id_saida)].situacao, custodia[("saida", s2.id_saida)].desfecho_em) == ("perdida", datetime(2026, 12, 16, 9))
    assert custodia[("saida", s3.id_saida)].situacao == "posse"  # antes a perda da s2 fechava a s3 também
    assert _em_posse() == {s3.id_saida}
    assert inventory_service._legacy_active_tool_withdrawal_quantity(PONTEIRO, JOAO) == 1
    assert CentralKitsService._find_close_event(JOAO, PONTEIRO, s3.data_saida, s3.id_saida) is None
    assert CentralKitsService._find_close_event(JOAO, PONTEIRO, s2.data_saida, s2.id_saida)["tipo"] == "quebra_ferramenta"

    _perda(s3, datetime(2026, 12, 18, 15), "esqueceu em outro lugar")
    db.session.commit()

    perdas = sorted((c for c in _custodia().values() if c.situacao == "perdida"), key=lambda c: c.desfecho_em)
    assert [(c.registro, c.desfecho_em.day, c.local, c.motivo) for c in perdas] == [
        (s2.id_saida, 16, "BLOCO B", "não sei onde coloquei"),
        (s3.id_saida, 18, "BLOCO C", "esqueceu em outro lugar"),
    ]
    assert _em_posse() == set()
    painel = cf.montar(agora=AGORA, matricula=JOAO, custodias=cf.carregar(AGORA, matricula=JOAO))
    assert painel["totais"]["perdidas"] == {"qtd": 2, "valor": 80.0}
    uso = {u.codigo: u for u in painel["uso"]["ferramentas"]}[PONTEIRO]
    assert (uso.retiradas, uso.devolvidas, uso.perdidas, uso.em_posse) == (3, 1, 2, 0)


def test_perda_registrada_pela_ficha_nao_bloqueia_a_perda_da_outra(base):
    modulo = base
    s2 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 14, 9), local="BLOCO B")
    s3 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 15, 10), local="BLOCO C")
    db.session.commit()

    modulo.ToolCustodyService.register_damage(s3.id_saida, "caiu do andaime", kind="perdida")
    assert _em_posse() == {s2.id_saida}
    # Antes: "Ferramenta já possui baixa ou ocorrência registrada", porque a perda da s3 é depois da s2.
    modulo.ToolCustodyService.register_damage(s2.id_saida, "esqueceu na obra", kind="perdida")
    assert _em_posse() == set()
    assert InventarioEvento.query.filter_by(tipo="quebra_ferramenta").count() == 2

    with pytest.raises(ValueError, match="já possui baixa"):
        modulo.ToolCustodyService.register_damage(s2.id_saida, "de novo", kind="perdida")
    with pytest.raises(ValueError, match="já foi devolvida"):
        modulo.ToolCustodyService.register_return(s2.id_saida)


def test_perda_antiga_sem_vinculo_vale_para_a_ultima_saida_antes_dela(base):
    s2 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 14, 9))
    s3 = _saida(PONTEIRO, JOAO, datetime(2026, 12, 15, 10))
    _evento(PONTEIRO, JOAO, datetime(2026, 12, 16, 9), tipo="quebra_ferramenta", descricao="Ferramenta perdida na obra")
    db.session.commit()

    custodia = _custodia()
    assert custodia[("saida", s3.id_saida)].situacao == "perdida"  # a mesma que a lista de perdas mostra
    assert custodia[("saida", s2.id_saida)].situacao == "posse"
    assert _em_posse() == {s2.id_saida}


def test_retirada_do_modulo_fechada_pela_perda_nao_devolve_a_outra(base):
    modulo = base
    sa = _saida(PONTEIRO, JOAO, datetime(2026, 12, 10, 8), local="BLOCO A")
    _retirada(PONTEIRO, JOAO, datetime(2026, 12, 10, 8, 0, 1), "em_uso", local="BLOCO A")  # cópia gravada junto
    sb = _saida(PONTEIRO, JOAO, datetime(2026, 12, 12, 8), local="BLOCO B")
    rb = _retirada(PONTEIRO, JOAO, datetime(2026, 12, 12, 8, 0, 1), "em_uso", local="BLOCO B")
    db.session.commit()

    modulo.ToolCustodyService.register_damage(sb.id_saida, "sumiu", kind="perdida")
    assert db.session.get(RetiradaFerramenta, rb.id).status == "devolvida"  # o registro da perda fecha a cópia

    custodia = _custodia()
    assert custodia[("saida", sb.id_saida)].situacao == "perdida"
    assert custodia[("saida", sa.id_saida)].situacao == "posse"  # antes: DEVOLVIDA pela cópia fechada da sb
    assert _em_posse() == {sa.id_saida}


def test_perda_registrada_na_retirada_do_modulo_aparece_como_perdida(base):
    modulo = base
    r = _retirada(PONTEIRO, JOAO, datetime(2026, 12, 10, 8), "em_uso", local="PORTARIA")
    db.session.commit()

    modulo.ToolCustodyService.register_damage(r.id, "sumiu da portaria", kind="perdida", source="retirada_ferramenta")

    c = _custodia()[("retirada_ferramenta", r.id)]
    assert (c.situacao, c.motivo, c.local) == ("perdida", "sumiu da portaria", "PORTARIA")  # antes: DEVOLVIDA
