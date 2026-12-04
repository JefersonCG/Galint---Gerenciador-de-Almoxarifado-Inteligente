"""Histórico completo de ferramentas por responsabilidade do colaborador."""
from datetime import datetime, timedelta

from flask import Flask
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.exc import CompileError
from sqlalchemy.ext.compiler import compiles

from galint_flask.extensions import db
from galint_flask.models import InventarioEvento, Item, Saida, Usuario
from galint_flask.services.colaborador_extrato import montar_extrato


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(element, compiler, **kwargs):
    return "JSON"


@compiles(INET, "sqlite")
def _inet_as_text_on_sqlite(element, compiler, **kwargs):
    return "TEXT"


def test_historico_inclui_retirada_devolucao_e_quebra_da_matricula_correta(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(
        SECRET_KEY="ferramentas-ficha",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        TESTING=True,
    )
    with app.app_context():
        db.init_app(app)
        for table in db.metadata.tables.values():
            try:
                table.create(bind=db.engine, checkfirst=True)
            except CompileError:
                pass

        base = datetime(2026, 12, 1, 8, 0)
        matricula = "1001"
        db.session.add_all([
            Usuario(matricula=matricula, nome="ANA", setor="ELÉTRICA", senha_hash="x", barcode_token=matricula),
            Usuario(matricula="2002", nome="BRUNO", setor="ELÉTRICA", senha_hash="x", barcode_token="2002"),
            Item(codigo_item="F1", descricao="FURADEIRA", setor="ALMOX", categoria="Ferramentas", unidade="UN"),
        ])
        db.session.flush()
        db.session.add_all([
            Saida(codigo_item="F1", matricula=matricula, quantidade=1, data_saida=base),
            InventarioEvento(codigo_item="F1", matricula=matricula, tipo="devolucao_ferramenta", quantidade=1, data_evento=base + timedelta(hours=2)),
            InventarioEvento(codigo_item="F1", matricula=matricula, tipo="quebra_ferramenta", quantidade=1, data_evento=base + timedelta(hours=3), descricao="Carcaça trincada"),
            InventarioEvento(codigo_item="F1", matricula="2002", tipo="quebra_ferramenta", quantidade=1, data_evento=base + timedelta(hours=4), descricao="Outro responsável"),
        ])
        db.session.commit()

        extrato = montar_extrato(matricula)

        assert extrato is not None
        assert [(movimento.tipo, movimento.codigo) for movimento in extrato.movimentos] == [
            ("Retirada de ferramenta", "F1"),
            ("Devolução de ferramenta", "F1"),
            ("Quebra ou perda", "F1"),
        ]
        assert extrato.movimentos[-1].observacao == "Carcaça trincada"
        db.session.remove()
