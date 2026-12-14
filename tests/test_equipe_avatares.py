"""Equipe (Usuários + Ferramentas numa página só) e avatares de quem não tem foto (09/12/2026).

Pedidos do usuário: "crie lugar para entrar imagens de avatares quando o usuário não tiver foto, o avatar vai entrar quando
for escolhido" e "quando vou em usuários e clico em um usuário ele abre a página de ferramentas. temos que centralizar
isso. concentrar usuários e ferramentas em uma única página, altamente gerencial e dinâmica, que seja de fácil
entendimento visual e sem excessos de verbosidade".
"""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import jinja2
import pytest
from flask import Flask, current_app
from PIL import Image
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles
from werkzeug.datastructures import FileStorage

from galint_flask.extensions import db
from galint_flask.models import Usuario
from galint_flask.services import avatares, ferramentas_painel
from galint_flask.services.tool_custody_service import ToolCustodyService
from galint_flask.services.users import UserPayload, user_service

ADMIN = "9001"
FELIPE = "8442390562553"
MARIA = "7001"
TEMPLATES = Path(__file__).resolve().parents[1] / "galint_flask" / "templates"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _png(cor="red", tamanho=(400, 300)) -> bytes:
    saida = BytesIO()
    Image.new("RGB", tamanho, cor).save(saida, "PNG")
    return saida.getvalue()


@pytest.fixture
def app(tmp_path):
    # root_path no tmp: avatares e fotos ficam em <tmp>/static (fora do repositório).
    app = Flask(__name__, root_path=str(tmp_path), template_folder=str(TEMPLATES))
    app.config.update(SECRET_KEY="equipe", TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, GALINT_DISABLE_BACKGROUND_SERVICES=True)
    padrao = tmp_path / "static" / "img" / "avatares"
    padrao.mkdir(parents=True)
    (padrao / "ZELADOR.png").write_bytes(_png("teal", (256, 256)))
    (padrao / "CREDITOS.txt").write_text("CC0", encoding="utf-8")
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=ADMIN, nome="JEFERSON DOS SANTOS", setor="ALMOXARIFADO", is_admin=1, is_standard=1),
            Usuario(matricula=FELIPE, nome="FELIPE", setor="ZELADOR", cargo="ZELADOR", is_standard=1, app_so_retirada=1,
                    plantao_inicio="07:00", plantao_fim="19:00"),
            Usuario(matricula=MARIA, nome="MARIA DA SILVA", setor="SUPERVISOR", cargo="FINANCEIRO", is_standard=1, pode_enviar_nf=1),
            Usuario(matricula="5001", nome="ANTIGO", setor="PINTOR", excluido_em=datetime(2026, 12, 1, 9, 0)),
        ])
        db.session.commit()
        yield app
        db.session.remove()


# ---------- avatares ----------

def test_galeria_tem_os_padroes_e_recusa_caminho_de_fora(app):
    assert avatares.listar() == [{"caminho": "img/avatares/ZELADOR.png", "acrescentado": False, "nome": "ZELADOR",
                                  "setores": ["ZELADOR"]}]  # o CREDITOS.txt não entra
    assert avatares.valido("img/avatares/ZELADOR.png")
    for ruim in ("img/avatares/../avatares/ZELADOR.png", "img/avatares/nao-existe.png", "uploads/funcionarios/9001.png",
                 "../static/img/avatares/ZELADOR.png", "img/avatares/CREDITOS.txt", "", None):
        assert not avatares.valido(ruim), ruim


def test_avatar_acrescentado_vira_quadrado_webp_e_so_ele_sai(app, tmp_path):
    gravados, erros = avatares.acrescentar([
        FileStorage(BytesIO(_png()), "meu avatar.png"),
        FileStorage(BytesIO(b"isto nao e imagem"), "falso.png"),
        FileStorage(BytesIO(b"%PDF-1.4"), "nf.pdf"),
    ])
    assert len(gravados) == 1 and gravados[0].startswith("uploads/avatares/") and gravados[0].endswith(".webp")
    assert erros == ["falso.png: NÃO É UMA IMAGEM.", "nf.pdf: SÓ PNG, JPG, WEBP OU GIF."]
    with Image.open(tmp_path / "static" / gravados[0]) as imagem:
        assert imagem.size == (256, 256) and imagem.format == "WEBP"
    assert [a["acrescentado"] for a in avatares.listar()] == [False, True]
    assert not avatares.remover("img/avatares/ZELADOR.png")  # os padrões do sistema não saem
    assert avatares.remover(gravados[0]) and not (tmp_path / "static" / gravados[0]).exists()
    with pytest.raises(ValueError):
        avatares.acrescentar([FileStorage(BytesIO(_png()), f"{n}.png") for n in range(avatares.MAXIMO_POR_ENVIO + 1)])


def _payload(**extra):
    base = dict(matricula=FELIPE, nome="FELIPE", setor="ZELADOR", cargo="ZELADOR", senha=None, is_admin=False,
                is_standard=True, app_so_retirada=True, plantao_inicio="07:00", plantao_fim="19:00")
    base.update(extra)
    return UserPayload(**base)


def test_cadastro_guarda_o_avatar_e_a_foto_continua_mandando(app, tmp_path):
    user_service.update_user(FELIPE, _payload(avatar="img/avatares/ZELADOR.png", avatar_informado=True))
    assert db.session.get(Usuario, FELIPE).avatar == "img/avatares/ZELADOR.png"
    assert ToolCustodyService.get_employee_photo_path(FELIPE) == "img/avatares/ZELADOR.png"

    user_service.update_user(FELIPE, _payload())  # formulário sem o campo: não mexe
    assert db.session.get(Usuario, FELIPE).avatar == "img/avatares/ZELADOR.png"
    user_service.update_user(FELIPE, _payload(avatar="../../.env", avatar_informado=True))  # caminho de fora: limpa
    assert db.session.get(Usuario, FELIPE).avatar is None
    user_service.update_user(FELIPE, _payload(avatar="img/avatares/ZELADOR.png", avatar_informado=True))

    fotos = tmp_path / "static" / "uploads" / "funcionarios"
    fotos.mkdir(parents=True, exist_ok=True)  # a busca da foto já cria a pasta
    (fotos / f"{FELIPE}.jpg").write_bytes(b"jpg")
    assert ToolCustodyService.get_employee_photo_path(FELIPE) == f"uploads/funcionarios/{FELIPE}.jpg"
    assert ToolCustodyService.get_employee_real_photo_path(MARIA) is None
    assert ToolCustodyService.get_employee_photo_path(MARIA) is None  # sem foto e sem avatar: iniciais


def test_rotas_da_galeria_so_para_administrador_e_apagar_limpa_quem_usava(app):
    from flask_login import LoginManager

    from galint_flask.views import users as users_view

    app.register_blueprint(users_view.blueprint)
    quem = {"matricula": ADMIN}
    LoginManager(app).request_loader(lambda _request: db.session.get(Usuario, quem["matricula"]))
    client = app.test_client()

    enviado = client.post("/usuarios/avatares", data={"avatares": [(BytesIO(_png("blue")), "a.png"), (BytesIO(_png("green")), "b.jpg")]},
                          content_type="multipart/form-data").get_json()
    assert enviado["ok"] and len(enviado["gravados"]) == 2 and len(enviado["galeria"]) == 3
    assert enviado["galeria"][0]["url"] == "/static/img/avatares/ZELADOR.png"
    caminho = enviado["gravados"][0]
    db.session.get(Usuario, MARIA).avatar = caminho
    db.session.commit()

    assert client.post("/usuarios/avatares/remover", json={"caminho": "img/avatares/ZELADOR.png"}).status_code == 400
    removido = client.post("/usuarios/avatares/remover", json={"caminho": caminho}).get_json()
    assert removido["ok"] and len(removido["galeria"]) == 2
    db.session.expire_all()
    assert db.session.get(Usuario, MARIA).avatar is None

    quem["matricula"] = FELIPE  # não administrador
    from flask import g

    g.pop("_login_user", None)  # os pedidos do teste dividem o app context do fixture (e o usuário guardado no g)
    assert client.post("/usuarios/avatares", data={}, content_type="multipart/form-data").status_code == 403
    assert client.post("/usuarios/avatares/remover", json={"caminho": caminho}).status_code == 403


def _ambiente_templates(app):
    app.jinja_loader = jinja2.ChoiceLoader([
        jinja2.DictLoader({"base.html": "{% block extra_css %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}),
        jinja2.FileSystemLoader(str(TEMPLATES)),
    ])
    app.jinja_env.undefined = jinja2.ChainableUndefined
    for nome in ("format_local", "number_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[nome] = lambda valor, *args, **kwargs: str(valor)
    app.jinja_env.filters["currency_br"] = lambda valor, *args, **kwargs: f"R$ {float(valor or 0):.2f}".replace(".", ",")
    for nome in ("build_sidebar_navigation", "system_image_path", "system_image_url", "csrf_token"):
        app.jinja_env.globals[nome] = lambda *args, **kwargs: ""
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: True
    app.jinja_env.globals["avatares_galeria"] = lambda: [
        {**a, "url": f"/static/{a['caminho']}"} for a in avatares.listar()
    ]
    app.jinja_env.globals["url_for"] = lambda endpoint, **kwargs: (
        f"/static/{kwargs['filename']}" if endpoint == "static" else f"/{endpoint}"
    )


def test_formularios_trazem_o_circulo_do_avatar_e_a_galeria(app):
    _ambiente_templates(app)
    cadastro = {"matricula": FELIPE, "nome": "FELIPE", "setor": "ZELADOR", "cargo": "ZELADOR", "is_admin": False,
                "is_standard": True, "pode_ajustar_estoque": False, "app_so_retirada": True, "pode_enviar_nf": False,
                "plantao_inicio": "07:00", "plantao_fim": "19:00", "avatar": "img/avatares/ZELADOR.png"}
    from tests.test_colaborador_pagina import _employee

    with app.test_request_context("/"):
        detalhe = app.jinja_env.get_template("tool_custody/detail.html").render(
            employee=_employee(), aba="cadastro", pode_gerir=True, excluido_em=None, valor_em_posse=0, extrato=None,
            cadastro=cadastro, foto_real=None, setores=["ZELADOR"], telegram_ativo=False,
            relatorio_inicio_padrao="2026-12-01", relatorio_fim_padrao="2026-12-09",
            current_user=SimpleNamespace(matricula=ADMIN, is_admin=True, is_authenticated=True),
        )
        novo = app.jinja_env.get_template("users/form.html").render(
            usuario=None, matricula_sugerida="1234567890128", setores_existentes=[],
            current_user=SimpleNamespace(matricula=ADMIN, is_admin=True, is_authenticated=True),
        )
    for html in (detalhe, novo):
        assert 'name="avatar"' in html and 'id="avatarModal"' in html and "data-avatar-arquivos" in html
        assert 'data-caminho="img/avatares/ZELADOR.png"' in html and "Foto ou avatar" in html
    assert 'value="img/avatares/ZELADOR.png"' in detalhe and 'src="/static/img/avatares/ZELADOR.png"' in detalhe
    assert 'id="cad-foto-remover"' not in detalhe  # avatar não é foto: nada para remover
    assert 'data-setor="ZELADOR"' in detalhe and 'data-setores="|ZELADOR|"' in detalhe and 'title="ZELADOR"' in detalhe


# ---------- Equipe ----------

def test_equipe_tem_todo_mundo_ativo_com_cadastro_e_custodia(app, monkeypatch):
    monkeypatch.setattr(ferramentas_painel, "colaboradores", lambda **_kwargs: {"linhas": [{
        "matricula": FELIPE, "grupo": "ZELADORIA", "permanentes": 2, "diarias": 1, "pendencias": 1, "ocorrencias": 0,
        "dias_mais_antiga": 4, "valor": 450.0, "ultimo_movimento": "08/12/2026 10:00", "ultimo_movimento_em": "2026-12-08T10:00:00",
        "bolsa": "BOLSA 3", "tem_kit": True,
    }], "grupos": [], "valor_total": 450.0, "bolsas": 1})
    db.session.get(Usuario, MARIA).avatar = "img/avatares/ZELADOR.png"
    db.session.commit()

    equipe = ferramentas_painel.equipe(employees=[])
    por_nome = {linha["nome"]: linha for linha in equipe["linhas"]}
    assert set(por_nome) == {"JEFERSON DOS SANTOS", "FELIPE", "MARIA DA SILVA"}  # o excluído não entra
    felipe = por_nome["FELIPE"]
    assert felipe["ferramentas"] == 3 and felipe["situacao"] == "pendencia" and felipe["valor"] == 450.0
    assert felipe["app_so_retirada"] and felipe["plantao"] == "07:00–19:00" and felipe["sem_foto"]
    assert felipe["foto"] == "img/avatares/ZELADOR.png"  # sem escolher: o avatar do setor (09/12/2026)
    assert por_nome["MARIA DA SILVA"]["foto"] == "img/avatares/ZELADOR.png" and por_nome["MARIA DA SILVA"]["envia_nf"]
    assert por_nome["JEFERSON DOS SANTOS"]["situacao"] == "livre" and por_nome["JEFERSON DOS SANTOS"]["ferramentas"] == 0
    assert equipe["total"] == 3 and equipe["com_ferramenta"] == 1 and equipe["pendencias"] == 1
    assert equipe["valor_total"] == 450.0 and equipe["sem_foto"] == 3  # sem foto de verdade (o avatar não conta)
    assert equipe["setores"] == ["ALMOXARIFADO", "SUPERVISOR", "ZELADOR"]


@pytest.mark.parametrize("pode_gerir", [True, False])
def test_aba_equipe_renderiza_com_filtros_na_tela(app, monkeypatch, pode_gerir):
    _ambiente_templates(app)
    monkeypatch.setattr(ferramentas_painel, "colaboradores", lambda **_kwargs: {"linhas": [], "grupos": [], "valor_total": 0, "bolsas": 0})
    equipe = ferramentas_painel.equipe(employees=[])
    antigo = db.session.get(Usuario, "5001")
    resumo = {"colaboradores": 0, "ferramentas": 0, "alertas": 0, "devolucoes_hoje": 2, "reparo_abertos": 1, "perdas": 0,
              "perdas_valor": 0, "reparo": {}}
    with app.test_request_context("/ferramentas/?aba=colaboradores&pendencias=1"):
        html = app.jinja_env.get_template("ferramentas/index.html").render(
            aba="colaboradores", resumo=resumo, pode_gerir=pode_gerir, equipe=equipe,
            filtros={"busca": "", "grupo": "todos", "custodia": "todos", "so_pendencias": True, "setor": "", "perfil": ""},
            ex_colaboradores=[antigo], ex_ferramentas_por_matricula={},
            current_user=SimpleNamespace(matricula=ADMIN, is_admin=pode_gerir, is_authenticated=True),
        )
    assert "Equipe <span class=\"gf-chip\">3</span>" in html
    assert html.count('data-url="/tool_custody.employee_detail"') == 4  # 3 ativos + o ex-funcionário (escondido)
    assert 'data-visao="pendencia"' in html and 'id="eq-filtros" data-visao="pendencia"' in html
    assert "Ex-funcionários (1)" in html and 'class="eq-pessoa eq-ex" hidden' in html
    assert ("Novo usuário" in html) is pode_gerir
    assert ('id="eq-perfil"' in html) is pode_gerir
    assert ('title="Cadastro"' in html) is pode_gerir
    assert "Atrasadas" not in html  # a faixa antiga sai na aba Equipe
    assert 'name="busca"' not in html  # o formulário antigo (com Filtrar) não aparece


def test_equipe_em_grupos_por_setor_com_as_pessoas_dentro(app, monkeypatch):
    """09/12/2026: "preciso que crie grupo dos setores e colocar os funcionários dentro"."""
    _ambiente_templates(app)
    app.jinja_env.globals["avatar_automatico"] = lambda setor=None, cargo=None, admin=False: avatares.automatico(setor, cargo, admin)
    monkeypatch.setattr(ferramentas_painel, "colaboradores", lambda **_kwargs: {"linhas": [], "grupos": [], "valor_total": 0, "bolsas": 0})
    equipe = ferramentas_painel.equipe(employees=[])
    resumo = {"colaboradores": 0, "ferramentas": 0, "alertas": 0, "devolucoes_hoje": 0, "reparo_abertos": 0, "perdas": 0,
              "perdas_valor": 0, "reparo": {}}
    with app.test_request_context("/ferramentas/?aba=colaboradores"):
        html = app.jinja_env.get_template("ferramentas/index.html").render(
            aba="colaboradores", resumo=resumo, pode_gerir=True, equipe=equipe,
            filtros={"busca": "", "grupo": "todos", "custodia": "todos", "so_pendencias": False, "setor": "", "perfil": ""},
            ex_colaboradores=[db.session.get(Usuario, "5001")], ex_ferramentas_por_matricula={},
            current_user=SimpleNamespace(matricula=ADMIN, is_admin=True, is_authenticated=True),
        )
    # 09/12/2026, depois: "crie cards elaborados para os setores e dentro dos cards os funcionários".
    grupos = re.findall(r'<section class="eq-setor" data-grupo="([^"]*)">', html)
    assert sorted(grupos) == ["ALMOXARIFADO", "PINTOR", "SUPERVISOR", "ZELADOR"]  # um card por setor (o ex-funcionário também)
    zelador = html.split('data-grupo="ZELADOR"')[1].split("</section>")[0]
    assert 'src="/static/img/avatares/ZELADOR.png"' in zelador.split("</header>")[0]  # avatar do setor no cabeçalho
    assert f'id="eq-{FELIPE}"' in zelador  # a pessoa já vem dentro do card do setor dela
    assert 'data-setor="ZELADOR" data-cargo="ZELADOR"' in zelador
    for marca in ("data-g-pessoas", "data-g-com", "data-g-valor", "data-g-ferr", "data-g-perm", "data-g-diar", "data-g-pend",
                  'class="eq-barra"', 'data-leg="pendencia"', 'data-leg="livre"'):
        assert html.count(marca) >= 4, marca
    assert 'id="eq-todos"' in html and 'id="eq-ordem"' in html and '<th ' not in html.split('id="eq-setores"')[1]
    assert '<div class="eq-funcao" title="Função">FINANCEIRO</div>' in html  # o setor já está no card
    assert 'class="eq-pessoa eq-ex" hidden data-ex="1"' in html.split('data-grupo="PINTOR"')[1].split("</section>")[0]


def test_avatares_v3_dois_por_setor_e_o_primeiro_e_o_automatico(app):
    """09/12/2026: "temos uma pasta zipada com novos 'avatares v3' ... coloca eles dentro do sistema"."""
    padrao = Path(current_app.root_path) / "static" / "img" / "avatares"
    for nome in ("SUPERVISOR_2.png", "SUPERVISOR.png", "JARDIM_2.png", "JARDIM.png"):
        (padrao / nome).write_bytes(_png("blue", (64, 64)))
    por_caminho = {a["caminho"]: a for a in avatares.listar()}
    assert por_caminho["img/avatares/SUPERVISOR_2.png"]["nome"] == "SUPERVISOR"
    assert por_caminho["img/avatares/SUPERVISOR_2.png"]["setores"] == ["SUPERVISOR"]  # o 2º vale para o mesmo setor
    assert por_caminho["img/avatares/JARDIM_2.png"]["nome"] == "JARDIM"
    assert avatares.automatico("SUPERVISOR") == "img/avatares/SUPERVISOR.png"  # o automático é o 1º
    assert avatares.automatico("JARDINEIRO TERCEIRIZADO") == "img/avatares/JARDIM.png"
    assert avatares.valido("img/avatares/SUPERVISOR_2.png")


def test_a_pasta_do_sistema_tem_os_avatares_v3_em_pares():
    pasta = TEMPLATES.parent / "static" / "img" / "avatares"
    nomes = sorted(p.stem for p in pasta.glob("*.png"))
    # 14/12/2026: entrou o GUARDIÃO DE PISCINA (negro e caucasiano), virando 14 setores (28 arquivos).
    assert len(nomes) == 28
    assert all(nome[:-2] in nomes for nome in nomes if nome.endswith("_2")) and sum(n.endswith("_2") for n in nomes) == 14
    for nome in ("GERENTE", "TERCEIRIZADOS_2", "JARDIM", "GUARDIAO", "GUARDIAO_2"):  # GERENTE.png é o escolhido por alguém em produção
        with Image.open(pasta / f"{nome}.png") as imagem:
            assert imagem.size == (320, 320) and imagem.convert("RGBA").getchannel("A").getextrema()[0] == 0  # fundo transparente


def test_salvar_o_cadastro_volta_para_a_equipe(app):
    """09/12/2026, print do cadastro do AUGUSTO: "ao clicar em salvar voltar a pagina dos funcionários"."""
    from flask_login import LoginManager

    from galint_flask.views import users as users_view

    app.register_blueprint(users_view.blueprint)
    LoginManager(app).request_loader(lambda _request: db.session.get(Usuario, ADMIN))
    client = app.test_client()
    voltar = f"/controle-ferramentas/funcionario/{FELIPE}?aba=cadastro"
    depois = f"/ferramentas/?aba=colaboradores#eq-{FELIPE}"
    dados = {"nome": "FELIPE", "setor": "ZELADOR", "cargo": "ZELADOR", "voltar": voltar, "depois": depois}
    salvo = client.post(f"/usuarios/{FELIPE}/editar", data={**dados, "is_standard": "1"})
    assert salvo.status_code == 302 and salvo.headers["Location"].endswith(depois)
    com_erro = client.post(f"/usuarios/{FELIPE}/editar", data=dados)  # sem perfil: fica no cadastro, com o aviso
    assert com_erro.status_code == 302 and com_erro.headers["Location"].endswith(voltar)
    fora = client.post(f"/usuarios/{FELIPE}/editar", data={**dados, "is_standard": "1", "depois": "//site.ruim/x"})
    assert fora.headers["Location"].endswith(voltar)  # endereço de fora não vale


def test_usuarios_leva_para_a_equipe_e_o_menu_juntou_os_dois(app):
    from flask_login import LoginManager

    from galint_flask.views import ferramentas as ferramentas_view
    from galint_flask.views import users as users_view

    app.register_blueprint(users_view.blueprint)
    app.register_blueprint(ferramentas_view.blueprint)
    LoginManager(app).request_loader(lambda _request: db.session.get(Usuario, ADMIN))
    client = app.test_client()
    resposta = client.get("/usuarios/?setor=ZELADOR")
    assert resposta.status_code == 302
    assert resposta.headers["Location"].endswith("/ferramentas/?aba=colaboradores&setor=ZELADOR")

    fonte = (Path(__file__).resolve().parents[1] / "galint_flask" / "sidebar_navigation.py").read_text(encoding="utf-8")
    assert '_link_item("Equipe e Ferramentas", ferramentas_url' in fonte
    assert '_link_item("Usuários"' not in fonte and '"/usuarios"' in fonte


def test_sem_escolha_vale_o_avatar_do_setor_depois_o_do_cargo(app):
    """09/12/2026, print do JENIFER com "J" no círculo: "é para entrar o avatar aqui... coloca em todos os seus
    respectivos avatares". Nada é gravado: o avatar automático vem do setor (depois do cargo)."""
    from types import SimpleNamespace

    padrao = Path(current_app.root_path) / "static" / "img" / "avatares"
    for nome in ("SUPERVISOR", "OFICIAL_DE_MANUTENCAO", "TERCEIRIZADOS", "PISCINA", "ALMOXARIFADO"):
        (padrao / f"{nome}.png").write_bytes(_png("teal", (256, 256)))
    assert avatares.automatico("SUPERVISOR", "FINACEIRO") == "img/avatares/SUPERVISOR.png"  # a JENIFER
    assert avatares.automatico("1/2 OFICIAL DE MANUTENÇÃO") == "img/avatares/OFICIAL_DE_MANUTENCAO.png"
    assert avatares.automatico("Tercerizados", "BATEDOR") == "img/avatares/TERCEIRIZADOS.png"
    assert avatares.automatico("SETOR QUALQUER", "piscina") == "img/avatares/PISCINA.png"  # pelo cargo
    assert avatares.automatico("TI", "ADMINISTRADOR", admin=True) == "img/avatares/ALMOXARIFADO.png"
    assert avatares.automatico("TI", "ADMINISTRADOR") is None and avatares.automatico(None, None) is None
    pessoa = SimpleNamespace(avatar="", setor="ZELADOR", cargo="", is_admin=0)
    assert avatares.do_usuario(pessoa) == "img/avatares/ZELADOR.png"
    pessoa.avatar = "img/avatares/PISCINA.png"
    assert avatares.do_usuario(pessoa) == "img/avatares/PISCINA.png"  # o escolhido manda
    pessoa.avatar = "uploads/avatares/apagado.webp"
    assert avatares.do_usuario(pessoa) == "img/avatares/ZELADOR.png"  # o escolhido sumiu: volta ao do setor
    assert ToolCustodyService.get_employee_photo_path(MARIA) == "img/avatares/SUPERVISOR.png"

