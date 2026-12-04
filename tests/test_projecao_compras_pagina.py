"""Página Projeção de Compras no padrão Documentos Fiscais (03/12/2026).

Pedido do usuário: "o mesmo estilo na página de projeção. zere a verbosidade, formulários mais compactos, divisões de
cards mais organizadas e homogêneas, otimizando os espaços, e acabando com o excesso de rolagem da página". Abas
(Projeção, Carrinho, Resumos salvos), filtros numa linha, indicadores iguais; os ids que o JavaScript do carrinho
automático usa continuam na página.
"""
from types import SimpleNamespace

import pytest

from test_nf_index_template_render import _ambiente

IDS_DO_JAVASCRIPT = (
    "projection-operational-form", "projection-selected-count", "projection-selected-note", "projection-selected-total",
    "projection-selected-total-note", "projection-export-button", "projection-toggle-selection", "projection-sync-status",
    "projection-cart-summary", "projection-cart-messages", "projection-summary-title",
)


def _contexto(catalogo: bool):
    filtros = SimpleNamespace(search="" if catalogo else "papel", category="", brand="", window_days=30, coverage_days=30,
                              status="all", include_inactive=False)
    linha = SimpleNamespace(
        codigo_item="P1", descricao="PAPEL TOALHA", categoria="Limpeza", marca="NOBRE", status="critical", status_label="Crítico",
        status_badge_class="danger", selected=True, balance_display="2 pacotes", balance_base=2000, consumption_window_display="5 pacotes",
        last_saida_at="02/12/2026", consumption_average_display="0,2/dia", days_remaining_display="10", suggested_quantity_display="3 pacotes",
        suggested_quantity_base_display="3000 un", estimated_suggestion_value=150.0, manual_quantity_value=3, request_quantity_input_step=1,
        request_quantity_short_label="pct", request_quantity_note="1 pct = 1000 un", supplier=SimpleNamespace(name="INNOVA", cnpj="1"),
        price_display="R$ 50,00", price_display_base="R$ 0,05", price_source_label="NF", price_reference_document="123",
        price_reference_type="NF", potential_quotes=[], validation_notes=[SimpleNamespace(code="SEM_PRECO", blocking=False, message="x")],
        procurement_note="", price_unit_base=0.05, request_quantity_factor_base=1000, requested_quantity_base=3000,
        requested_total_value=150.0, selected_potential_quote_id=None, recommended_potential_quote=None, foto_url=None,
    )
    carrinho = SimpleNamespace(messages=[], requested_value_total=150.0, category_groups=[{
        "category_name": "Limpeza", "requested_value_total": 150.0,
        "items": [SimpleNamespace(descricao="PAPEL TOALHA", requested_quantity_display="3 pacotes", requested_quantity_base_display="3000 un",
                                  supplier=SimpleNamespace(name="INNOVA"), marca="NOBRE", selected_potential_quote=None,
                                  requested_total_value=150.0, codigo_item="P1")],
    }])
    historico = [SimpleNamespace(id=1, title="RESUMO 03/12", is_active=True, selected_count=1, selected_categories=1, selected_groups=1,
                                 requested_value_total=150.0, updated_at_display="03/12/2026 10:00", revision_count=2,
                                 created_by_name="JEFERSON", updated_by_name="JEFERSON")]
    return dict(
        filters=filtros, filter_options=SimpleNamespace(categories=["Limpeza"], brands=["NOBRE"]),
        summary=SimpleNamespace(visible_items=1, total_items=1, critical_items=1, attention_items=0, no_history_items=0,
                                selected_items=0 if catalogo else 1, selected_categories=1, selected_groups=1,
                                selected_value_total=150.0, selected_quantity_total=3000),
        cart=carrinho, rows=[linha], status_options=[{"value": "all", "label": "Todos"}, {"value": "critical", "label": "Criticos"}],
        active_saved_summary=historico[0], summary_history=historico, summary_form_title="RESUMO 03/12",
    )


@pytest.mark.parametrize("catalogo", [True, False])
def test_projection_page_has_tabs_compact_filters_and_no_long_texts(catalogo):
    app, chamados = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda *a, **k: True
    with app.test_request_context("/itens/projecao-compras"):
        html = app.jinja_env.get_template("inventory/purchase_projection.html").render(**_contexto(catalogo))
    assert chamados == [], sorted(set(chamados))
    for aba in ("itens", "carrinho", "resumos"):
        assert f'data-proj-aba="{aba}"' in html and f'data-proj-painel="{aba}"' in html
    for texto in ("Motor de decisão", "Regras operacionais", "Resposta arquitetural", "Expandir leitura",
                  "O carrinho agora é sincronizado automaticamente", "Categoria e marca agora entram"):
        assert texto not in html, texto
    assert ">Críticos</option>" in html  # rótulo com acento (o servidor manda "Criticos")
    # 03/12/2026 ("isso xls... onde está agora"): os XLS ficam no canto das abas, nos dois modos, uma vez só.
    abas = html.split('class="gf-tabs-end"')[1].split("</nav>")[0]
    assert "Zerados</button>" in abas and "Exportar XLS</button>" in abas
    assert html.count("Zerados</button>") == 1 and html.count("Exportar XLS</button>") == 1
    assert ('id="projection-export-button"' in abas) == (not catalogo)
    if not catalogo:
        # 03/12/2026: "ao clicar me dê 2 opções: salvar no computador e mandar direto para WhatsApp".
        assert 'data-proj-xls-acao="salvar"' in abas and 'data-proj-xls-acao="whatsapp"' in abas
        assert "Salvar no computador" in abas and "Mandar para o WhatsApp" in abas
        for ident in IDS_DO_JAVASCRIPT:
            assert f'id="{ident}"' in html, ident


def test_projection_table_fits_the_screen_and_shows_the_date_in_brazilian_format():
    """03/12/2026 (print do usuário: os XLS, o fim dos filtros e o último indicador fora da tela): a grade da página
    crescia com a tabela larga; a última saída vinha crua (2026-11-30T16:59:24.359641) e alargava a coluna."""
    app, chamados = _ambiente()
    app.jinja_env.globals["endpoint_exists"] = lambda *a, **k: True
    contexto = _contexto(False)
    contexto["rows"][0].last_saida_at = "2026-11-30T16:59:24.359641"
    contexto["rows"][0].request_quantity_note = "1 rolo = 100 m; unidade interna apenas para controle"
    with app.test_request_context("/itens/projecao-compras"):
        html = app.jinja_env.get_template("inventory/purchase_projection.html").render(**contexto)
    assert chamados == [], sorted(set(chamados))
    assert "última saída 30/11/2026" in html and "2026-11-30T16" not in html
    assert ".projection-shell.gf { grid-template-columns: minmax(0, 1fr); }" in html
    assert '>1 rolo = 100 m</div>' in html  # o resto da frase fica só na dica (title)
