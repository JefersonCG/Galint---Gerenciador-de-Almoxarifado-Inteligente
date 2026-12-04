"""Módulos em espera (01/12/2026).

Pedido do usuário: "deixa Morador, Mensageria e Administração em total standby no código, pois futuramente
colocaremos o SGP rodando junto no mesmo DNS; será uma extensão, sendo que fora do GALINT: vai pegar uma carona". No
mesmo dia, o login virou só QR, sem os botões de módulo (Almoxarifado, Mensageria, Administração, Morador).

O código desses módulos fica inteiro, mas parado:
- as rotas respondem 404 (o blueprint continua registrado: telas e serviços que montam links com url_for não quebram);
- endpoint_exists (Jinja) e os menus (_optional_url) tratam as rotas como inexistentes, então os links somem;
- a busca de Administração dos relatórios não traz mais cadastro e agenda do condomínio;
- o login não aceita mais os módulos em espera (vai para o Almoxarifado).

Para religar um módulo: GALINT_MODULOS_ATIVOS=mensageria,administracao,morador (só os desejados) no .env e religar.

Configurações que saíram (01/12/2026, pedido do usuário: "em configurações você vai remover rede e Telegram,
porque obviamente não precisam mais"), do mesmo jeito (rota 404, link some):
- Rede: o app pega o endereço da rede e o publicado em /api/mobile/servidor; a tela não volta.
- Telegram (configuração, histórico e preferências): enquanto o Telegram estiver em espera
  (services/telegram_standby.py). Com GALINT_TELEGRAM_ATIVO=true as telas voltam junto com ele.
"""
from __future__ import annotations

import os

from flask import abort, request

TODOS = ("mensageria", "administracao", "morador")

# Rotas de cada módulo: blueprints inteiros ou endpoints soltos.
_MODULOS = {
    "morador": {"blueprints": {"condominium_portal"}, "endpoints": set()},
    "mensageria": {"blueprints": set(), "endpoints": {"pages.mensageria_maintenance"}},
    "administracao": {"blueprints": set(), "endpoints": {"pages.administration_dashboard"}},
}
# O blueprint "condominium" (portaria, mensageria, agenda, cadastro, blocos, prestadores, dossiê) serve à Mensageria e
# à Administração: fica em espera enquanto as duas estiverem.
_COMPARTILHADOS = {"condominium": {"mensageria", "administracao"}}

# Telas de configuração aposentadas (sempre fora) e as do Telegram (fora enquanto ele estiver em espera).
_TELAS_APOSENTADAS = {"pages.config_rede", "pages.update_rede"}
_BLUEPRINT_TELEGRAM = "telegram_config"


def _telegram_em_espera() -> bool:
    from .services.telegram_standby import telegram_em_espera

    return telegram_em_espera()


def modulos_ativos() -> set[str]:
    valor = os.environ.get("GALINT_MODULOS_ATIVOS", "")
    return {parte.strip().lower() for parte in valor.split(",") if parte.strip().lower() in TODOS}


def em_espera(modulo: str) -> bool:
    return modulo in TODOS and modulo not in modulos_ativos()


def endpoint_em_espera(endpoint: str | None) -> bool:
    if not endpoint:
        return False
    blueprint = endpoint.split(".", 1)[0] if "." in endpoint else ""
    if endpoint in _TELAS_APOSENTADAS:
        return True
    if blueprint == _BLUEPRINT_TELEGRAM and _telegram_em_espera():
        return True
    for nome, rotas in _MODULOS.items():
        if em_espera(nome) and (blueprint in rotas["blueprints"] or endpoint in rotas["endpoints"]):
            return True
    modulos = _COMPARTILHADOS.get(blueprint)
    return bool(modulos) and all(em_espera(modulo) for modulo in modulos)


def registrar(app) -> None:
    """Chamado no create_app depois de registrar os blueprints e os globais do Jinja."""

    @app.before_request
    def _bloquear_modulos_em_espera():
        if endpoint_em_espera(request.endpoint):
            abort(404)

    app.jinja_env.globals["endpoint_exists"] = (
        lambda endpoint: endpoint in app.view_functions and not endpoint_em_espera(endpoint)
    )
