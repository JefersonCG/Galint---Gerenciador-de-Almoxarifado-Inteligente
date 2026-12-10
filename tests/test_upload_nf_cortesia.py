"""Upload NF: entrada só com o nome, visita "só ver" e a página Uploads NFs (09/12/2026).

Pedido do usuário (print da tela inicial e da aba Ler NF): upload de PDFs de NF-e/NFC-e pela tela inicial com "uma caixa
de login somente com o nome", os arquivos vão para a nova página "Uploads NFs" (onde se confere), "não quero mais que se
misture as lançadas com as conferir", e depois a pessoa navega "sem fazer alterações". Respostas dele: só quem tem "Pode
enviar NF", pela internet e pela rede, e o site todo só vendo.
"""
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from flask import Blueprint, Flask, jsonify
from flask_login import LoginManager
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import NFLeitura, Usuario
from tests.danfe_sample import build_danfe_pdf

ADMIN = "9001"
MARIA = "7001"
JOAO = "7002"


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


@pytest.fixture
def app(tmp_path, monkeypatch):
    import galint_flask
    from galint_flask.services import cortesia_nf, notification_router
    from galint_flask.views import auth, nf_leitura

    templates = str(Path(galint_flask.__file__).parent / "templates")
    app = Flask(__name__, instance_path=str(tmp_path))
    app.jinja_loader = ChoiceLoader([
        DictLoader({"base.html": "{% block content %}{% endblock %}{% block scripts %}{% endblock %}"}),
        FileSystemLoader(templates),
    ])
    app.jinja_env.filters["currency_br"] = lambda valor: f"R$ {valor}"
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: endpoint in app.view_functions
    app.config.update(SECRET_KEY="upload-nf", TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, GALINT_DISABLE_BACKGROUND_SERVICES=True)
    monkeypatch.setattr(notification_router.NotificationRouterService, "route_item_created", staticmethod(lambda *a, **k: None))
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula=ADMIN, nome="JEFERSON DOS SANTOS", is_admin=1, pode_enviar_nf=1),
            Usuario(matricula=MARIA, nome="MARIA DA SILVA", pode_enviar_nf=1),
            Usuario(matricula=JOAO, nome="JOÃO PEREIRA"),
        ])
        db.session.commit()
        manager = LoginManager(app)
        manager.user_loader(lambda matricula: db.session.get(Usuario, matricula))
        app.register_blueprint(auth.blueprint)
        app.register_blueprint(nf_leitura.blueprint)
        documentos = Blueprint("nf", __name__, url_prefix="/nf")
        documentos.add_url_rule("/", "nf_index", lambda: "DOCUMENTOS FISCAIS")
        app.register_blueprint(documentos)

        @app.post("/teste/gravar")
        def gravar():  # uma ação qualquer do site
            return jsonify({"success": True})

        @app.get("/configuracoes/telegram/toggle-usuario/<int:user_id>")
        def toggle_telegram(user_id):  # como a de verdade: grava por GET e só pede login
            return "GRAVOU"

        @app.get("/configuracoes/tema.css", endpoint="config.theme_css")
        def tema():
            return "body{}"

        cortesia_nf.registrar(app)
        yield app
        db.session.remove()


def _entrar(client, nome):
    return client.post("/auth/cortesia/entrar", json={"nome": nome})


def _como(client, matricula):
    from flask import g

    with client.session_transaction() as session:
        session["_user_id"] = matricula
        session["_fresh"] = True
    g.pop("_login_user", None)  # os pedidos do teste dividem o app context do fixture (e o usuário guardado no g)


def _pdf():
    return build_danfe_pdf() + f"\n%copia {datetime.now().timestamp()}\n".encode()


def test_so_quem_tem_pode_enviar_nf_entra_pelo_nome_e_administrador_nao(app):
    client = app.test_client()
    resposta = _entrar(client, "joão pereira")
    assert resposta.status_code == 403 and resposta.get_json()["mensagem"] == "NOME SEM PERMISSÃO PARA ENVIAR NF."
    resposta = _entrar(client, "Jeferson dos Santos")
    assert resposta.status_code == 403 and "ADMINISTRADOR" in resposta.get_json()["mensagem"]
    resposta = _entrar(client, "  maria  ")  # o começo do nome basta quando só ela começa assim
    dados = resposta.get_json()
    assert resposta.status_code == 200 and dados["ok"] and dados["nome"] == "MARIA DA SILVA"
    assert dados["enviar"] == "/nf/leitura/uploads/arquivo" and dados["destino"] == "/nf/"
    with client.session_transaction() as session:
        assert session["_user_id"] == MARIA and session["galint_cortesia"]["matricula"] == MARIA
        assert not session.permanent  # acaba ao fechar o navegador


def test_cinco_nomes_errados_bloqueiam_por_15_minutos(app):
    client = app.test_client()
    for _ in range(5):
        assert _entrar(client, "FULANO").status_code == 403
    resposta = _entrar(client, "MARIA DA SILVA")  # o endereço ficou bloqueado
    assert resposta.status_code == 429 and "TENTE DE NOVO" in resposta.get_json()["mensagem"]


def test_visita_envia_pdf_olha_tudo_e_nao_grava_nada(app):
    client = app.test_client()
    assert _entrar(client, "MARIA DA SILVA").status_code == 200

    pdf = _pdf()
    resposta = client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(pdf), "nf 12345.pdf")},
                           content_type="multipart/form-data")
    assert resposta.status_code == 200 and resposta.get_json()["ok"]
    leitura = NFLeitura.query.one()
    assert leitura.criado_por == MARIA and leitura.status == "lida"  # em teste a leitura roda na hora

    repetida = client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(pdf), "de novo.pdf")},
                           content_type="multipart/form-data")
    assert repetida.status_code == 409 and repetida.get_json()["repetida"]
    assert "NF 12345" in repetida.get_json()["mensagem"]
    foto = client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(b"\xff\xd8\xff"), "nf.jpg")},
                       content_type="multipart/form-data")
    assert foto.status_code == 400 and foto.get_json()["mensagem"] == "SÓ PDF."
    falso = client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(b"nao e pdf"), "nf.pdf")},
                        content_type="multipart/form-data")
    assert falso.status_code == 400

    pagina = client.get("/nf/leitura/uploads")
    html = pagina.get_data(as_text=True)
    assert pagina.status_code == 200 and "Uploads NFs" in html and "MARIA DA SILVA" in html
    assert "Conferir" not in html and "Descartar" not in html  # a visita só olha
    assert client.get(f"/nf/leitura/{leitura.id}/arquivo").status_code == 200  # e abre o PDF
    assert client.get("/nf/").status_code == 200

    gravar = client.post("/teste/gravar", json={"x": 1})
    assert gravar.status_code == 403 and gravar.get_json()["message"] == "VISITA DE CORTESIA: SÓ PARA VER."
    formulario = client.post(f"/nf/leitura/{leitura.id}/descartar", headers={"Referer": "http://localhost/nf/leitura/uploads"})
    assert formulario.status_code == 302 and formulario.headers["Location"].endswith("/nf/leitura/uploads")
    assert db.session.get(NFLeitura, leitura.id).status == "lida"

    fechada = client.get("/configuracoes/telegram/toggle-usuario/1")  # nem para olhar
    assert fechada.status_code == 302 and fechada.headers["Location"].endswith("/nf/")
    assert client.get("/configuracoes/tema.css").status_code == 200  # as cores do site continuam

    assert client.post("/auth/logout").status_code == 302  # Sair acaba a visita
    with client.session_transaction() as session:
        assert "galint_cortesia" not in session and "_user_id" not in session


def test_visita_manda_no_maximo_60_pdfs(app, monkeypatch):
    from galint_flask.services import cortesia_nf

    monkeypatch.setattr(cortesia_nf, "LIMITE_POR_VISITA", 1)
    client = app.test_client()
    assert _entrar(client, "MARIA").status_code == 200
    envio = lambda: client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(_pdf()), "nf.pdf")},
                                content_type="multipart/form-data")
    assert envio().status_code == 200
    segundo = envio()
    assert segundo.status_code == 429 and segundo.get_json()["mensagem"] == "LIMITE DE 1 PDFs POR VISITA."


def test_visita_acaba_em_30_minutos(app):
    client = app.test_client()
    assert _entrar(client, "MARIA").status_code == 200
    with client.session_transaction() as session:
        dados = dict(session["galint_cortesia"])
        dados["ate"] = (datetime.utcnow() - timedelta(seconds=1)).isoformat()
        session["galint_cortesia"] = dados
    resposta = client.get("/nf/leitura/uploads")
    assert resposta.status_code == 302 and resposta.headers["Location"].endswith("/auth/login")
    with client.session_transaction() as session:
        assert "_user_id" not in session
        assert ("info", "VISITA DE CORTESIA ENCERRADA.") in session.get("_flashes", [])


def test_ler_nf_lista_as_lancadas_e_uploads_nfs_as_que_esperam(app):
    agora = datetime.now()
    for numero, status, dias in [("1", "lendo", 0), ("2", "lida", 0), ("3", "erro", 0), ("4", "duplicada", 0),
                                 ("5", "lancada", 0), ("6", "arquivada", 1), ("7", "arquivada", 30), ("8", "descartada", 0)]:
        db.session.add(NFLeitura(arquivo_nome=f"nf{numero}.pdf", arquivo_path=f"x/{numero}.pdf", status=status,
                                 numero_documento=f"99{numero}", criado_em=agora - timedelta(days=dias), criado_por=MARIA))
    db.session.commit()
    client = app.test_client()
    _como(client, ADMIN)

    uploads = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert [n for n in "12345678" if f"<strong>99{n}</strong>" in uploads] == ["1", "2", "3", "4", "6"]
    assert "JÁ TEMOS · NF 996" in uploads and "Conferir" in uploads
    assert 'badge rounded-pill text-bg-warning">4<' in uploads  # lendo, a conferir, erro e repetida

    ler = client.get("/nf/leitura/").get_data(as_text=True)
    assert [n for n in "12345678" if f"<strong>99{n}</strong>" in ler] == ["5", "6", "7"]

    _como(client, JOAO)  # sem "Pode enviar NF" e sem visita: não vê
    assert client.get("/nf/leitura/uploads").status_code == 403


def test_fila_de_envio_mostra_tamanho_velocidade_e_tempo_e_agradece_pelo_nome(app):
    """09/12/2026, print de um programa de download: "um modal, bem estiloso com barras de progressão no estilo desse
    print. com a fila de NF subindo com contagem, contagem de minutos, tamanho do arquivo, velocidade de upload.... e ao
    finalizar o último ele manda a mensagem de agradecimento"."""
    import galint_flask

    client = app.test_client()
    _como(client, MARIA)
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert 'nome: "MARIA DA SILVA"' in html and "aoTerminar: () => window.location.reload()" in html  # na aba, recarrega
    script = (Path(galint_flask.__file__).parent / "static/js/nf-upload.js").read_text(encoding="utf-8")
    for texto in ("'ARQUIVO'", "'TAMANHO'", "'ENVIADO'", "'VELOCIDADE'", "'PROGRESSO'", "'FALTA'", "'NA FILA'", "'NF ', el('b'",
                  "bi bi-stopwatch", "`OBRIGADO, ${nome}!`", "'BOAS-VINDAS'", "🐢",
                  "window.GalintNfUpload = { enviar, guardarBoasVindas, boasVindas };"):
        assert texto in script, texto


def test_gerenciador_uploads_baixa_e_aparece_na_aba_so_quando_publicado(app):
    """09/12/2026: "quero que ele venha assim que o usuário abrir a pagina de Uploads NFs. ou um link no modal". O
    instalador do Gerenciador de Uploads NF é baixado da própria aba (só quem pode enviar) e o aviso/link só aparecem
    quando o .exe está publicado em instance/downloads."""
    from galint_flask.views import nf_leitura

    client = app.test_client()
    _como(client, MARIA)
    # Sem o .exe publicado: nada de aviso nem de link, e o download dá 404.
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert "nfbaixar" not in html and "data-gerenciador" not in html
    assert client.get("/nf/leitura/gerenciador").status_code == 404

    exe = nf_leitura._gerenciador_path()
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ teste do instalador")
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert "GERENCIADOR DE UPLOADS NF" in html and 'href="/nf/leitura/gerenciador"' in html
    assert 'data-gerenciador="/nf/leitura/gerenciador"' in html  # o modal também recebe o link
    baixa = client.get("/nf/leitura/gerenciador")
    assert baixa.status_code == 200 and baixa.data == b"MZ teste do instalador"
    assert "Gerenciador de Uploads NF.exe" in baixa.headers.get("Content-Disposition", "")
    baixa.close()  # Windows: send_file segura o arquivo até a resposta fechar (o tmp do pytest limpa o resto)

    _como(client, JOAO)  # sem "Pode enviar NF" e sem visita: não baixa
    assert client.get("/nf/leitura/gerenciador").status_code == 403


def test_miniatura_da_nf_abre_o_arquivo_e_ver_nf_saiu(app):
    """09/12/2026: "coloque aqui a imagem das NF digitalizadas e clicaveis. e remove o botão Ver NF"."""
    from PIL import Image

    client = app.test_client()
    assert _entrar(client, "MARIA DA SILVA").status_code == 200
    resposta = client.post("/nf/leitura/uploads/arquivo", data={"arquivo": (BytesIO(_pdf()), "nf 12345.pdf")},
                           content_type="multipart/form-data")
    assert resposta.status_code == 200
    leitura = NFLeitura.query.one()
    leitura.status = "arquivada"  # a que já tínhamos: antes tinha o "Ver NF"
    db.session.commit()

    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert f'<a class="nf-mini" href="/nf/leitura/{leitura.id}/arquivo" target="_blank"' in html
    # Ainda sem miniatura: a imagem espera, sem src, e a página pergunta por todas de uma vez (lentidão de 09/12/2026).
    assert f'<img data-espera="{leitura.id}" data-src="/nf/leitura/{leitura.id}/miniatura" alt="">' in html
    assert "Ver NF" not in html and 'title="Ver o arquivo"' not in html  # a miniatura abre a NF
    assert 'class="text-end text-nowrap nf-valor"' in html  # o total numa linha só

    situacao = client.get(f"/nf/leitura/miniaturas?ids={leitura.id},999999,x")
    assert situacao.get_json() == {"prontas": [], "esperando": [leitura.id], "sem": [999999]}  # entrou na fila
    assert situacao.headers["Cache-Control"] == "no-store"
    miniatura = _esperar_miniatura(client, leitura.id)
    assert miniatura.status_code == 200 and miniatura.mimetype == "image/webp"
    assert client.get(f"/nf/leitura/miniaturas?ids={leitura.id}").get_json()["prontas"] == [leitura.id]
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert f'<img src="/nf/leitura/{leitura.id}/miniatura" alt="" loading="lazy">' in html  # pronta: vai direto
    with Image.open(BytesIO(miniatura.data)) as imagem:
        assert imagem.width == 240 and imagem.height > imagem.width  # a 1ª página, em pé
    guardada = Path(app.instance_path) / "nf_leituras" / "miniaturas" / f"{leitura.id}.webp"
    feita_em = guardada.stat().st_mtime
    assert client.get(f"/nf/leitura/{leitura.id}/miniatura").status_code == 200
    assert guardada.stat().st_mtime == feita_em  # a segunda vez vem da pasta

    leitura.status = "lancada"  # "coloca essas miniaturas em Lêr NF também"
    db.session.commit()
    admin = app.test_client()
    _como(admin, ADMIN)
    ler = admin.get("/nf/leitura/").get_data(as_text=True)
    assert f'<a class="nf-mini" href="/nf/leitura/{leitura.id}/arquivo" target="_blank"' in ler and "Ver NF" not in ler
    assert 'title="Ver o arquivo"' not in ler and 'class="text-end text-nowrap nf-valor"' in ler and 'title="Imprimir"' in ler

    _como(client, JOAO)  # quem não abre o arquivo não vê a miniatura
    assert client.get(f"/nf/leitura/{leitura.id}/miniatura").status_code == 403
    assert client.get(f"/nf/leitura/miniaturas?ids={leitura.id}").get_json()["sem"] == [leitura.id]


def test_antes_de_religar_cada_miniatura_e_pedida_uma_vez(app):
    """Print do usuário sem as miniaturas: "onde está as miniaturas dos pdfs? removeu? coloca de volta". Antes de
    religar não há a rota da pergunta única: cada imagem vai com src direto (pedida uma vez, sem repetir) e o Ver NF
    continua fora. O total não quebra nos dois casos."""
    existentes = set(app.view_functions) - {"nf_leitura.miniaturas_situacao"}
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: endpoint in existentes
    leitura = NFLeitura(arquivo_nome="nf.pdf", arquivo_path="x/1.pdf", status="arquivada", numero_documento="321",
                        criado_em=datetime.now(), criado_por=MARIA)
    db.session.add(leitura)
    db.session.commit()
    client = app.test_client()
    _como(client, ADMIN)
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert f'<img src="/nf/leitura/{leitura.id}/miniatura" alt="" loading="lazy">' in html and "data-espera" not in html
    assert "Ver NF" not in html and 'class="text-end text-nowrap nf-valor"' in html

    existentes.discard("nf_leitura.miniatura")  # nem a rota de uma miniatura: voltam os botões
    html = client.get("/nf/leitura/uploads").get_data(as_text=True)
    assert 'class="nf-mini"' not in html and "Ver NF" in html and 'title="Ver o arquivo"' in html
    assert 'class="text-end text-nowrap nf-valor"' in html


def test_miniatura_de_pdf_quebrado_fica_sem_imagem(app):
    from galint_flask.services import nf_miniatura

    pasta = Path(app.instance_path) / "nf_leituras" / "x"
    pasta.mkdir(parents=True)
    (pasta / "quebrado.pdf").write_bytes(b"%PDF-1.4 sem nada")
    leitura = NFLeitura(arquivo_nome="quebrado.pdf", arquivo_path="nf_leituras/x/quebrado.pdf", status="erro",
                        criado_por=MARIA)
    db.session.add(leitura)
    db.session.commit()
    client = app.test_client()
    _como(client, ADMIN)
    assert _esperar_miniatura(client, leitura.id).status_code == 404  # a página fica com o ícone do PDF
    assert (leitura.id, (pasta / "quebrado.pdf").stat().st_mtime) in nf_miniatura._FALHARAM  # não tenta a cada abertura


def _esperar_miniatura(client, reading_id, segundos=30):
    import time

    limite = time.monotonic() + segundos
    while True:
        resposta = client.get(f"/nf/leitura/{reading_id}/miniatura")
        if resposta.status_code != 503 or time.monotonic() > limite:
            return resposta
        time.sleep(0.2)
