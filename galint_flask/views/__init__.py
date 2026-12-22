"""Blueprint registration for the GALINT Flask app."""
from __future__ import annotations

from . import (
    analytics,
    admin_mobile,
    api,
    api_mobile,
    auth,
    backups,
    central_kits,
    config,
    dashboard,
    ferramentas,

    inventory,
    item_grupos,
    movements,
    nf,
    nf_leitura,
    pages,
    condominium,
    condominium_portal,
    qrcode,
    reparo,
    reports,
    retirada_assistida,
    tool_custody,
    users,
)


BLUEPRINTS = (
    dashboard.blueprint,
    analytics.blueprint,
    auth.blueprint,
    item_grupos.blueprint,
    inventory.blueprint,
    nf.blueprint,
    nf_leitura.blueprint,
    movements.blueprint,
    users.blueprint,

    backups.blueprint,
    pages.blueprint,
    condominium.blueprint,
    condominium_portal.blueprint,
    api.api_bp,
    api_mobile.blueprint,
    qrcode.blueprint,
    admin_mobile.blueprint,
    central_kits.blueprint,
    ferramentas.blueprint,
    reports.bp,
    reparo.blueprint,
    retirada_assistida.blueprint,
    tool_custody.bp,
    config.bp,
)


def register_blueprints(app) -> None:
    for bp in BLUEPRINTS:
        app.register_blueprint(bp)
