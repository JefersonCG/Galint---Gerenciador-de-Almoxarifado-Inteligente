"""Rotas do site da retirada assistida (22/12/2026, services/retirada_assistida.py).

O painel ao vivo (static/js/retirada-assistida.js), carregado em toda página do site, pergunta `/assistida/estado` a cada
segundo; o app usa as rotas irmãs em /api/mobile/assistida (views/api_mobile.py). A consulta não renova a sessão: só o
aviso de interação real faz isso (__init__._register_inactivity_middleware), então o site continua saindo sozinho após o
tempo sem uso mesmo com o painel aberto.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from ..services import retirada_assistida as assistida

blueprint = Blueprint("retirada_assistida", __name__, url_prefix="/assistida")


def _sem_cache(resposta, status: int = 200):
    resposta.status_code = status
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


def _recusa(erro: assistida.Recusada):
    corpo = {"success": False, "message": erro.mensagem, "registro": assistida.para_o_site(erro.registro)}
    return _sem_cache(jsonify(corpo), erro.status)


@blueprint.get("/estado")
@login_required
def estado():
    desde_raw = request.args.get("desde")
    desde = int(desde_raw) if desde_raw and desde_raw.isdigit() else None
    dados = assistida.ler(current_user.matricula, desde)
    if dados.get("mudou") is False:
        return _sem_cache(jsonify(dados))
    return _sem_cache(jsonify(assistida.para_o_site(dados)))


@blueprint.post("/")
@login_required
def gravar():
    corpo = request.get_json(silent=True) or {}
    try:
        dados = assistida.gravar(current_user.matricula, origem="site", autor=corpo.get("autor"), estado=corpo.get("estado"),
                                 base=corpo.get("base"), motivo=corpo.get("motivo"))
    except assistida.Recusada as erro:
        return _recusa(erro)
    return _sem_cache(jsonify(assistida.para_o_site(dados)))


@blueprint.post("/travar")
@login_required
def travar():
    corpo = request.get_json(silent=True) or {}
    try:
        dados = assistida.travar(current_user.matricula, origem="site", autor=corpo.get("autor"))
    except assistida.Recusada as erro:
        return _recusa(erro)
    return _sem_cache(jsonify(assistida.para_o_site(dados)))


@blueprint.post("/soltar")
@login_required
def soltar():
    corpo = request.get_json(silent=True) or {}
    return _sem_cache(jsonify(assistida.para_o_site(assistida.soltar(current_user.matricula, autor=corpo.get("autor")))))
