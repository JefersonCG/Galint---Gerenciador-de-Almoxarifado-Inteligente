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


MEMBROS = [
    {"matricula": "8442390562553", "nome": "FELIPE", "setor": "ZELADOR", "cargo": "ZELADOR", "is_admin": False, "is_standard": True,
     "pode_ajustar_estoque": False, "app_so_retirada": True, "plantao_inicio": "07:00", "plantao_fim": "19:00", "photo_path": None, "initials": "FE"},
    {"matricula": "9840737226325", "nome": "JEFERSON DOS SANTOS", "setor": "SUPERVISOR", "cargo": "", "is_admin": True, "is_standard": True,
     "pode_ajustar_estoque": True, "app_so_retirada": False, "plantao_inicio": None, "plantao_fim": None, "photo_path": "x.png", "initials": "JS"},
]


def test_usuarios_numa_tabela_com_filtros():
    cards = [{"setor": "ZELADOR", "total": 1, "membros": [MEMBROS[0]]}, {"setor": "SUPERVISOR", "total": 1, "membros": [MEMBROS[1]]}]
    html = _render("users/list.html", usuarios=MEMBROS, setor_cards=cards, selected_sector_card=cards[0], sector_page=True,
                   current_user={"is_admin": True, "id": "9840737226325"})
    assert html.count('data-url="/users.edit_user_form"') == 2
    assert '<option value="ZELADOR" selected>' in html
    assert "Mapa vivo dos setores" not in html and "Gestão visual da equipe" not in html


def test_formulario_de_usuario_compacto():
    html = _render("users/form.html", usuario=None, matricula_sugerida="1234567890128", setores_existentes=[])
    assert 'name="cargo"' in html and 'name="senha"' in html and 'id="refresh-matricula"' in html
    assert "Tela redesenhada" not in html
    html = _render("users/form.html", usuario={**MEMBROS[0], "photo_path": "x.png"}, setores_existentes=[])
    assert "QR PNG" in html and 'name="remove_photo"' in html


def test_historico_de_usuario():
    html = _render("users/history.html", usuario=MEMBROS[0], saidas=[])
    assert "Nenhuma retirada." in html
