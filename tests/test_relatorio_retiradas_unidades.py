"""Relatório de retiradas: quantidade em embalagem e em kg/L, e o relatório em imagem (16/12/2026).

Pedido do usuário, com o print do RELATORIO DE RETIRADAS POR ITEM do CLORO GRANULADO 10KG: "preciso que esse
relatório amostre as quantidades em kg e em unidades. supondo: uma coluna; 2 unidades e a outra coluna com a
quilagem ou litragem... e que o sistema me gere a opção de gerar uma imagem do relatório, para uma melhor
visualização em celulares".

Erro que originou: a coluna "Qtd." trazia o número cru da linha antiga. No cloro (balde de 10 kg) a saída 2614 é de
24 kg (2,4 baldes) e a 2548 é de 2 BALDES (20 kg) — as duas apareciam como "24.0" e "2.0" na mesma coluna — e o
rodapé somava tudo junto: "Quantidade total movimentada: 665.6666660000001".
"""
import base64
import re
import zlib
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace

import pytest
from flask import Flask
from flask_login import LoginManager
from PIL import Image
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import Item, Saida, StockMovement, Usuario
from galint_flask.services import relatorio_retiradas
from galint_flask.views import reports

CLORO = "7897432700140"
LUVA = "LUVA01"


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
        SECRET_KEY="relatorio",
        TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    app.register_blueprint(reports.bp)
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.sorted_tables:
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass
        db.session.add_all([
            Usuario(matricula="9001", nome="JEFERSON DOS SANTOS", is_admin=True),
            Usuario(matricula="8001", nome="FELIPE", setor="PISCINA"),
            Item(codigo_item=CLORO, descricao="CLORO GRANULADO 10KG", categoria="Material Piscina", marca="HTH",
                 setor="ALMOX", unidade="Quilo", tipo_embalagem_novo="balde", unidades_por_embalagem=10,
                 grandeza_referencia=10),
            Item(codigo_item=LUVA, descricao="LUVA DE RASPA", categoria="EPI", marca="VONDER", setor="ALMOX",
                 unidade="Unidade"),
        ])
        db.session.commit()
        manager = LoginManager(app)
        manager.request_loader(lambda request: db.session.get(Usuario, "9001"))
        yield app
        db.session.remove()


def _embalagem_do_cloro():
    return relatorio_retiradas.embalagem_do_item(db.session.get(Item, CLORO))


def _linha(id_saida, quantidade, *, quando="2026-12-15 14:51", local="PISCINA", observacao=None, usuario="FELIPE"):
    return SimpleNamespace(
        id_saida=id_saida,
        quantidade=quantidade,
        data_saida=datetime.strptime(quando, "%Y-%m-%d %H:%M"),
        observacao=observacao,
        local_servico=local,
        usuario_nome=usuario,
        saida_matricula="8001",
    )


def _gravar_saida(id_saida, quantidade, codigo=CLORO):
    db.session.add(Saida(id_saida=id_saida, codigo_item=codigo, matricula="8001", quantidade=quantidade,
                         data_saida=datetime(2026, 12, 15, 14, 51), local_servico="PISCINA"))


def _razao(referencia, *, base, unidade="kg", digitada=None, unidade_digitada=None, fonte="inventory_engine",
           codigo=CLORO):
    meta = {"source": fonte}
    if digitada is not None:
        meta.update({"input_quantity": digitada, "input_unit": unidade_digitada})
    db.session.add(StockMovement(product_id=codigo, movement_type="saida", quantity_base=-abs(base), unit_base=unidade,
                                 reference_type="movements_saida_multipla", reference_id=str(referencia),
                                 metadata_json=meta, created_at=datetime(2026, 12, 15, 14, 51)))


def _texto_do_pdf(dados: bytes) -> str:
    """Texto do PDF: o reportlab grava a página em ASCII85 + Flate."""
    partes = [dados.decode("latin-1", "ignore")]
    for bruto in re.findall(rb"stream\r?\n(.*?)endstream", dados, re.S):
        corpo = bruto.strip()
        if corpo.endswith(b"~>"):
            corpo = corpo[:-2]
        for decodificar in (lambda x: zlib.decompress(base64.a85decode(x)), zlib.decompress):
            try:
                partes.append(decodificar(corpo).decode("latin-1"))
                break
            except Exception:  # noqa: BLE001 - fluxo que não é texto da página
                continue
    return "\n".join(partes)


def test_balde_de_10kg_vira_as_duas_colunas(app):
    """24 kg do cloro = 2,4 baldes: a quilagem numa coluna e a embalagem na outra."""
    with app.app_context():
        embalagem = _embalagem_do_cloro()
        assert embalagem.tem_embalagem
        assert embalagem.nome_embalagem == "BALDES"
        assert embalagem.nome_unidade == "KG"

        quantidade = relatorio_retiradas.quantidade_da_linha(embalagem, quantidade=24)
        assert quantidade.unidades == pytest.approx(2.4)
        assert quantidade.unidades_texto == "2,4 BALDES"
        assert quantidade.grandeza == pytest.approx(24.0)
        assert quantidade.grandeza_texto == "24 KG"


def test_uma_embalagem_sai_no_singular(app):
    with app.app_context():
        quantidade = relatorio_retiradas.quantidade_da_linha(_embalagem_do_cloro(), quantidade=10)
        assert quantidade.unidades_texto == "1 BALDE"
        assert quantidade.grandeza_texto == "10 KG"


def test_linha_antiga_em_balde_vale_o_que_o_motor_gravou(app):
    """A saída 2548 guarda "2" (2 baldes) e o razão guarda 20 kg: a linha tem que sair 2 BALDES / 20 KG, não 0,2."""
    with app.app_context():
        _gravar_saida(2548, 2.0)
        _razao(2548, base=20, digitada=2.0, unidade_digitada="balde")
        db.session.commit()

        quantidade = relatorio_retiradas.preparar([_linha(2548, 2.0)], codigo_padrao=CLORO)[0]
        assert quantidade.unidades_texto == "2 BALDES"
        assert quantidade.grandeza_texto == "20 KG"


def test_linha_em_quilo_segue_em_quilo(app):
    """A saída 2614 é de 24 kg (UNIDADE=KG): nada de virar 24 baldes."""
    with app.app_context():
        _gravar_saida(2614, 24.0)
        _razao(2614, base=24, digitada=24.0, unidade_digitada="kg")
        db.session.commit()

        quantidade = relatorio_retiradas.preparar(
            [_linha(2614, 24.0, observacao="UNIDADE=KG;QTD_ORIGINAL=24")], codigo_padrao=CLORO
        )[0]
        assert quantidade.unidades_texto == "2,4 BALDES"
        assert quantidade.grandeza_texto == "24 KG"


def test_a_reconstrucao_antiga_do_razao_nao_vale(app):
    """ledger_backfill gravou 1 rolo como -1: essa linha é pulada, como no histórico do item."""
    with app.app_context():
        _gravar_saida(2548, 2.0)
        _razao(2548, base=2, fonte="ledger_backfill")
        db.session.commit()

        assert relatorio_retiradas.movimentos_do_motor([(CLORO, 2548)]) == {}
        quantidade = relatorio_retiradas.preparar([_linha(2548, 2.0)], codigo_padrao=CLORO)[0]
        assert quantidade.grandeza_texto == "2 KG"  # sem o razão vale o número da linha antiga


def test_item_sem_embalagem_fica_com_uma_coluna_so(app):
    with app.app_context():
        embalagem = relatorio_retiradas.embalagem_do_item(db.session.get(Item, LUVA))
        assert not embalagem.tem_embalagem
        quantidade = relatorio_retiradas.quantidade_da_linha(embalagem, quantidade=3)
        assert quantidade.grandeza is None
        assert quantidade.grandeza_texto == ""
        assert quantidade.unidades_texto == "3"


def test_o_total_perde_a_cauda_do_ponto_flutuante(app):
    """"Quantidade total movimentada: 665.6666660000001" era o rodapé do print do usuário."""
    with app.app_context():
        embalagem = _embalagem_do_cloro()
        quantidades = [relatorio_retiradas.quantidade_da_linha(embalagem, quantidade=10 / 3) for _ in range(3)]
        unidades, base = relatorio_retiradas.somar(quantidades)
        assert relatorio_retiradas.numero(unidades) == "1"
        assert relatorio_retiradas.numero(base) == "10"
        assert "0000000" not in relatorio_retiradas.numero(665.6666660000001)


def test_pdf_do_item_traz_a_coluna_da_embalagem_e_a_da_quilagem(app):
    with app.app_context():
        _gravar_saida(2548, 2.0)
        _razao(2548, base=20, digitada=2.0, unidade_digitada="balde")
        db.session.commit()

        pdf = reports._generate_item_report_pdf(
            item={"codigo": CLORO, "descricao": "CLORO GRANULADO 10KG", "categoria": "Material Piscina", "marca": "HTH"},
            saidas=[_linha(2548, 2.0)],
            period_days=0,
            time_service=reports.TimeService,
        )
        texto = _texto_do_pdf(pdf)
        assert "BALDES" in texto and "KG" in texto
        assert "2 BALDES \\(20 KG\\)" in texto or "2 BALDES (20 KG)" in texto  # total do cabeçalho
        assert "665.666" not in texto


def test_pdf_do_item_sem_embalagem_segue_com_a_coluna_unica(app):
    with app.app_context():
        pdf = reports._generate_item_report_pdf(
            item={"codigo": LUVA, "descricao": "LUVA DE RASPA", "categoria": "EPI", "marca": "VONDER"},
            saidas=[_linha(10, 3.0)],
            period_days=0,
            time_service=reports.TimeService,
        )
        texto = _texto_do_pdf(pdf)
        assert "Qtd." in texto
        assert "BALDES" not in texto


def test_pdf_do_colaborador_separa_embalagem_e_quantidade(app):
    with app.app_context():
        _gravar_saida(2548, 2.0)
        _razao(2548, base=20, digitada=2.0, unidade_digitada="balde")
        db.session.commit()

        pdf = reports._generate_usuario_report_pdf(
            usuario={"nome": "FELIPE", "matricula": "8001", "cargo": "PISCINA"},
            saidas=[
                {"data": datetime(2026, 12, 15, 14, 51), "id_saida": 2548, "codigo_item": CLORO, "quantidade": 2.0,
                 "item_descricao": "CLORO GRANULADO 10KG", "tipo": "Retirada", "periodo": "Expediente",
                 "observacao": "", "local_servico": "PISCINA"},
                {"data": datetime(2026, 12, 15, 15, 10), "id_saida": 77, "codigo_item": LUVA, "quantidade": 3.0,
                 "item_descricao": "LUVA DE RASPA", "tipo": "Retirada", "periodo": "Expediente",
                 "observacao": "", "local_servico": "ALMOXARIFADO"},
            ],
            period_days=0,
            time_service=reports.TimeService,
        )
        texto = _texto_do_pdf(pdf)
        assert "Embalagem" in texto and "Quantidade" in texto
        assert "2 BALDES" in texto and "20 KG" in texto


def test_imagem_do_relatorio_sai_em_png_pela_rota(app):
    """O botão "Gerar imagem" do modal da Pesquisa geral."""
    with app.app_context():
        _gravar_saida(2548, 2.0)
        _razao(2548, base=20, digitada=2.0, unidade_digitada="balde")
        db.session.commit()

    resposta = app.test_client().get(
        "/relatorios/by_item_download?search=CLORO+GRANULADO&type=item&format=imagem",
        headers={"Authorization": "admin"},
    )
    assert resposta.status_code == 200
    assert resposta.mimetype == "image/png"
    imagem = Image.open(BytesIO(resposta.data))
    assert imagem.width >= relatorio_retiradas.LARGURA_TABELA
    assert imagem.height > 400


def test_pdf_continua_sendo_o_padrao_da_rota(app):
    resposta = app.test_client().get(
        "/relatorios/by_item_download?search=CLORO+GRANULADO&type=item",
        headers={"Authorization": "admin"},
    )
    assert resposta.status_code == 200
    assert resposta.mimetype == "application/pdf"


def test_formato_desconhecido_e_recusado(app):
    resposta = app.test_client().get(
        "/relatorios/by_item_download?search=CLORO+GRANULADO&type=item&format=xls",
        headers={"Authorization": "admin"},
    )
    assert resposta.status_code == 400


def test_lista_comprida_vai_para_duas_colunas(app):
    """131 retiradas numa coluna só deixam a imagem comprida demais para o celular."""
    with app.app_context():
        base = {
            "titulo": "RETIRADAS POR ITEM",
            "empresa": ["CONDOMINIO RESIDENCIAL SUBLIME MAX"],
            "assunto": "CLORO GRANULADO 10KG",
            "etiquetas": ["CODIGO 0140", "MATERIAL PISCINA"],
            "resumo": [("RETIRADAS", "131"), ("BALDES", "66,57"), ("KG", "665,67")],
            "colunas": [
                {"titulo": "DATA", "peso": 20},
                {"titulo": "COLABORADOR", "peso": 26, "destaque": True},
                {"titulo": "BALDES", "peso": 16, "destaque": True},
                {"titulo": "KG", "peso": 14, "destaque": True},
                {"titulo": "LOCAL", "peso": 34},
            ],
            "quando": "16/12/2026 as 09:14",
            "registrado_por": "JEFERSON DOS SANTOS",
        }
        linha = ["15/12/2026 14:51", "FELIPE", "1 BALDE", "10 KG", "PISCINA"]
        curta = Image.open(BytesIO(relatorio_retiradas.desenhar({**base, "linhas": [linha] * 10})))
        comprida = Image.open(BytesIO(relatorio_retiradas.desenhar({**base, "linhas": [linha] * 131})))

        assert curta.width < relatorio_retiradas.LARGURA_TABELA * 2
        assert comprida.width > relatorio_retiradas.LARGURA_TABELA * 2
        assert comprida.height < curta.height * 8


def test_relatorio_sem_colunas_nao_desenha(app):
    with app.app_context():
        with pytest.raises(ValueError):
            relatorio_retiradas.desenhar({"titulo": "X", "linhas": []})
