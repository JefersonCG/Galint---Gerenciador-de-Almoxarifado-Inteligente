"""Nota da atualização do app cabe no card (17/12/2026).

Erro que originou: a nota da 2.11.3 foi publicada com 20 linhas e o celular do usuário não conseguiu
atualizar — "o texto dela é muito grande impedindo de rolagem até o botão de atualizar". O card de
atualização do app não rola, então a nota comprida empurra "Atualizar agora" para fora da tela.

A nota passa a sair cortada já no servidor, o que vale inclusive para os celulares que ainda estão na versão
antiga do app (eles não recebem tela nova, mas recebem a nota curta).
"""
from galint_flask.services.app_release_service import NOTES_MAX_CHARS, NOTES_MAX_LINES, short_notes

NOTA_QUE_TRAVOU = """2.11.3 (codigo 60) - 17/12/2026

LER OS NUMEROS QUANDO O CODIGO DE BARRAS NAO SAI
- Conferencia: passados 4 segundos procurando sem achar o codigo, a foto vai
  sozinha para o servidor ("LENDO OS NUMEROS..."). Chave de NF abre o Ler NF;
  codigo de item segue para a consulta de sempre.
- Entrada de NF: botao LER OS NUMEROS na camera da nota.
- Leitor da retirada, devolucao e fila: botao Numeros ao lado de Digitar.

RETIRADA EM KG E EM LITROS
- Item em quilo ou litro mostra os dois botoes na Fila de saida (ex.: Balde e
  Quilo). No Quilo o teclado aceita virgula: digite 5 num balde de 10 kg e sai
  meio balde. Vale igual para litro (1,8 L de uma lata de 3,6 L).
- A voz tambem aceita ("dois litros e meio").
"""


def test_nota_que_travou_o_celular_sai_no_tamanho_do_card():
    nota = short_notes(NOTA_QUE_TRAVOU)
    assert len(nota.splitlines()) <= NOTES_MAX_LINES
    assert len(nota) <= NOTES_MAX_CHARS
    assert nota.startswith("2.11.3")


def test_nota_curta_passa_inteira():
    texto = "Lê os números quando o código de barras não sai.\nRetirada em kg e em litros."
    assert short_notes(texto) == texto


def test_linhas_em_branco_somem():
    assert short_notes("\n\nPrimeira\n\n\nSegunda\n\n") == "Primeira\nSegunda"


def test_linha_unica_gigante_sai_cortada_com_reticencias():
    nota = short_notes("A" * 500)
    assert len(nota) <= NOTES_MAX_CHARS
    assert nota.endswith("…")


def test_sem_nota_nao_quebra():
    assert short_notes("") == ""
    assert short_notes(None) == ""
    assert short_notes("   \n  \n") == ""
