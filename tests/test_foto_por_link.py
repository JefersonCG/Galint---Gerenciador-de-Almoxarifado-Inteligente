"""A foto por link volta para o editor do item (17/12/2026).

Print do usuário: modal "Buscar imagem do item" aberto na CAPA DE CHUVA AMARELA GG, com "Sem foto" no item e
no quadro do editor — "eu coloquei o link da imagem no cadastro, mas o mesmo não está voltando para o editor
de itens".

A foto era gravada (banco e disco), mas a tela só a mostrava depois de um window.location.reload() de 800 ms:
quem fechava o modal, salvava o cadastro em seguida ou estava com o servidor lento continuava vendo "Sem foto".
Pior: quando a sessão caía, a resposta era a tela de entrada (HTML, HTTP 200) e o sistema dizia "foto aplicada"
assim mesmo. Agora a foto entra na tela na hora e a recusa vem com o motivo.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
from pathlib import Path

import jinja2
import pytest
from flask import Flask

RAIZ = Path(__file__).resolve().parents[1]
TEMPLATES = RAIZ / "galint_flask" / "templates"
FORM = TEMPLATES / "inventory" / "form.html"


# ---------------------------------------------------------------- serviço que baixa a imagem


class _Resposta:
    def __init__(self, *, status: int = 200, tipo: str = "image/png", corpo: bytes = b""):
        self.status_code = status
        self.headers = {"Content-Type": tipo}
        self._corpo = corpo

    def iter_content(self, chunk_size: int = 8192):
        for inicio in range(0, len(self._corpo), chunk_size):
            yield self._corpo[inicio:inicio + chunk_size]


def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (120, 90), (250, 204, 21)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def servico(tmp_path, monkeypatch):
    """App mínimo só para o root_path — nada de create_app, nada de banco."""
    from galint_flask.services.item_foto_service import ItemFotoService

    app = Flask(__name__, root_path=str(tmp_path))
    monkeypatch.setattr(ItemFotoService, "_is_private_host", staticmethod(lambda host: False))
    with app.app_context():
        yield ItemFotoService


def _responder(monkeypatch, resposta, registro: list | None = None):
    import requests

    def falso_get(url, **kwargs):
        if registro is not None:
            registro.append((url, kwargs.get("headers") or {}))
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.setattr(requests, "get", falso_get)


def test_imagem_boa_e_salva_e_devolve_o_caminho(servico, monkeypatch, tmp_path):
    _responder(monkeypatch, _Resposta(corpo=_png()))

    caminho = servico.download_foto_from_url("https://loja.com/capa.png", "284552545725")

    assert caminho.startswith("uploads/itens/284552545725_")
    assert (tmp_path / "static" / caminho).exists()


def test_link_de_pagina_diz_o_motivo_e_o_que_fazer(servico, monkeypatch):
    _responder(monkeypatch, _Resposta(tipo="text/html; charset=utf-8", corpo=b"<html>"))

    with pytest.raises(ValueError) as erro:
        servico.download_foto_from_url("https://www.google.com/imgres?imgurl=x", "CAPA")

    assert "PÁGINA" in str(erro.value)
    assert "ENDEREÇO DA IMAGEM" in str(erro.value)


def test_site_que_recusa_diz_o_codigo(servico, monkeypatch):
    _responder(monkeypatch, _Resposta(status=403, corpo=b""))

    with pytest.raises(ValueError) as erro:
        servico.download_foto_from_url("https://loja.com/capa.jpg", "CAPA")

    assert "HTTP 403" in str(erro.value)


def test_site_fora_do_ar_diz_que_nao_respondeu(servico, monkeypatch):
    import requests

    _responder(monkeypatch, requests.exceptions.ConnectTimeout("estourou"))

    with pytest.raises(ValueError) as erro:
        servico.download_foto_from_url("https://loja.com/capa.jpg", "CAPA")

    assert "NÃO RESPONDEU" in str(erro.value)


def test_arquivo_que_nao_e_imagem_nao_vira_foto(servico, monkeypatch):
    _responder(monkeypatch, _Resposta(tipo="", corpo=b"nao sou imagem"))

    with pytest.raises(ValueError) as erro:
        servico.download_foto_from_url("https://loja.com/capa.jpg", "CAPA")

    assert "NÃO É UMA IMAGEM" in str(erro.value)


def test_o_servidor_se_apresenta_como_navegador(servico, monkeypatch):
    """Com o User-Agent antigo ("GALINT/1.0") boa parte das lojas devolvia HTTP 403 e a foto não vinha."""
    registro: list = []
    _responder(monkeypatch, _Resposta(corpo=_png()), registro)

    servico.download_foto_from_url("https://loja.com/capa.png", "CAPA")

    cabecalhos = registro[0][1]
    assert "Mozilla/5.0" in cabecalhos.get("User-Agent", "")
    assert "GALINT/1.0" not in cabecalhos.get("User-Agent", "")
    assert cabecalhos.get("Accept", "").startswith("image/")


def test_todas_as_recusas_falam_em_maiusculas(servico, monkeypatch):
    _responder(monkeypatch, _Resposta(tipo="text/html", corpo=b"<html>"))
    casos = [
        ("ftp://loja.com/capa.jpg", None),
        ("https://loja.com/pagina", None),
    ]
    for endereco, _ in casos:
        with pytest.raises(ValueError) as erro:
            servico.download_foto_from_url(endereco, "CAPA")
        texto = str(erro.value)
        assert texto == texto.upper(), texto


# ---------------------------------------------------------------- o editor mostra a foto


class _Usuario:
    is_authenticated = True
    is_admin = True
    setor = "ALMOXARIFADO"
    cargo = "ADMINISTRADOR"


def _desenhar_editor(**contexto) -> str:
    chamados: list[str] = []

    class Qualquer(jinja2.ChainableUndefined):
        def __call__(self, *args, **kwargs):
            if self._undefined_obj is jinja2.utils.missing and self._undefined_name:
                chamados.append(self._undefined_name)
            return self

        def __iter__(self):
            return iter(())

        def __len__(self):
            return 0

    app = Flask(__name__, template_folder=str(TEMPLATES))
    app.config.update(SECRET_KEY="foto", SERVER_NAME="localhost")
    app.jinja_env.undefined = Qualquer
    for nome in ("format_local", "number_br", "currency_br", "percent_br", "datetime_br"):
        app.jinja_env.filters[nome] = lambda valor, *a, **k: str(valor)
    app.jinja_env.globals.update(
        endpoint_exists=lambda *a, **k: True,
        build_sidebar_navigation=lambda *a, **k: [],
        system_image_path=lambda *a, **k: "",
        system_image_url=lambda *a, **k: "",
        csrf_token=lambda *a, **k: "",
        nf_uploads_pendentes=lambda *a, **k: 0,
        gerenciador_uploads_disponivel=lambda *a, **k: False,
        url_for=lambda endpoint, **k: "/" + str(k.get("filename") or endpoint),
        current_user=_Usuario(),
    )
    with app.test_request_context("/"):
        return app.jinja_env.get_template("inventory/form.html").render(**contexto)


def test_item_com_foto_mostra_a_imagem_no_editor():
    html = _desenhar_editor(item={"codigo_item": "284552545725", "descricao": "CAPA DE CHUVA AMARELA GG",
                                  "foto_path": "uploads/itens/284552545725_20261217_105815.webp"})

    quadro = html[html.index('<div class="identification-media-stage">'):]
    quadro = quadro[:quadro.index("identification-media-actions")]
    assert "284552545725_20261217_105815.webp" in quadro
    assert "Sem foto" not in quadro


def test_item_sem_foto_mostra_o_aviso():
    html = _desenhar_editor(item={"codigo_item": "CAPA", "descricao": "CAPA DE CHUVA AMARELA GG"})

    quadro = html[html.index('<div class="identification-media-stage">'):]
    quadro = quadro[:quadro.index("identification-media-actions")]
    assert "Sem foto" in quadro


# ---------------------------------------------------------------- o que o botão faz depois de aplicar


def _script_do_editor() -> str:
    return FORM.read_text(encoding="utf-8")


def test_o_sucesso_nao_recarrega_a_pagina_quando_a_foto_veio():
    bloco = _script_do_editor()
    trecho = bloco[bloco.index("const fotoPath = String(data.foto_path"):]
    trecho = trecho[:trecho.index("} catch (err)")]

    assert "pintarFotoNoEditor(fotoPath)" in trecho
    # o reload continua como alternativa, mas só no "else" — quando o servidor não disse qual é a foto
    assert trecho.index("pintarFotoNoEditor") < trecho.index("window.location.reload")


def test_resposta_da_tela_de_entrada_nao_passa_por_sucesso():
    bloco = _script_do_editor()
    trecho = bloco[bloco.index("/api/itens/foto/url`"):]
    trecho = trecho[:trecho.index("} catch (err)")]

    assert "data.success !== true" in trecho
    assert "data.success === false" not in trecho
    assert "A SESSÃO CAIU" in trecho


def test_o_botao_aplicar_so_trava_sem_link_ou_sem_codigo():
    bloco = _script_do_editor()
    trecho = bloco[bloco.index("const syncFotoApplyButton"):]
    trecho = trecho[:trecho.index("const applyDetectedFotoUrl")]

    assert "isLikelyImageUrl" not in trecho, "o botão voltou a adivinhar se o link é imagem"
    assert "confirmFotoUrl.disabled = !(hasUrl && hasCodigo);" in trecho


# ---------------------------------------------------------------- a função que pinta a foto, rodando de verdade

_HARNESS = """
let currentItemPhotoPath = '';

// Como o DOM de verdade: appendChild ACRESCENTA (o "Sem foto" que já estava lá continua), e só
// innerHTML = '' limpa o quadro.
const stage = {
  _filhos: [],
  _html: '<div class="identification-media-placeholder">Sem foto</div>',
  get innerHTML() { return this._html + this._filhos.map((f) => `<img src="${f.src}">`).join(''); },
  set innerHTML(valor) { this._html = valor; this._filhos = []; },
  querySelector(sel) { return this._filhos.find((f) => f.tag === sel) || null; },
  appendChild(f) { this._filhos.push(f); return f; }
};

globalThis.document = {
  documentElement: { dataset: { scriptRoot: '' } },
  querySelector(sel) { return sel === '.identification-media-stage' ? stage : null; },
  createElement(tag) { return { tag, alt: '', src: '' }; }
};
globalThis.window = { location: { origin: 'http://10.0.0.245:5000', reload() { throw new Error('recarregou'); } } };

__TRECHO__

const resultado = {
  vazio: pintarFotoNoEditor(''),
  aplicou: pintarFotoNoEditor('uploads/itens/284552545725_20261217_105815.webp'),
  src: (stage.querySelector('img') || {}).src || '',
  innerHTML: stage.innerHTML,
  guardado: currentItemPhotoPath,
  denovo: pintarFotoNoEditor('uploads/itens/outra.webp'),
  filhos: stage._filhos.length
};
console.log(JSON.stringify(resultado));
"""


def test_a_foto_entra_no_quadro_do_editor_na_hora(tmp_path):
    node = next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)
    if node is None:
        pytest.skip("Node não instalado")

    bloco = _script_do_editor()
    inicio = bloco.index("    function getScriptRoot()")
    fim = bloco.index("    const setFotoAssistentePreview")
    trecho = bloco[inicio:fim]
    assert "pintarFotoNoEditor" in trecho

    arquivo = tmp_path / "foto.mjs"
    arquivo.write_text(_HARNESS.replace("__TRECHO__", trecho), encoding="utf-8")
    saida = subprocess.run([str(node), str(arquivo)], capture_output=True, text=True, encoding="utf-8")
    assert saida.returncode == 0, saida.stderr[:900]
    resultado = json.loads(saida.stdout.strip().splitlines()[-1])

    assert resultado["vazio"] is False, "sem caminho não mexe no quadro"
    assert resultado["aplicou"] is True
    assert "284552545725_20261217_105815.webp" in resultado["src"]
    assert "Sem foto" not in resultado["innerHTML"], "o aviso Sem foto continuou na tela, ao lado da foto"
    assert "284552545725_20261217_105815.webp" in resultado["innerHTML"]
    assert resultado["guardado"].endswith("105815.webp"), "reabrir o modal mostraria a foto velha"
    assert resultado["denovo"] is True
    assert resultado["filhos"] == 1, "cada foto nova criou uma imagem a mais"


def test_o_caminho_da_foto_leva_o_script_root_e_a_versao():
    bloco = _script_do_editor()
    trecho = bloco[bloco.index("const buildStaticItemPhotoUrl"):]
    trecho = trecho[:trecho.index("const pintarFotoNoEditor")]

    assert "getScriptRoot()" in trecho
    assert "?v=" in trecho, "sem versão o navegador mostraria a foto antiga do cache"


def test_as_mensagens_do_assistente_falam_em_maiusculas():
    bloco = _script_do_editor()
    inicio = bloco.index("const btnFotoUrl = document.getElementById('btn-foto-url')")
    fim = bloco.index("// AUTOCOMPLETE DE FORNECEDOR")
    mensagens = re.findall(r"setFotoUrlFeedback\('([^']+)'", bloco[inicio:fim])

    assert mensagens
    for mensagem in mensagens:
        assert mensagem == mensagem.upper(), mensagem
