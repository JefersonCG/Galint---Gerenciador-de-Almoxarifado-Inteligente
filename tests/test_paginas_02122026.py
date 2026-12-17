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
    html = _render("inventory/list.html", category_cards=cats, can_create=True, can_manage=True)
    assert 'data-categoria-linha data-category="Ferramentas"' in html
    # 17/12/2026: os botões Zerados e Pré-cadastrados saíram daqui e viraram abas dos Documentos Fiscais.
    assert 'id="inventory-search"' in html
    assert 'id="zeroItemsBadge"' not in html and 'id="preRegisteredButtonBadge"' not in html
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


def _financeiro(aba, conferencia):
    from galint_flask.services.conferencia_valores import itens_com_discrepancia

    itens = [
        {"codigo": "231711358870", "descricao": "MANGUEIRA LED ROLO C/100M", "categoria": "Material Elétrico", "unidade": "Metro",
         "preco_nf_medio": 929.9, "preco_compra_unitario_base": 9.299, "preco_reposicao_unitario_base": None, "preco_consumo_unitario": 929.9,
         "consumo_quantidade_exercicio": 700, "compra_quantidade_exercicio": 10, "consumo_valor_exercicio": 650930.0,
         "investido_exercicio": 9299.0, "retirada_tipica": 50},
        {"codigo": "7898493211064", "descricao": "ABRAÇADEIRA NYLON 3,5X200", "categoria": "Material/Uso geral", "unidade": "Unidade",
         "preco_nf_medio": None, "preco_compra_unitario_base": None, "preco_reposicao_unitario_base": 30.98, "preco_consumo_unitario": 30.98,
         "consumo_quantidade_exercicio": 100, "compra_quantidade_exercicio": 0, "consumo_valor_exercicio": 3098.0,
         "investido_exercicio": 0, "retirada_tipica": 100},
        {"codigo": "7897432702021", "descricao": "CLORO GRANULADO 10KG", "categoria": "Material Piscina", "unidade": "Quilo",
         "preco_nf_medio": 21.9, "preco_compra_unitario_base": 21.9, "preco_reposicao_unitario_base": None, "preco_consumo_unitario": 21.9,
         "consumo_quantidade_exercicio": 190, "compra_quantidade_exercicio": 200, "consumo_valor_exercicio": 4161.0,
         "investido_exercicio": 4380.0, "retirada_tipica": 22},
    ]
    conf = itens_com_discrepancia(itens) if conferencia else None
    card = {"categoria": "Material Elétrico", "color": "#0ea5e9", "items": itens[:1], "total_atual_compra": 1.0, "total_atual_reposicao": 2.0,
            "total_investido": 3.0, "total_consumido": 4.0, "total_sem_comprovacao": 0.0}
    return conf, _render(
        "inventory/stock_value.html", itens=itens, conferencia=conf, category_cards=[card], exercise={"label": "2026"},
        exercise_options=[{"label": "2026"}], total_compra=1, total_reposicao=2, missing_compra=0, missing_reposicao=0,
        total_investido_exercicio=3, total_consumido_exercicio=4, total_sem_comprovacao_exercicio=0,
        consumo_fracionado_por_local=[{"local": "PISCINA", "total_valor": 1, "total_litros": 2, "total_quilos": 0, "saidas": 1}],
        consumo_analitico={"overview": {"total_valor": 1, "saidas": 1, "locais": 1, "colaboradores": 1},
                           "locations": [{"local": "BLOCO 3", "total_valor": 1, "saidas": 1, "itens": 1}], "categories": [],
                           "employees": [{"matricula": "1", "nome": "FELIPE", "total_valor": 1, "saidas": 1}], "recent_entries": []},
        request={"args": {"aba": aba}},
    )


def test_financeiro_conferencia_aponta_embalagem_e_pacote():
    conf, html = _financeiro("conferencia", True)
    gravidades = {l["codigo"]: l["gravidade"] for l in conf["linhas"]}
    # Mangueira: NF por rolo, saída por metro (erro certo); abraçadeira: preço de pacote como unidade (provável);
    # cloro por kg não é alarme.
    assert gravidades == {"231711358870": 1, "7898493211064": 2}
    assert conf["linhas"][0]["valor_corrigido"] == round(700 * 9.299, 2)
    assert 'id="fin-conferencia"' in html and "MANGUEIRA LED ROLO C/100M" in html


def test_financeiro_sem_conferencia_antes_de_religar_e_categorias_no_resumo():
    _conf, html = _financeiro("categorias", False)
    assert 'id="fin-conferencia"' not in html
    assert 'id="fin-resumo" role="tabpanel"' in html and 'fade show active" id="fin-resumo"' in html
    assert 'data-bs-target="#fin-cat-1"' in html and 'id="priceSuggestionsModal"' in html and "data-fin-cm-rows" in html


def test_central_analitica_filtros_compactos():
    filtros = {"exercise_options": [{"label": "2026"}], "selected_exercise": "2026", "selected_start_date": "", "selected_end_date": "",
               "selected_period_preset": "", "period_preset_options": [{"value": "hoje", "label": "Hoje"}], "locations": [],
               "categories": [], "employees": [], "search": "", "sort_options": [{"value": "data", "label": "Data"}],
               "sort_by": "data", "sort_dir": "desc", "per_page_options": [25, 50], "per_page": 25}
    html = _render("analytics/index.html", analytics={"header": {"period_label": "2026"}, "filters": filtros, "context": {}},
                   export_pdf_url="#", export_xlsx_url="#", export_csv_url="#", pdf_is_limited=False,
                   api_urls={"overview": "/o", "charts": "/c", "table": "/t", "maintenance": "/m"})
    for ident in ("filtro-exercicio", "filtro-data-inicio", "filtro-preset", "analytics-total-rows", "analytics-table-widget"):
        assert f'id="{ident}"' in html
    assert "Presets rápidos preenchem" not in html and "Camada analitica" not in html


def test_historico_de_usuario():
    html = _render("users/history.html", usuario=MEMBROS[0], saidas=[])
    assert "Nenhuma retirada." in html
