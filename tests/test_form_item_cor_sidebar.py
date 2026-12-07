"""Editar Item na mesma cor do sidebar (pedido do usuário, 03/12/2026).

O card era azul-marinho fixo e destoava do sidebar, que segue a Aparência. Agora o card usa as variáveis
do sidebar (--skin-menu-*), e as partes internas não trazem azul próprio."""
from pathlib import Path

FORM = Path(__file__).resolve().parents[1] / "galint_flask" / "templates" / "inventory" / "form.html"


def _css() -> str:
    texto = FORM.read_text(encoding="utf-8")
    return texto[: texto.index("{% block content %}")]


def test_card_usa_o_degrade_do_sidebar():
    css = _css()
    for n in (1, 2, 3):
        assert f"--item-fundo-{n}: var(--skin-menu-{n}" in css
    ultima = css[css.rindex(".soft-depth-card {"):]
    ultima = ultima[: ultima.index("}")]
    assert "var(--item-fundo-1)" in ultima and "var(--item-fundo-3)" in ultima


def test_bloco_do_sidebar_sem_azul_marinho_fixo():
    css = _css()
    bloco = css[css.index("Mesma cor do sidebar"):]
    assert "15, 23, 42" not in bloco
    assert "--skin-on-menu" in bloco  # véu escuro para menu pastel
