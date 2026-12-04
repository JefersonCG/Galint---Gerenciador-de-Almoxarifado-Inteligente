"""Páginas de 01/12/2026: Rede e Telegram fora das configurações, Backup + ConversionEngine numa entrada só e
Ferramentas numa página (Central de Kits + Auditar Ferramentas por matrícula, reparo, perdas e quebras)."""
from pathlib import Path

from galint_flask import modulos_em_espera
from galint_flask.services import ferramentas_painel


# ---------- telas que saíram das configurações ----------

def test_rede_fica_em_espera_sempre(monkeypatch):
    monkeypatch.setenv("GALINT_TELEGRAM_ATIVO", "true")
    assert modulos_em_espera.endpoint_em_espera("pages.config_rede")
    assert modulos_em_espera.endpoint_em_espera("pages.update_rede")


def test_telegram_config_some_enquanto_o_telegram_esta_em_espera(monkeypatch):
    monkeypatch.delenv("GALINT_TELEGRAM_ATIVO", raising=False)
    assert modulos_em_espera.endpoint_em_espera("telegram_config.index")
    assert modulos_em_espera.endpoint_em_espera("telegram_config.historico")
    # O robô (webhook) é outro blueprint e não é bloqueado por esta regra.
    assert not modulos_em_espera.endpoint_em_espera("telegram_bot.webhook")


def test_telegram_config_volta_com_o_telegram(monkeypatch):
    monkeypatch.setenv("GALINT_TELEGRAM_ATIVO", "true")
    assert not modulos_em_espera.endpoint_em_espera("telegram_config.index")


def test_backup_e_ferramentas_continuam_no_ar(monkeypatch):
    monkeypatch.delenv("GALINT_TELEGRAM_ATIVO", raising=False)
    for endpoint in ("pages.config_backup", "pages.config_conversionengine", "ferramentas.index", "pages.sobre"):
        assert not modulos_em_espera.endpoint_em_espera(endpoint)


# ---------- menu: uma entrada para Backup e ConversionEngine ----------

def test_menu_junta_backup_e_conversionengine():
    from galint_flask import sidebar_navigation

    item = sidebar_navigation._dados_link_item("/configuracoes/conversionengine", "/configuracoes/backup", "/configuracoes/restaurar", "/configuracoes/conversionengine")
    assert item["label"] == "Backup e ConversionEngine"
    assert item["href"] == "/configuracoes/backup"
    assert item["active"] is True
    assert sidebar_navigation._dados_link_item("/sobre", None, None, None) is None


# ---------- Ferramentas: kits + custódia por matrícula ----------

KITS = [
    {
        "matricula": "100", "nome": "Ana", "setor": "Elétrica", "group": "Elétrica", "has_bolsa_chave": True,
        "bolsa_chave": {"descricao": "BOLSA 01"}, "permanent_count": 3, "temporary_count": 1, "overdue_count": 1,
        "critical_occurrences": 0, "total_value": 250.0, "last_movement_label": "01/12/2026 08:00",
    },
    {
        "matricula": "200", "nome": "Bruno", "setor": "Hidráulica", "group": "Hidráulica", "has_bolsa_chave": False,
        "bolsa_chave": None, "permanent_count": 1, "temporary_count": 0, "overdue_count": 0,
        "critical_occurrences": 2, "total_value": 80.0, "last_movement_label": "30/11/2026 15:00",
    },
]
CUSTODIA = [
    {"matricula": "100", "nome": "Ana", "setor": "Elétrica", "days_oldest": 12, "alerts_count": 2, "has_alerts": True,
     "has_temporaria": True, "has_permanente": True, "total_temporaria": 1, "total_permanente": 3, "total_ferramentas": 4},
    # Só na custódia (fora da Central de Kits): entra com o que a custódia sabe.
    {"matricula": "300", "nome": "Carla Simões", "setor": "Pintura", "days_oldest": 40, "alerts_count": 0, "has_alerts": False,
     "has_temporaria": True, "has_permanente": False, "total_temporaria": 2, "total_permanente": 0, "total_ferramentas": 2},
]


def _kits_falsos(monkeypatch, chamadas):
    def get_dashboard(**kwargs):
        chamadas.append(kwargs)
        return {"kits": list(KITS), "groups": ["Elétrica", "Hidráulica"], "stats": {}}

    monkeypatch.setattr(ferramentas_painel.central_kits_service, "get_dashboard", get_dashboard)


def test_colaboradores_junta_kit_e_custodia_pela_matricula(monkeypatch):
    chamadas = []
    _kits_falsos(monkeypatch, chamadas)
    painel = ferramentas_painel.colaboradores(employees=CUSTODIA)
    linhas = {linha["matricula"]: linha for linha in painel["linhas"]}

    assert set(linhas) == {"100", "200", "300"}
    ana = linhas["100"]
    assert ana["bolsa"] == "BOLSA 01" and ana["tem_kit"] and ana["tem_custodia"]
    assert ana["dias_mais_antiga"] == 12
    assert ana["pendencias"] == 2  # o maior entre atrasos do kit (1) e alertas da custódia (2)
    assert linhas["200"]["tem_custodia"] is False and linhas["200"]["ocorrencias"] == 2
    carla = linhas["300"]
    assert carla["tem_kit"] is False and carla["diarias"] == 2 and carla["valor"] is None
    # Quem tem pendência vem primeiro.
    assert painel["linhas"][0]["matricula"] == "100"
    assert painel["valor_total"] == 330.0 and painel["bolsas"] == 1
    assert chamadas == [{"search": "", "group_filter": "todos", "custody_filter": "todos", "alert_only": False}]


def test_colaboradores_filtros_valem_para_quem_so_tem_custodia(monkeypatch):
    _kits_falsos(monkeypatch, [])
    # Busca sem acento acha "Simões"; custódia permanente tira a Carla (só diária); grupo tira quem não tem kit.
    assert "300" in {l["matricula"] for l in ferramentas_painel.colaboradores(busca="simoes", employees=CUSTODIA)["linhas"]}
    assert "300" not in {l["matricula"] for l in ferramentas_painel.colaboradores(busca="ana", employees=CUSTODIA)["linhas"]}
    assert "300" not in {l["matricula"] for l in ferramentas_painel.colaboradores(custodia="permanente", employees=CUSTODIA)["linhas"]}
    assert "300" not in {l["matricula"] for l in ferramentas_painel.colaboradores(grupo="Elétrica", employees=CUSTODIA)["linhas"]}
    assert "300" not in {l["matricula"] for l in ferramentas_painel.colaboradores(so_pendencias=True, employees=CUSTODIA)["linhas"]}


def test_custodia_desconhecida_vira_todos(monkeypatch):
    chamadas = []
    _kits_falsos(monkeypatch, chamadas)
    ferramentas_painel.colaboradores(custodia="qualquer", employees=[])
    assert chamadas[0]["custody_filter"] == "todos"


def test_nome_do_colaborador_abre_a_mesma_ficha_do_botao_de_custodia():
    template = Path(__file__).parents[1] / "galint_flask" / "templates" / "ferramentas" / "index.html"
    html = template.read_text(encoding="utf-8")
    assert 'href="{{ url_for(\'tool_custody.employee_detail\', matricula=linha.matricula) }}"' in html
    assert 'href="{{ url_for(\'tool_custody.employee_detail\', matricula=linha.matricula) }}" title="Custódia"' in html


def test_ficha_exibe_historico_completo_sem_limite_de_movimentos():
    template = Path(__file__).parents[1] / "galint_flask" / "templates" / "tool_custody" / "detail.html"
    html = template.read_text(encoding="utf-8")
    assert "incluindo retiradas, devoluções, quebras e reparos de ferramentas" in html
    assert "{% for m in ultimos %}" in html
    assert "ultimos[:150]" not in html
