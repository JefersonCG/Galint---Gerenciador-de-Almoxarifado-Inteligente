"""Página do colaborador, extrato com valores e exclusão do cadastro (02/12/2026).

Pedidos do usuário: a página do funcionário "vai seguir os mesmos padrões do documentos fiscais. zerar a verbosidade e
melhor distribuir as funções e mesclar as redundantes"; nela, "o editor de cada funcionário ... função e senha ... em
um único lugar"; "fácil excluir do sistema", com "um pdf, completo de tudo que tirou devolveu ... monetizando cada
passo" antes; escolhas: "some a pessoa, fica o histórico" e ferramenta em custódia "será dado baixa".
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import jinja2
import pytest
from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import (
    Device,
    DeviceSession,
    InventarioEvento,
    Item,
    RetiradaFerramenta,
    Saida,
    Usuario,
)
from galint_flask.services import colaborador_exclusao, colaborador_extrato
from galint_flask.services.users import user_service
from galint_flask.utils.time_service import TimeService


def _ambiente():
    app = Flask(__name__, template_folder="../galint_flask/templates")
    app.config.update(SECRET_KEY="x", SERVER_NAME="localhost")
    app.jinja_env.undefined = jinja2.ChainableUndefined
    for nome in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[nome] = lambda valor, *args, **kwargs: str(valor)
    for nome in ("endpoint_exists", "build_sidebar_navigation", "system_image_path", "system_image_url", "csrf_token"):
        app.jinja_env.globals[nome] = lambda *args, **kwargs: ""
    app.jinja_env.globals["url_for"] = lambda endpoint, **kwargs: f"/{endpoint}"
    return app, []


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


# ---------- a página renderiza em todas as abas ----------

def _employee():
    agora = datetime(2026, 12, 2, 9, 30)
    ferramenta = {
        "saida_id": 10, "source": "saida", "descricao": "FURADEIRA", "codigo_item": "F1", "marca": "BOSCH",
        "tipo_custodia": "permanente", "is_alert": False, "data_saida_formatada": "01/03/2026", "days_in_use": 276,
        "quantidade": 1, "local_servico": "BLOCO 3", "observacao": "", "valor": 450.0,
    }
    diaria = {**ferramenta, "saida_id": 11, "source": "retirada_ferramenta", "descricao": "ESCADA", "codigo_item": "F2",
              "tipo_custodia": "temporaria", "is_alert": True, "days_in_use": 3, "valor": None}
    return {
        "matricula": "8442390562553", "nome": "FELIPE", "setor": "ZELADORIA", "cargo": "ZELADOR", "cargo_display": "ZELADOR",
        "initials": "FE", "photo_path": None, "active_tools": [ferramenta, diaria], "tools_permanente": [ferramenta],
        "tools_temporaria": [diaria], "total_active": 2, "total_history": 1,
        "timeline": [{"data": agora, "tipo": "Devolveu", "descricao": "MARRETA", "observacao": "OK", "devolvido_por": "FELIPE",
                      "icon": "bi-arrow-return-left", "accent": "success"}],
        "kpis": {"permanent_count": 1, "temporary_count": 1, "overdue_count": 1, "average_daily_days": 3,
                 "longest_open_days": 276, "return_actions": 1, "repair_actions": 0, "damage_actions": 0,
                 "performance_score": 82, "performance_label": "Operação estável", "performance_tone": "info"},
    }


def _extrato():
    extrato = colaborador_extrato.Extrato(matricula="8442390562553", nome="FELIPE", cargo="ZELADOR", setor="ZELADORIA")
    extrato.movimentos += [
        colaborador_extrato.Movimento(datetime(2026, 11, 1, 8), "Saída de material", "saida", "M1", "MASSA", 2.5, "KG",
                                      valor_unitario=10.0, valor_total=25.0, fonte_valor="NF/compra"),
        colaborador_extrato.Movimento(datetime(2026, 11, 2, 8), "Devolução de material", "devolucao", "M1", "MASSA", 1, "KG",
                                      valor_unitario=10.0, valor_total=10.0, fonte_valor="NF/compra"),
    ]
    return extrato


@pytest.mark.parametrize("aba", ["ferramentas", "movimentos", "cadastro"])
@pytest.mark.parametrize("pode_gerir", [True, False])
def test_page_renders_in_every_tab(aba, pode_gerir):
    app, chamados = _ambiente()
    cadastro = {"matricula": "8442390562553", "nome": "FELIPE", "setor": "ZELADORIA", "cargo": "ZELADOR", "is_admin": False,
                "is_standard": True, "pode_ajustar_estoque": False, "app_so_retirada": True, "plantao_inicio": "07:00",
                "plantao_fim": "19:00"}
    with app.test_request_context("/controle-ferramentas/funcionario/8442390562553"):
        html = app.jinja_env.get_template("tool_custody/detail.html").render(
            employee=_employee(), aba=aba, pode_gerir=pode_gerir, excluido_em=None, valor_em_posse=450.0,
            extrato=_extrato() if aba == "movimentos" else None, cadastro=cadastro if aba == "cadastro" else None,
            setores=["ZELADORIA"], telegram_ativo=False,
            relatorio_inicio_padrao="2026-11-01", relatorio_fim_padrao="2026-11-30",
        )
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    assert "FELIPE" in html
    assert ("Gerar PDF e excluir" in html) is pode_gerir
    assert ('id="excluirForm" method="post"' in html) is pode_gerir
    assert ("Relatório retiradas/devoluções" in html) is pode_gerir
    assert ('id="employeeReportRangeModal"' in html) is pode_gerir
    assert ('name="data_inicio"' in html) is pode_gerir
    assert ('name="data_fim"' in html) is pode_gerir
    if pode_gerir:
        assert "O PDF inclui retiradas, devoluções e ocorrências deste colaborador" in html
        assert "As que ficarem desmarcadas continuarão pendentes" in html
        assert html.count('name="ferramentas_devolvidas"') == 2
    if aba == "ferramentas":
        assert 'data-acao="devolver"' in html and "Remover custódia" not in html and "P/ diária" not in html
        # Retirada pelo módulo de Ferramentas não tem transferir nem reparo (como antes); Telegram em espera = sem alertar.
        assert html.count('data-acao="transferir"') == 1 and 'data-acao="alertar"' not in html
    if aba == "movimentos":
        assert "Ficou com o colaborador" in html and "2,5 KG" in html
    if aba == "cadastro" and pode_gerir:
        assert 'name="senha"' in html and 'name="cargo"' in html and 'name="voltar"' in html
    # Sem a verbosidade antiga.
    assert "Nesta tela, o setor considerado" not in html and "Envie uma foto para deixar" not in html


def test_excluded_page_has_no_actions():
    app, chamados = _ambiente()
    with app.test_request_context("/"):
        html = app.jinja_env.get_template("tool_custody/detail.html").render(
            employee=_employee(), aba="ferramentas", pode_gerir=True, excluido_em=datetime(2026, 12, 2, 10, 0),
            valor_em_posse=0.0, extrato=None, cadastro=None, setores=[], telegram_ativo=False,
            relatorio_inicio_padrao="2026-12-01", relatorio_fim_padrao="2026-12-04",
        )
    assert chamados == []
    assert "Excluído em 02/12/2026 10:00" in html
    assert "colab-nome-excluido" in html and "Ex-funcionário" in html
    assert "X FELIPE" in html
    assert 'data-acao="devolver"' not in html and "Gerar PDF e excluir" not in html
    assert "Relatório retiradas/devoluções" in html


def test_tools_page_loads_former_employees_for_the_main_list_without_activating_them(app, monkeypatch):
    from flask_login import LoginManager

    from galint_flask.services import ferramentas_painel
    from galint_flask.services.tool_custody_service import tool_custody_service
    from galint_flask.views import ferramentas as ferramentas_view

    felipe = db.session.get(Usuario, "8442390562553")
    felipe.excluido_em = datetime(2026, 12, 2, 10, 0)
    db.session.commit()

    app.register_blueprint(ferramentas_view.blueprint)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "9840737226325"))
    monkeypatch.setattr(tool_custody_service, "get_all_employees_with_tools", lambda: [])
    monkeypatch.setattr(ferramentas_painel, "perdas_e_quebras", lambda: [])
    monkeypatch.setattr(ferramentas_painel, "resumo", lambda *_args, **_kwargs: {
        "colaboradores": 0, "ferramentas": 0, "alertas": 0, "devolucoes_hoje": 0,
        "reparo_abertos": 0, "perdas": 0, "perdas_valor": 0,
    })
    monkeypatch.setattr(ferramentas_painel, "colaboradores", lambda **_kwargs: {
        "grupos": [], "linhas": [], "bolsas": 0, "valor_total": 0,
    })
    contexto = {}
    monkeypatch.setattr(
        "flask.render_template",
        lambda _template, **kwargs: contexto.update(kwargs) or "ok",
    )

    response = app.test_client().get("/ferramentas/?aba=colaboradores&busca=FELI")

    assert response.status_code == 200
    assert [usuario.matricula for usuario in contexto["ex_colaboradores"]] == ["8442390562553"]
    assert contexto["ex_ferramentas_por_matricula"] == {}
    assert Usuario.ativos().filter_by(matricula="8442390562553").first() is None


@pytest.mark.parametrize("pode_gerir", [True, False])
def test_main_tools_page_places_the_all_employee_report_in_the_tabs_header(pode_gerir):
    app, chamados = _ambiente()
    with app.test_request_context("/ferramentas/?aba=colaboradores"):
        html = app.jinja_env.get_template("ferramentas/index.html").render(
            aba="colaboradores",
            pode_gerir=pode_gerir,
            resumo={
                "colaboradores": 0, "ferramentas": 0, "alertas": 0, "devolucoes_hoje": 0,
                "reparo_abertos": 0, "perdas": 0, "perdas_valor": 0,
            },
            filtros={"busca": "", "grupo": "todos", "custodia": "todos", "so_pendencias": False},
            painel={"grupos": [], "linhas": []},
            relatorio_inicio_padrao="2026-12-01",
            relatorio_fim_padrao="2026-12-04",
        )
    assert chamados == []
    assert ("Relatório retiradas/devoluções" in html) is pode_gerir
    assert ('id="reportRangeModal"' in html) is pode_gerir
    assert ('name="data_inicio"' in html) is pode_gerir
    assert ('name="data_fim"' in html) is pode_gerir
    if pode_gerir:
        tabs = html.split('<nav class="gf-tabs"', 1)[1].split("</nav>", 1)[0]
        assert tabs.index("gf-tabs-end") < tabs.index("Relatório retiradas/devoluções")
        assert "todos os colaboradores" in html


def test_main_tools_table_shows_former_employees_in_red_with_history_link():
        app, chamados = _ambiente()
        former_employee = SimpleNamespace(
            matricula="8442390562553",
            nome="FELIPE",
            setor="ZELADORIA",
            excluido_em=datetime(2026, 12, 2, 10, 0),
        )
        with app.test_request_context("/ferramentas/?aba=colaboradores"):
            html = app.jinja_env.get_template("ferramentas/index.html").render(
                aba="colaboradores",
                pode_gerir=True,
                resumo={
                    "colaboradores": 0, "ferramentas": 0, "alertas": 0, "devolucoes_hoje": 0,
                    "reparo_abertos": 0, "perdas": 0, "perdas_valor": 0,
                },
                filtros={"busca": "", "grupo": "todos", "custodia": "todos", "so_pendencias": False},
                painel={"grupos": [], "linhas": [], "bolsas": 0, "valor_total": 0},
                ex_colaboradores=[former_employee],
                ex_ferramentas_por_matricula={"8442390562553": {"total_permanente": 1, "total_temporaria": 2}},
                relatorio_inicio_padrao="2026-12-01",
                relatorio_fim_padrao="2026-12-04",
            )
        assert chamados == []
        assert "Ex-funcionários · histórico preservado" in html
        assert "text-danger" in html and "Ex-funcionário" in html and "X FELIPE" in html
        assert 'href="/tool_custody.employee_detail"' in html
        assert "1 · 2" in html


# ---------- extrato com valores ----------

@pytest.fixture
def app(tmp_path, monkeypatch):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(SECRET_KEY="colaborador", SQLALCHEMY_DATABASE_URI="sqlite://", SQLALCHEMY_TRACK_MODIFICATIONS=False, TESTING=True)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        base = datetime(2026, 11, 10, 8, 0)
        db.session.add_all([
            Usuario(matricula="8442390562553", nome="FELIPE", setor="ZELADORIA", cargo="ZELADOR", senha_hash="x", barcode_token="8442390562553"),
            Usuario(matricula="9840737226325", nome="JEFERSON DOS SANTOS", setor="ADM", is_admin=1),
            Item(codigo_item="M1", descricao="MASSA CORRIDA", setor="ALMOX", categoria="Material de Pintura", unidade="KG",
                 preco_compra_unitario_base=10.0),
            Item(codigo_item="F1", descricao="FURADEIRA", setor="ALMOX", categoria="Ferramentas", unidade="UN",
                 preco_reposicao_unitario_base=450.0),
            Item(codigo_item="F2", descricao="ESCADA", setor="ALMOX", categoria="Ferramentas", unidade="UN"),
        ])
        db.session.flush()
        # Ferramenta pela saída + retirada gravada junto (2 min depois): conta uma vez só.
        junto = RetiradaFerramenta(codigo_item="F1", matricula="8442390562553", quantidade=1)
        junto.data_retirada = base + timedelta(days=1, minutes=2)
        # Retirada só pelo módulo, devolvida sem evento: entra a retirada e a devolução (sem preço).
        so_modulo = RetiradaFerramenta(codigo_item="F2", matricula="8442390562553", quantidade=1, status="devolvida")
        so_modulo.data_retirada = base + timedelta(days=2)
        so_modulo.data_devolucao = base + timedelta(days=2, hours=5)
        db.session.add_all([
            Saida(codigo_item="M1", matricula="8442390562553", quantidade=2.5, data_saida=base, local_servico="BLOCO 3"),
            InventarioEvento(codigo_item="M1", matricula="8442390562553", tipo="devolucao_material", quantidade=1.0,
                             data_evento=base + timedelta(hours=3)),
            Saida(codigo_item="F1", matricula="8442390562553", quantidade=1, data_saida=base + timedelta(days=1)),
            junto,
            so_modulo,
        ])
        aparelho = Device(device_uuid="00000000-0000-0000-0000-000000000001", apk_version="2.8.0", apk_channel="release")
        db.session.add(aparelho)
        db.session.flush()
        db.session.add(DeviceSession(device_id=aparelho.id, user_id="8442390562553", session_token_hash="h1",
                                     expires_at=TimeService.now_db() + timedelta(hours=1)))
        db.session.commit()
        yield app
        db.session.remove()


def test_statement_has_every_step_once_with_values(app):
    extrato = colaborador_extrato.montar_extrato("8442390562553")
    tipos = [(m.tipo, m.codigo) for m in extrato.movimentos]
    assert tipos == [
        ("Saída de material", "M1"),
        ("Devolução de material", "M1"),
        ("Retirada de ferramenta", "F1"),
        ("Retirada de ferramenta", "F2"),
        ("Devolução de ferramenta", "F2"),
    ]
    t = extrato.totais
    assert (t["valor_retirado"], t["valor_devolvido"], t["valor_liquido"]) == (475.0, 10.0, 465.0)
    assert t["sem_valor"] == 2  # a escada não tem preço
    pdf = colaborador_extrato.gerar_pdf(extrato, gerado_por="JEFERSON & CIA <ADM>")
    assert pdf.startswith(b"%PDF") and len(pdf) > 1500


def test_cancelled_false_return_keeps_tool_in_former_employee_custody(app):
    from galint_flask.services.balance_provider import balance_provider
    from galint_flask.services.tool_custody_service import tool_custody_service

    # Evento recente: o histórico do colaborador só olha os últimos 30 dias, então a data precisa ser relativa ao
    # "agora" (antes era uma data fixa que, passados 30 dias, caía fora da janela e derrubava o teste).
    db.session.add(InventarioEvento(
        codigo_item="F1",
        matricula="8442390562553",
        tipo="devolucao_ferramenta_cancelada",
        quantidade=1,
        descricao="Devolução cancelada: ferramenta não retornou.",
        data_evento=TimeService.now_db() - timedelta(days=1),
    ))
    db.session.commit()

    employee = tool_custody_service.get_employee_details("8442390562553")
    assert any(tool["codigo_item"] == "F1" for tool in employee["active_tools"])
    assert any(item["tipo"] == "Devolução cancelada" for item in employee["timeline"])
    assert balance_provider.get_balance("F1").quantity_base == -1


def test_former_employee_is_identified_in_individual_and_general_reports(app):
    import pypdfium2 as pdfium

    felipe = db.session.get(Usuario, "8442390562553")
    felipe.excluido_em = datetime(2026, 12, 2, 10, 0)
    db.session.commit()

    individual = colaborador_extrato.montar_extrato(felipe.matricula)
    assert individual.ex_funcionario is True
    individual_pdf = colaborador_extrato.gerar_pdf(individual)
    individual_text = "\n".join(page.get_textpage().get_text_range() for page in pdfium.PdfDocument(individual_pdf))
    assert "X FELIPE" in individual_text and "Ex-funcionário" in individual_text

    geral = colaborador_extrato.montar_extrato_geral(date(2026, 11, 10), date(2026, 11, 12))
    assert geral.movimentos and all(m.ex_funcionario for m in geral.movimentos)
    geral_pdf = colaborador_extrato.gerar_pdf(geral, mostrar_colaborador=True)
    geral_text = "\n".join(page.get_textpage().get_text_range() for page in pdfium.PdfDocument(geral_pdf))
    assert "X FELIPE" in geral_text and "Ex-funcionário" in geral_text


def test_statement_pdf_uses_selected_date_interval(app, monkeypatch):
    from flask_login import LoginManager

    from galint_flask.views import tool_custody

    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "9840737226325"))
    captured = {}

    def fake_pdf(extrato, **kwargs):
        captured["movimentos"] = [(movimento.tipo, movimento.data.date()) for movimento in extrato.movimentos]
        captured["titulo"] = kwargs["titulo"]
        return b"%PDF-1.4\n"

    monkeypatch.setattr(colaborador_extrato, "gerar_pdf", fake_pdf)
    response = app.test_client().get(
        "/controle-ferramentas/funcionario/8442390562553/extrato.pdf"
        "?data_inicio=2026-11-11&data_fim=2026-11-11"
    )

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert captured["movimentos"] == [("Retirada de ferramenta", datetime(2026, 11, 11).date())]
    assert "11/11/2026 a 11/11/2026" in captured["titulo"]
    assert "RELATORIO-8442390562553-20261111-20261111.pdf" in response.headers["Content-Disposition"]


def test_general_statement_includes_all_employees_events_and_pending_tools(app, monkeypatch):
    from flask_login import LoginManager

    from galint_flask.services import colaborador_extrato
    from galint_flask.views import tool_custody

    base = datetime(2026, 11, 10, 8, 0)
    db.session.add_all([
        Saida(codigo_item="F1", matricula="9840737226325", quantidade=1, data_saida=base + timedelta(days=1)),
        InventarioEvento(
            codigo_item="F1", matricula="9840737226325", tipo="quebra_ferramenta", quantidade=1,
            data_evento=base + timedelta(days=1, hours=1), descricao="Quebra sob responsabilidade",
        ),
    ])
    db.session.commit()

    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "9840737226325"))
    pending = [{
        "matricula": "8442390562553",
        "nome": "FELIPE",
        "tools": [{
            "codigo_item": "F2",
            "descricao": "ESCADA",
            "quantidade": 1,
            "data_saida_formatada": "12/11/2026 08:00",
            "days_in_use": 22,
        }],
    }]
    monkeypatch.setattr(tool_custody.tool_custody_service, "get_all_employees_with_tools", lambda: pending)
    captured = {}

    def fake_pdf(extrato, **kwargs):
        captured["movimentos"] = [(mov.tipo, mov.colaborador) for mov in extrato.movimentos]
        captured["pendencias"] = kwargs["pendencias_abertas"]
        captured["titulo"] = kwargs["titulo"]
        captured["mostrar_colaborador"] = kwargs["mostrar_colaborador"]
        return b"%PDF-1.4\n"

    monkeypatch.setattr(colaborador_extrato, "gerar_pdf", fake_pdf)
    response = app.test_client().get(
        "/controle-ferramentas/relatorio-geral.pdf?data_inicio=2026-11-11&data_fim=2026-11-11"
    )

    assert response.status_code == 200 and response.mimetype == "application/pdf"
    assert "Retirada de ferramenta" in [tipo for tipo, _colaborador in captured["movimentos"]]
    assert "Quebra ou perda" in [tipo for tipo, _colaborador in captured["movimentos"]]
    responsaveis = {pessoa for _tipo, pessoa in captured["movimentos"]}
    assert responsaveis == {"JEFERSON DOS SANTOS (9840737226325)", "FELIPE (8442390562553)"}
    assert captured["pendencias"][0]["colaborador"] == "FELIPE (8442390562553)"
    assert captured["mostrar_colaborador"] is True
    assert "11/11/2026 a 11/11/2026" in captured["titulo"]
    assert "RELATORIO-GERAL-FERRAMENTAS-20261111-20261111.pdf" in response.headers["Content-Disposition"]


def test_general_pdf_renders_pending_tools_section(app):
    from galint_flask.services.colaborador_extrato import gerar_pdf, montar_extrato_geral

    extrato = montar_extrato_geral(date(2026, 11, 10), date(2026, 11, 12))
    pdf = gerar_pdf(
        extrato,
        mostrar_colaborador=True,
        pendencias_abertas=[{
            "colaborador": "FELIPE (8442390562553)",
            "codigo_item": "F2",
            "descricao": "ESCADA",
            "quantidade": 1,
            "data_saida_formatada": "12/11/2026 08:00",
            "days_in_use": 22,
        }],
    )
    assert pdf.startswith(b"%PDF") and len(pdf) > 1500


def test_non_admin_cannot_download_general_statement(app, monkeypatch):
    from flask import Blueprint
    from flask_login import LoginManager

    from galint_flask.services import colaborador_extrato
    from galint_flask.views import tool_custody

    tools = Blueprint("ferramentas", __name__, url_prefix="/ferramentas")
    tools.add_url_rule("/", "index", lambda: "tools")
    app.register_blueprint(tools)
    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "8442390562553"))
    monkeypatch.setattr(
        colaborador_extrato, "montar_extrato_geral",
        lambda *_args: pytest.fail("não-admin não pode montar nem baixar o relatório"),
    )

    response = app.test_client().get(
        "/controle-ferramentas/relatorio-geral.pdf?data_inicio=2026-11-01&data_fim=2026-11-30"
    )

    assert response.status_code == 302
    assert "/ferramentas/" in response.headers["Location"]


def test_web_return_api_passes_selected_returner_and_rejects_spoofing(app, monkeypatch):
    from flask import g
    from flask_login import LoginManager

    from galint_flask.views import tool_custody

    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(
        lambda request: db.session.get(Usuario, request.headers.get("X-User", ""))
    )
    calls = []
    monkeypatch.setattr(
        tool_custody.tool_custody_service,
        "register_return",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    admin = app.test_client().post(
        "/controle-ferramentas/devolucao/123/api",
        data={"source": "saida", "matricula_devolvedor": "8442390562553"},
        headers={"X-User": "9840737226325"},
    )
    assert admin.status_code == 200 and calls[0][1]["devolvedor_matricula"] == "8442390562553"

    # The fixture keeps an app context alive; clear Flask-Login's app-context cache
    # so this request is authenticated independently, as it would be in production.
    g.pop("_login_user", None)
    regular_user = app.test_client().post(
        "/controle-ferramentas/devolucao/123/api",
        data={"source": "saida", "matricula_devolvedor": "9840737226325"},
        headers={"X-User": "8442390562553"},
    )
    assert regular_user.status_code == 400, regular_user.get_json()
    assert regular_user.get_json()["success"] is False
    assert len(calls) == 1


# ---------- exclusão ----------

def test_employee_delete_route_returns_pdf_for_post(app, monkeypatch):
    from flask_login import LoginManager
    from types import SimpleNamespace

    from galint_flask.views import tool_custody

    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "9840737226325"))
    chamadas = {}

    def excluir_fake(matricula, *, por, ferramentas_devolvidas):
        chamadas["matricula"] = matricula
        chamadas["devolvidas"] = ferramentas_devolvidas
        return SimpleNamespace(
            pdf=b"%PDF-1.4\n", nome_arquivo=f"EXTRATO-{matricula}.pdf",
        )

    monkeypatch.setattr("galint_flask.services.colaborador_exclusao.excluir_colaborador", excluir_fake)

    response = app.test_client().post(
        "/controle-ferramentas/funcionario/8442390562553/excluir",
        data={"ferramentas_devolvidas": ["saida:10", "retirada_ferramenta:11"]},
    )

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data == b"%PDF-1.4\n"
    assert "EXTRATO-8442390562553.pdf" in response.headers["Content-Disposition"]
    assert chamadas == {
        "matricula": "8442390562553",
        "devolvidas": {("saida", 10), ("retirada_ferramenta", 11)},
    }


def test_employee_delete_route_rejects_invalid_tool_selection(app):
    from flask_login import LoginManager

    from galint_flask.views import tool_custody

    app.register_blueprint(tool_custody.bp)
    login_manager = LoginManager(app)
    login_manager.request_loader(lambda _request: db.session.get(Usuario, "9840737226325"))

    response = app.test_client().post(
        "/controle-ferramentas/funcionario/8442390562553/excluir",
        data={"ferramentas_devolvidas": "invalid"},
    )

    assert response.status_code == 400
    assert response.get_json()["success"] is False


def _custodia_falsa(monkeypatch, ferramentas, chamadas, erro=None):
    from galint_flask.services.tool_custody_service import tool_custody_service

    monkeypatch.setattr(tool_custody_service, "get_employee_details", lambda m: {"active_tools": ferramentas})

    def register_return(registro, observacao=None):
        if erro:
            raise ValueError(erro)
        chamadas.append((registro, observacao))

    monkeypatch.setattr(tool_custody_service, "register_return", register_return)
    monkeypatch.setattr("galint_flask.services.tool_custody_service.ToolCustodyService.delete_employee_photo", staticmethod(lambda m: True))


def test_delete_returns_tools_then_pdf_then_hides_the_person(app, monkeypatch):
    chamadas = []
    _custodia_falsa(monkeypatch, [
        {"saida_id": 7, "source": "saida", "descricao": "FURADEIRA", "codigo_item": "F1"},
        {"saida_id": 8, "source": "saida", "descricao": "ALICATE", "codigo_item": "F2"},
    ], chamadas)
    admin = db.session.get(Usuario, "9840737226325")

    resultado = colaborador_exclusao.excluir_colaborador(
        "8442390562553", por=admin, ferramentas_devolvidas={("saida", 7)},
    )

    assert chamadas == [(7, "Devolução na exclusão do cadastro (JEFERSON DOS SANTOS)")]
    assert resultado.pdf.startswith(b"%PDF") and resultado.ferramentas_baixadas == 1
    assert resultado.caminho_copia is not None and resultado.caminho_copia.read_bytes() == resultado.pdf
    assert resultado.nome_arquivo.startswith("EXTRATO-FELIPE-8442390562553-")

    felipe = db.session.get(Usuario, "8442390562553")
    assert felipe.excluido and felipe.excluido_por == "9840737226325" and felipe.nome == "FELIPE"
    assert felipe.senha_hash is None and felipe.barcode_token is None
    assert DeviceSession.query.filter_by(user_id="8442390562553").one().status == "revoked"
    # Some das listas e buscas; o histórico continua com o nome.
    assert "8442390562553" not in {u["matricula"] for u in user_service.list_users()}
    assert user_service.search_by_name("FELIP") == []
    assert user_service.find_by_identifier("8442390562553") is None
    assert Saida.query.filter_by(matricula="8442390562553").count() == 2
    assert colaborador_extrato.montar_extrato("8442390562553").nome == "FELIPE"
    # Um novo FELIPE pode ser cadastrado depois.
    user_service._ensure_unique_single_name("FELIPE")
    with pytest.raises(ValueError, match="já foi excluído"):
        colaborador_exclusao.excluir_colaborador("8442390562553", por=admin)


def test_delete_does_not_return_unchecked_tools(app, monkeypatch):
    chamadas = []
    _custodia_falsa(monkeypatch, [
        {"saida_id": 7, "source": "saida", "descricao": "FURADEIRA", "codigo_item": "F1"},
        {"saida_id": 8, "source": "retirada_ferramenta", "descricao": "ALICATE", "codigo_item": "F2"},
    ], chamadas)
    admin = db.session.get(Usuario, "9840737226325")

    resultado = colaborador_exclusao.excluir_colaborador("8442390562553", por=admin)

    assert chamadas == []
    assert resultado.ferramentas_baixadas == 0
    assert db.session.get(Usuario, "8442390562553").excluido


def test_delete_rejects_a_selected_tool_not_in_current_custody(app, monkeypatch):
    chamadas = []
    _custodia_falsa(monkeypatch, [
        {"saida_id": 7, "source": "saida", "descricao": "FURADEIRA", "codigo_item": "F1"},
    ], chamadas)
    admin = db.session.get(Usuario, "9840737226325")

    with pytest.raises(ValueError, match="A lista de ferramentas mudou"):
        colaborador_exclusao.excluir_colaborador(
            "8442390562553", por=admin, ferramentas_devolvidas={("saida", 8)},
        )
    assert chamadas == []
    assert not db.session.get(Usuario, "8442390562553").excluido


def test_delete_stops_when_a_tool_cannot_be_returned(app, monkeypatch):
    _custodia_falsa(monkeypatch, [{"saida_id": 7, "source": "saida", "descricao": "FURADEIRA", "codigo_item": "F1"}], [],
                    erro="Ferramenta está marcada para reparo")
    admin = db.session.get(Usuario, "9840737226325")
    with pytest.raises(ValueError, match="FURADEIRA: Ferramenta está marcada para reparo"):
        colaborador_exclusao.excluir_colaborador(
            "8442390562553", por=admin, ferramentas_devolvidas={("saida", 7)},
        )
    assert not db.session.get(Usuario, "8442390562553").excluido


def test_cannot_delete_yourself(app, monkeypatch):
    _custodia_falsa(monkeypatch, [], [])
    admin = db.session.get(Usuario, "9840737226325")
    with pytest.raises(ValueError, match="próprio cadastro"):
        colaborador_exclusao.excluir_colaborador("9840737226325", por=admin)


def test_form_only_goes_back_to_this_system():
    from galint_flask.views.users import _voltar_seguro

    app = Flask(__name__)
    for destino, esperado in (("/controle-ferramentas/funcionario/1?aba=cadastro", "/controle-ferramentas/funcionario/1?aba=cadastro"),
                              ("//site.ruim/x", "/padrao"), ("https://site.ruim", "/padrao"), ("", "/padrao")):
        with app.test_request_context("/", method="POST", data={"voltar": destino}):
            assert _voltar_seguro("/padrao") == esperado
