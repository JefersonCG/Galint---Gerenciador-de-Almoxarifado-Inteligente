"""Botão "COMPARTILHAR WHATSAPP" do painel "Ferramentas em Custódia" do Dashboard (18/12/2026).

Pedido do usuário, com o print do painel e "Compartilhar whatsapp" marcado em vermelho no canto: "preciso que coloque
um botão de compartilhamento das ferramentas em custódia diária. tantos a devolvidas como as não devolvidas (em atraso)
em uma imagem igual aos de retiradas".

A imagem sai do mesmo desenho dos cartões das retiradas (services/cartao_movimento.py), agora com seções: a faixa
vermelha NÃO DEVOLVIDAS (as mesmas do painel, com há quanto tempo e "EM ATRASO" depois de 30 dias) e a faixa verde
DEVOLVIDAS HOJE. A página pede a imagem antes do clique, porque a janela de compartilhar só abre até uns 5 s depois dele.
"""
import json
import re
import subprocess
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from flask import Flask
from flask_login import LoginManager
from PIL import Image, ImageDraw
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Usuario
from galint_flask.services import cartao_movimento
from galint_flask.services import custodia_ferramentas as cf

AGORA = datetime(2026, 12, 18, 17, 0)
HOJE = AGORA.replace(hour=0, minute=0)


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def _c(registro, matricula, nome, descricao, retirada, *, situacao="posse", desfecho=None, tipo="diaria",
       quantidade=1, local="BLOCO 1"):
    return cf.Custodia(
        origem="saida", registro=registro, matricula=matricula, colaborador=nome, ex_funcionario=False,
        codigo=f"C{registro}", descricao=descricao, marca="", foto_path=None, quantidade=quantidade, tipo=tipo,
        local=local, retirada_em=retirada, situacao=situacao, desfecho_em=desfecho, agora=AGORA,
    )


def _custodias():
    return [
        # não devolvidas
        _c(1, "1001", "ANA", "ARCO DE SERRA", AGORA - timedelta(days=87, hours=8)),
        _c(2, "1001", "ANA", "BROCA 6MM", AGORA - timedelta(days=2)),
        _c(3, "1002", "BETO", "PARAFUSADEIRA", HOJE.replace(hour=15, minute=44), local="Não informado"),
        _c(4, "1003", "CARLA", "ENXADA", AGORA - timedelta(days=3), quantidade=2),
        _c(5, "1004", "DANI", "TRENA", AGORA - timedelta(hours=23)),
        # devolvidas hoje (uma foi para reparo)
        _c(6, "1002", "BETO", "SERRA MÁRMORE", HOJE.replace(hour=13, minute=33), situacao="devolvida",
           desfecho=HOJE.replace(hour=14, minute=57)),
        _c(7, "1001", "ANA", "FURADEIRA", datetime(2026, 12, 10, 8, 0), situacao="reparo",
           desfecho=HOJE.replace(hour=11, minute=0)),
        # ficam de fora: devolvida ontem, permanente, perdida e quebrada hoje
        _c(8, "1003", "CARLA", "MARTELO", AGORA - timedelta(days=3), situacao="devolvida",
           desfecho=AGORA - timedelta(days=1)),
        _c(9, "1004", "DANI", "ESCADA", AGORA - timedelta(days=200), tipo="permanente"),
        _c(10, "1004", "DANI", "ALICATE", AGORA - timedelta(days=5), situacao="perdida", desfecho=AGORA),
        _c(11, "1003", "CARLA", "SERROTE", AGORA - timedelta(days=5), situacao="quebrada", desfecho=AGORA),
    ]


# ---------------------------------------------------------------- o que vai na imagem


def test_nao_devolvidas_e_devolvidas_hoje_em_duas_secoes():
    dados = cf.dados_imagem_diaria(_custodias(), agora=AGORA, registrado_por="JEFERSON DOS SANTOS")

    assert (dados["tipo"], dados["titulo"], dados["cor"], dados["padrao"]) == ("lista", "CUSTÓDIA DIÁRIA", "ferramenta", True)
    assert [(s["titulo"], s["cor"]) for s in dados["secoes"]] == [("NÃO DEVOLVIDAS", "atraso"), ("DEVOLVIDAS HOJE", "devolucao")]
    assert (dados["quando"], dados["registrado_por"]) == ("18/12/2026 ÀS 17:00", "JEFERSON DOS SANTOS")

    abertas, devolvidas = ({g["pessoa"]: g["itens"] for g in s["grupos"]} for s in dados["secoes"])
    # quem tem atraso vem primeiro; depois quem está há mais tempo; empate pelo nome
    assert list(abertas) == ["ANA", "CARLA", "BETO", "DANI"]
    assert [(i["descricao"], i["quantidade"], i["detalhe"]) for i in abertas["ANA"]] == [
        ("ARCO DE SERRA", "87 DIAS · EM ATRASO", "RETIRADA EM 22/09/2026 ÀS 09:00 · BLOCO 1"),
        ("BROCA 6MM", "2 DIAS", "RETIRADA EM 16/12/2026 ÀS 17:00 · BLOCO 1"),
    ]
    assert abertas["BETO"][0]["quantidade"] == "HOJE"
    assert abertas["BETO"][0]["detalhe"] == "RETIRADA ÀS 15:44"  # "Não informado" não aparece
    assert abertas["CARLA"][0]["quantidade"] == "2 UN · 3 DIAS"
    assert abertas["CARLA"][0]["quantidade_base"] == 2.0  # a conta do valor (22/12/2026)
    assert abertas["DANI"][0]["quantidade"] == "DESDE ONTEM"
    assert all(i["ferramenta"] is True and i["codigo"].startswith("C") for itens in abertas.values() for i in itens)

    assert list(devolvidas) == ["ANA", "BETO"]
    assert [(i["descricao"], i["quantidade"], i["detalhe"]) for i in devolvidas["BETO"]] == [
        ("SERRA MÁRMORE", "DEVOLVIDA ÀS 14:57", "RETIRADA ÀS 13:33 · BLOCO 1")]
    assert [(i["descricao"], i["quantidade"], i["detalhe"]) for i in devolvidas["ANA"]] == [
        ("FURADEIRA", "DEVOLVIDA ÀS 11:00", "RETIRADA EM 10/12/2026 ÀS 08:00 · BLOCO 1 · REPARO")]

    descricoes = {i["descricao"] for s in dados["secoes"] for g in s["grupos"] for i in g["itens"]}
    assert not descricoes & {"MARTELO", "ESCADA", "ALICATE", "SERROTE"}


def test_as_nao_devolvidas_sao_as_mesmas_do_painel_e_o_atraso_e_a_regra_dele():
    """O painel mostra só a diária aberta e marca "pendência" depois de 30 dias: a imagem não pode contradizê-lo."""
    trinta = _c(1, "1001", "ANA", "ARCO", AGORA - timedelta(days=30, hours=1))
    trinta_e_um = _c(2, "1002", "BETO", "BROCA", AGORA - timedelta(days=31, hours=1))
    dados = cf.dados_imagem_diaria([trinta, trinta_e_um], agora=AGORA)
    quantidades = {g["pessoa"]: g["itens"][0]["quantidade"] for g in dados["secoes"][0]["grupos"]}
    assert quantidades == {"BETO": "31 DIAS · EM ATRASO", "ANA": "30 DIAS"}
    assert [s["titulo"] for s in dados["secoes"]] == ["NÃO DEVOLVIDAS"]


def test_sem_diaria_aberta_nem_devolvida_hoje_nao_ha_secao():
    so_fora = [c for c in _custodias() if c.registro >= 8]
    assert cf.dados_imagem_diaria(so_fora, agora=AGORA)["secoes"] == []
    assert cf.dados_imagem_diaria([], agora=AGORA)["secoes"] == []


# ---------------------------------------------------------------- o desenho


@pytest.fixture
def app(tmp_path, monkeypatch):
    from galint_flask.views import ferramentas as ferramentas_view

    app = Flask(__name__, instance_path=str(tmp_path / "instance"), root_path=str(tmp_path))
    app.config.update(SECRET_KEY="custodia-diaria", TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                      SQLALCHEMY_TRACK_MODIFICATIONS=False)
    app.register_blueprint(ferramentas_view.blueprint)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add(Usuario(matricula="9001", nome="JEFERSON DOS SANTOS", is_admin=True))
        db.session.commit()
        manager = LoginManager(app)
        manager.request_loader(lambda request: db.session.get(Usuario, "9001"))
        yield app
        db.session.remove()


def _png(conteudo: bytes) -> Image.Image:
    return Image.open(BytesIO(conteudo)).convert("RGB")


def _linhas_da_cor(imagem: Image.Image, cor) -> list[int]:
    x = cartao_movimento.MARGEM + 8  # dentro da faixa, antes do texto
    return [y for y in range(imagem.height) if imagem.getpixel((x, y)) == cor]


def test_cada_secao_tem_a_sua_faixa_colorida(app):
    """22/12/2026, "aplique a mesma coisa na imagem das ferramentas de custódia diária": o cartão padrão, com o
    cabeçalho branco e o título na cor de ferramenta; cada seção num quadro com a faixa na cor dela."""
    from galint_flask.services import cartao_padrao

    imagem = _png(cartao_movimento.desenhar(cf.dados_imagem_diaria(_custodias(), agora=AGORA)))
    x = cartao_padrao.MARGEM + 40  # dentro da faixa, depois do canto arredondado e antes do texto
    vermelhas = [y for y in range(imagem.height) if imagem.getpixel((x, y)) == cartao_movimento.CORES["atraso"]]
    verdes = [y for y in range(imagem.height) if imagem.getpixel((x, y)) == cartao_movimento.CORES["devolucao"]]
    assert imagem.getpixel((5, 5)) == cartao_padrao.BRANCO
    assert any(c == cartao_padrao.AMBAR for _, c in imagem.crop((0, 0, imagem.width, 110)).getcolors(1 << 20))
    assert len(vermelhas) >= 60 and len(verdes) >= 60 and verdes[0] > vermelhas[-1]


def test_custodia_diaria_com_os_valores_nfs_e_o_total(app, monkeypatch):
    from galint_flask.models import Item
    from galint_flask.services import stock_count_service

    for indice, (codigo, preco) in enumerate((("C1", 100.0), ("C4", 25.5), ("C6", 300.0)), start=1):
        db.session.add(Item(codigo_item=codigo, descricao=f"FERRAMENTA {indice}", setor="ALMOX", categoria="Ferramentas",
                            unidade="Unidade", preco_compra_unitario=preco))
    db.session.commit()
    monkeypatch.setattr(stock_count_service, "ultimas_entradas", lambda codigo, **k: [
        {"numero": "28498", "chave_acesso": "33251207463954000104550010000284981123456789"}])
    vistos: list[str] = []
    original = ImageDraw.ImageDraw.text
    monkeypatch.setattr(ImageDraw.ImageDraw, "text", lambda self, xy, text, *a, **k: vistos.append(str(text)) or original(self, xy, text, *a, **k))
    cartao_movimento.desenhar(cf.dados_imagem_diaria(_custodias(), agora=AGORA, registrado_por="JEFERSON"))
    assert "CUSTÓDIA DIÁRIA" in vistos and "NÃO DEVOLVIDAS" in vistos and "DEVOLVIDAS HOJE" in vistos
    assert "R$ 100,00" in vistos and "1 × R$ 100,00" in vistos  # ARCO DE SERRA da ANA
    assert "R$ 51,00" in vistos and "2 × R$ 25,50" in vistos  # 2 ENXADAS da CARLA
    assert "R$ 151,00" in vistos and "EM FERRAMENTAS" in vistos  # o valor da seção NÃO DEVOLVIDAS
    assert "87 DIAS · EM ATRASO" in vistos and "RETIRADA EM 22/09/2026 ÀS 09:00 · BLOCO 1" in vistos
    assert "NFS: 28498" in vistos and any(t.startswith("CHAVE DE ACESSO: 3325 1207") for t in vistos)
    assert "DEVOLVIDAS HOJE R$ 300,00" in vistos  # a outra seção em pílula; o total é o das não devolvidas
    assert "4 COLABORADORES · 7 FERRAMENTAS" in vistos and "POR JEFERSON" in vistos


def test_sem_secoes_o_cartao_sai_igual_a_antes(app):
    """O cartão de lista não muda: uma seção sem título é o cartão de sempre. A saída e a devolução sem seções têm o
    padrão único desde 22/12/2026 (services/cartao_padrao.py, com os valores e um quadro por local)."""
    grupos = [{"pessoa": "ANA", "itens": [{"codigo": "X", "descricao": "ESCADA", "quantidade": "1", "detalhe": "D"}]},
              {"pessoa": "BETO", "itens": [{"codigo": "Y", "descricao": "TRENA", "quantidade": "2"}]}]
    for tipo in ("lista",):
        antes = cartao_movimento.desenhar({"tipo": tipo, "grupos": grupos, "quando": "18/12/2026"})
        uma_secao = cartao_movimento.desenhar({"tipo": tipo, "secoes": [{"grupos": grupos}], "quando": "18/12/2026"})
        assert antes == uma_secao, tipo


def test_secao_vazia_fica_de_fora_e_sem_nada_nao_ha_cartao(app):
    grupos = [{"pessoa": "ANA", "itens": [{"descricao": "ESCADA", "quantidade": "HOJE"}]}]
    imagem = _png(cartao_movimento.desenhar({"tipo": "lista", "titulo": "CUSTÓDIA DIÁRIA", "secoes": [
        {"titulo": "NÃO DEVOLVIDAS", "cor": "atraso", "grupos": []},
        {"titulo": "DEVOLVIDAS HOJE", "cor": "devolucao", "grupos": grupos},
    ]}))
    assert not _linhas_da_cor(imagem, cartao_movimento.CORES["atraso"])
    assert _linhas_da_cor(imagem, cartao_movimento.CORES["devolucao"])[0] <= 118 + 26 + 14
    with pytest.raises(ValueError):
        cartao_movimento.desenhar({"tipo": "lista", "secoes": [{"titulo": "X", "grupos": []}]})


# ---------------------------------------------------------------- a rota


def test_a_rota_entrega_o_png_e_sem_nada_avisa_o_motivo(app, monkeypatch):
    from galint_flask.utils.time_service import TimeService

    monkeypatch.setattr(TimeService, "now_db", staticmethod(lambda: AGORA))
    custodias = _custodias()
    monkeypatch.setattr(cf, "carregar", lambda agora=None, **kwargs: list(custodias))
    cliente = app.test_client()

    resposta = cliente.get("/ferramentas/custodia-diaria.imagem")
    assert resposta.status_code == 200 and resposta.mimetype == "image/png"
    assert resposta.data[:8] == b"\x89PNG\r\n\x1a\n"
    assert "attachment" not in resposta.headers.get("Content-Disposition", "")  # a página guarda e compartilha
    assert "CUSTODIA-DIARIA-20261218-1700.png" in resposta.headers.get("Content-Disposition", "")

    custodias[:] = [c for c in _custodias() if c.registro >= 8]
    vazio = cliente.get("/ferramentas/custodia-diaria.imagem")
    assert vazio.status_code == 404 and vazio.is_json
    assert vazio.get_json()["message"] == "NENHUMA FERRAMENTA EM CUSTÓDIA DIÁRIA HOJE."


# ---------------------------------------------------------------- o botão no Dashboard


def _render(shared_view: bool) -> str:
    from test_nf_index_template_render import _ambiente

    app, chamados = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda endpoint: True
    with app.test_request_context("/"):
        html = app.jinja_env.get_template("dashboard/index.html").render(
            dashboard_month_theme={"abbr": "DEZ", "icon": "🎄", "note": "Natal", "color": "#16a34a"},
            destaques={}, shared_view=shared_view,
        )
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    return html


def _node() -> Path | None:
    return next(iter(sorted((Path.home() / "tools").glob("node*/node.exe"))), None)


def test_o_painel_tem_o_botao_e_os_scripts_continuam_validos(tmp_path):
    html = _render(shared_view=False)
    assert 'id="custody-share-btn"' in html and "COMPARTILHAR WHATSAPP" in html and "bi-whatsapp" in html
    assert 'data-url="/ferramentas.custodia_diaria_imagem"' in html
    assert 'id="custody-share-btn"' not in _render(shared_view=True)  # a tela compartilhada não tem o botão

    node = _node()
    if node is None:
        pytest.skip("Node não instalado")
    for indice, script in enumerate(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)):
        arquivo = tmp_path / f"s{indice}.js"
        arquivo.write_text(script, encoding="utf-8")
        resultado = subprocess.run([str(node), "--check", str(arquivo)], capture_output=True, text=True)
        assert resultado.returncode == 0, resultado.stderr[:500]


_HARNESS = r"""
const cenario = __CENARIO__;
const registro = { fetch: [], share: [], clipboard: 0, downloads: [], links: [], abertos: [] };

function elemento(nome) {
  return {
    tagName: nome, dataset: {}, hidden: true, textContent: '', href: '', download: '', rel: '',
    atributos: {}, ouvintes: {},
    addEventListener(n, fn) { (this.ouvintes[n] = this.ouvintes[n] || []).push(fn); },
    setAttribute(n, v) { this.atributos[n] = String(v); },
    getAttribute(n) { return n in this.atributos ? this.atributos[n] : null; },
    removeAttribute(n) { delete this.atributos[n]; },
    disparar(n) { return Promise.all((this.ouvintes[n] || []).map((fn) => fn())); },
    click() { if (this.download) { registro.downloads.push(this.download); } else if (this.href) { registro.links.push(this.href); } },
    remove() {}
  };
}

const botao = elemento('button');
botao.dataset.url = '/ferramentas/custodia-diaria.imagem';
const aviso = elemento('span');
const porId = { 'custody-share-btn': botao, 'custody-share-aviso': aviso };
globalThis.document = { getElementById: (id) => porId[id] || null, createElement: (n) => elemento(n), body: { appendChild() {} } };
Object.defineProperty(globalThis, 'navigator', { configurable: true, writable: true, value: {
  userAgent: cenario.celular ? 'Mozilla/5.0 (Linux; Android 14) Mobile Safari' : 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
  canShare: (dados) => Boolean(cenario.podeCompartilhar && dados.files && dados.files.length),
  share: (dados) => {
    registro.share.push(dados.files.map((f) => f.name.replace(/\d{8}-\d{4}/, 'DATA') + '|' + f.type));
    if (cenario.share === 'cancelou') { const e = new Error('x'); e.name = 'AbortError'; return Promise.reject(e); }
    if (cenario.share === 'recusou') { const e = new Error('x'); e.name = 'NotAllowedError'; return Promise.reject(e); }
    return Promise.resolve();
  },
  clipboard: { write: () => { registro.clipboard += 1; return Promise.resolve(); } }
}});
globalThis.window = {
  isSecureContext: true,
  ClipboardItem: function (dados) { this.dados = dados; },
  open: (url) => { registro.abertos.push(url); }
};
URL.createObjectURL = () => 'blob:imagem';
URL.revokeObjectURL = () => {};
const respostas = cenario.respostas.slice();
globalThis.fetch = (url) => {
  registro.fetch.push(url);
  const r = respostas.length > 1 ? respostas.shift() : respostas[0];
  if (r === 'rede') { return Promise.reject(new TypeError('Failed to fetch')); }
  if (r === 'png') {
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => 'image/png' },
                             blob: () => Promise.resolve(new Blob(['PNG'], { type: 'image/png' })) });
  }
  return Promise.resolve({ ok: false, status: r.status, headers: { get: () => 'application/json' },
                           json: () => Promise.resolve(r.corpo) });
};
let versaoDoPainel = 'A';

// ----- trecho do painel -----
__TRECHO__
// ----- fim -----

const espera = () => new Promise((r) => setTimeout(r, 0));
(async () => {
  for (const acao of cenario.acoes) {
    if (acao === 'passa o mouse') { await botao.disparar('pointerenter'); await espera(); }
    if (acao === 'toca') { await botao.disparar('touchstart'); await espera(); }
    if (acao === 'clica') { await botao.disparar('click'); await espera(); }
    if (acao === 'painel muda') { versaoDoPainel += '+'; }
  }
  await espera();
  console.log(JSON.stringify({ registro, aviso: aviso.hidden ? null : aviso.textContent, ocupado: botao.getAttribute('aria-busy') }));
  process.exit(0);
})();
"""


def _trecho_do_botao() -> str:
    html = _render(shared_view=False)
    inicio = html.index("// ---------- Compartilhar no WhatsApp (18/12/2026) ----------")
    fim = html.index("load();\n        setInterval(() => load(), 30000);", inicio)
    return html[inicio:fim]


@pytest.fixture(scope="module")
def trecho():
    return _trecho_do_botao()


def _rodar(tmp_path: Path, trecho: str, **cenario) -> dict:
    node = _node()
    if node is None:
        pytest.skip("Node não instalado")
    cenario.setdefault("respostas", ["png"])
    cenario.setdefault("podeCompartilhar", True)
    codigo = _HARNESS.replace("__CENARIO__", json.dumps(cenario)).replace("__TRECHO__", trecho)
    arquivo = tmp_path / "compartilhar.mjs"
    arquivo.write_text(codigo, encoding="utf-8")
    saida = subprocess.run([str(node), str(arquivo)], capture_output=True, text=True, encoding="utf-8")
    assert saida.returncode == 0, saida.stderr[:800]
    return json.loads(saida.stdout.strip().splitlines()[-1])


def test_a_imagem_e_pedida_antes_do_clique_e_o_clique_so_compartilha(tmp_path, trecho):
    r = _rodar(tmp_path, trecho, acoes=["passa o mouse", "clica"])
    assert r["registro"]["fetch"] == ["/ferramentas/custodia-diaria.imagem"]  # um pedido só
    assert r["registro"]["share"] == [["custodia-diaria-DATA.png|image/png"]]
    assert (r["registro"]["downloads"], r["registro"]["links"], r["aviso"], r["ocupado"]) == ([], [], None, None)

    no_celular = _rodar(tmp_path, trecho, acoes=["toca", "clica"], celular=True)
    assert len(no_celular["registro"]["fetch"]) == 1 and len(no_celular["registro"]["share"]) == 1


def test_painel_mudou_a_imagem_e_pedida_de_novo(tmp_path, trecho):
    r = _rodar(tmp_path, trecho, acoes=["passa o mouse", "clica", "painel muda", "clica"])
    assert len(r["registro"]["fetch"]) == 2 and len(r["registro"]["share"]) == 2


def test_sem_a_janela_de_compartilhar_copia_baixa_e_abre_o_whatsapp(tmp_path, trecho):
    pc = _rodar(tmp_path, trecho, acoes=["clica"], podeCompartilhar=False)
    assert pc["registro"]["clipboard"] == 1
    assert [re.sub(r"\d{8}-\d{4}", "DATA", nome) for nome in pc["registro"]["downloads"]] == ["custodia-diaria-DATA.png"]
    assert pc["registro"]["links"] == ["whatsapp://send?text="] and pc["registro"]["abertos"] == []

    celular = _rodar(tmp_path, trecho, acoes=["clica"], podeCompartilhar=False, celular=True)
    assert celular["registro"]["abertos"] == ["https://wa.me/?text="] and celular["registro"]["links"] == []

    # a janela recusou (o clique ficou velho): cai no mesmo caminho
    recusou = _rodar(tmp_path, trecho, acoes=["clica"], share="recusou")
    assert len(recusou["registro"]["downloads"]) == 1 and recusou["registro"]["links"] == ["whatsapp://send?text="]


def test_fechar_a_janela_de_compartilhar_nao_baixa_nem_abre_nada(tmp_path, trecho):
    r = _rodar(tmp_path, trecho, acoes=["clica"], share="cancelou")
    assert len(r["registro"]["share"]) == 1
    assert (r["registro"]["downloads"], r["registro"]["links"], r["registro"]["abertos"]) == ([], [], [])
    assert r["aviso"] is None and r["ocupado"] is None


def test_sem_ferramenta_hoje_o_aviso_diz_o_motivo_e_o_proximo_clique_pergunta_de_novo(tmp_path, trecho):
    vazio = {"status": 404, "corpo": {"success": False, "message": "NENHUMA FERRAMENTA EM CUSTÓDIA DIÁRIA HOJE."}}
    r = _rodar(tmp_path, trecho, acoes=["passa o mouse", "clica", "clica"], respostas=[vazio])
    assert r["aviso"] == "NENHUMA FERRAMENTA EM CUSTÓDIA DIÁRIA HOJE."
    assert r["registro"]["share"] == [] and r["registro"]["downloads"] == []
    assert len(r["registro"]["fetch"]) >= 2  # a resposta sem imagem não fica guardada

    sem_rede = _rodar(tmp_path, trecho, acoes=["clica"], respostas=["rede"])
    assert sem_rede["aviso"] == "SEM CONEXÃO COM O GALINT. TENTE DE NOVO."
    assert sem_rede["ocupado"] is None
