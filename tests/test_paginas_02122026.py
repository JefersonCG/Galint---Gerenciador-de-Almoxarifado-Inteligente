"""Páginas de 02/12/2026 no padrão da Documentos Fiscais (galint-form.css).

Pedido do usuário (prints de Usuários, Central Analítica, Financeiro e Itens cadastrados): "alterar essas páginas e
as suas subpáginas no mesmo padrão da documentos fiscais. sem verbosidade, formulários compactos alinhados".
Cada página renderiza sem banco e sem chamar nome inexistente (macro de outro bloco, função esquecida).
"""
from test_nf_index_template_render import _ambiente


def _render(template, **contexto):
    app, chamados = _ambiente()
    with app.test_request_context("/"):
        html = app.jinja_env.get_template(template).render(**contexto)
    assert chamados == [], f"nomes inexistentes chamados no template: {sorted(set(chamados))}"
    return html


def test_itens_cadastrados_tabela_de_categorias():
    cats = [
        {"categoria": "Ferramentas", "total": 136, "balance_summary_preview": [{"display": "389 un"}, {"display": "11 L"}],
         "balance_summary_hidden": 1, "valor_estoque_compra_total": 14758.18, "valor_estoque_reposicao_total": 30956.28,
         "itens_sem_preco_compra": 96},
        {"categoria": "Equipamento", "total": 7, "balance_summary_preview": [], "balance_summary_hidden": 0,
         "valor_estoque_compra_total": None, "valor_estoque_reposicao_total": None, "itens_sem_preco_compra": None},
    ]
    html = _render("inventory/list.html", category_cards=cats, can_create=True, can_manage=True,
                   pre_registered_counts={"documents": 2, "items": 5})
    assert 'data-categoria-linha data-category="Ferramentas"' in html
    assert 'id="inventory-search"' in html and 'id="zeroItemsBadge"' in html and 'id="preRegisteredButtonBadge"' in html
    assert "Clique para abrir a lista de itens e editar." not in html and "Estoque por categoria" not in html
