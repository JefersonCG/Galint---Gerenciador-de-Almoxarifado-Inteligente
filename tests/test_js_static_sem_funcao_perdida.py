"""Nenhum JS de static/js pode chamar função que não existe nele.

18/12/2026, print do usuário na aba Zerados ("esses botões não estão funcionando"): quando a lista de itens
zerados saiu de templates/inventory/list.html e virou a página nf/zerados.html + static/js/itens-zerados.js,
a função que monta o endereço da foto (buildStableStaticPhotoUrl) ficou para trás no template. O primeiro item
com foto derrubava o desenho da lista inteira com ReferenceError: os contadores dos botões apareciam, mas a
lista ficava vazia e clicar nas opções do topo não mudava nada na tela.

O teste varre cada arquivo de static/js e cobra que toda função chamada pelo nome (os ajudantes do GALINT, que
começam com letra minúscula) esteja declarada no próprio arquivo ou seja do navegador. Nada de servidor aqui:
é leitura de arquivo, para rodar junto com o resto da bateria.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

JS_DIR = Path(__file__).resolve().parent.parent / "galint_flask" / "static" / "js"

# Palavras da própria linguagem que vêm seguidas de "(" e não são chamada de função.
PALAVRAS_DA_LINGUAGEM = {
    "if", "for", "while", "switch", "catch", "return", "typeof", "instanceof", "in", "of", "new", "delete",
    "void", "do", "else", "function", "await", "async", "yield", "throw", "case", "with", "try", "finally",
    "class", "const", "let", "var", "export", "import", "super", "this", "null", "true", "false",
}

# Funções que o navegador já oferece (as que começam com letra minúscula, que é o que o teste olha).
DO_NAVEGADOR = {
    "fetch", "alert", "confirm", "prompt", "setTimeout", "setInterval", "clearTimeout", "clearInterval",
    "requestAnimationFrame", "cancelAnimationFrame", "requestIdleCallback", "parseInt", "parseFloat",
    "isNaN", "isFinite", "encodeURIComponent", "decodeURIComponent", "encodeURI", "decodeURI", "escape",
    "unescape", "structuredClone", "queueMicrotask", "atob", "btoa", "getComputedStyle", "matchMedia",
    "scroll", "scrollTo", "scrollBy", "open", "close", "print", "focus", "blur", "stop", "postMessage",
    "getSelection", "createImageBitmap", "reportError", "eval",
}


def _sem_texto_nem_comentario(codigo: str) -> str:
    """Troca comentários, textos e expressões regulares por espaço, mantendo o que está dentro de ${...}.

    Sem isso, um ' dentro de um comentário em português ou um " dentro de /[&<>"']/ desalinhava a leitura e o
    teste passaria a acusar qualquer coisa.
    """
    saida: list[str] = []
    i = 0
    tamanho = len(codigo)
    # pilha de templates abertos: cada ${ ... } volta a ser código
    templates: list[int] = []
    anterior = ""

    def ultimo_significativo() -> str:
        for c in reversed(saida):
            if not c.isspace():
                return c
        return ""

    while i < tamanho:
        c = codigo[i]
        dois = codigo[i:i + 2]
        if dois == "//":
            fim = codigo.find("\n", i)
            i = tamanho if fim < 0 else fim
            continue
        if dois == "/*":
            fim = codigo.find("*/", i + 2)
            i = tamanho if fim < 0 else fim + 2
            saida.append(" ")
            continue
        if c in "'\"":
            i += 1
            while i < tamanho and codigo[i] != c:
                i += 2 if codigo[i] == "\\" else 1
            i += 1
            saida.append('""')
            continue
        if c == "`":
            # template: o texto some, mas o que está dentro de ${...} continua sendo código
            i += 1
            while i < tamanho:
                if codigo[i] == "\\":
                    i += 2
                    continue
                if codigo[i] == "`":
                    i += 1
                    break
                if codigo[i:i + 2] == "${":
                    templates.append(1)
                    saida.append(" ")
                    i += 2
                    break
                i += 1
            else:
                break
            if templates:
                continue
            saida.append('""')
            continue
        if c == "}" and templates:
            templates.pop()
            saida.append(" ")
            i += 1
            # volta para dentro do mesmo template
            while i < tamanho:
                if codigo[i] == "\\":
                    i += 2
                    continue
                if codigo[i] == "`":
                    i += 1
                    break
                if codigo[i:i + 2] == "${":
                    templates.append(1)
                    i += 2
                    break
                i += 1
            continue
        if c == "/" and ultimo_significativo() not in ")]}" and not (anterior.isalnum() or anterior in "_$"):
            # expressão regular: /.../ com as marcas no fim
            j = i + 1
            dentro_colchete = False
            while j < tamanho:
                if codigo[j] == "\\":
                    j += 2
                    continue
                if codigo[j] == "[":
                    dentro_colchete = True
                elif codigo[j] == "]":
                    dentro_colchete = False
                elif codigo[j] == "/" and not dentro_colchete:
                    break
                elif codigo[j] == "\n":
                    j = i  # não era regex
                    break
                j += 1
            if j > i:
                i = j + 1
                while i < tamanho and codigo[i].isalpha():
                    i += 1
                saida.append(" ")
                continue
        saida.append(c)
        if not c.isspace():
            anterior = c
        i += 1
    return "".join(saida)


def _declarados(codigo: str) -> set[str]:
    nomes: set[str] = set()
    for padrao in (
        r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)",
        r"\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)",
        r"\bclass\s+([A-Za-z_$][\w$]*)",
        r"\bcatch\s*\(\s*([A-Za-z_$][\w$]*)",
    ):
        nomes.update(re.findall(padrao, codigo))
    # desestruturação: const { a, b: c } = ... / const [a, b] = ...
    for bloco in re.findall(r"\b(?:const|let|var)\s*[\{\[]([^\}\]]*)[\}\]]", codigo):
        nomes.update(re.findall(r"[A-Za-z_$][\w$]*", bloco))
    # parâmetros: (a, b) => ... , a => ... , function nome(a, b)
    for bloco in re.findall(r"\(([^()]*)\)\s*=>", codigo):
        nomes.update(re.findall(r"[A-Za-z_$][\w$]*", bloco))
    nomes.update(re.findall(r"(?:^|[^\w$.])([A-Za-z_$][\w$]*)\s*=>", codigo))
    for bloco in re.findall(r"\bfunction\s*\*?\s*[A-Za-z_$\w]*\s*\(([^()]*)\)", codigo):
        nomes.update(re.findall(r"[A-Za-z_$][\w$]*", bloco))
    # função como propriedade: { nome(a) { ... } } e nome: (a) => ...
    nomes.update(re.findall(r"([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*\{", codigo))
    nomes.update(re.findall(r"([A-Za-z_$][\w$]*)\s*:\s*(?:async\s+)?(?:function|\()", codigo))
    return nomes


def _chamadas(codigo: str) -> set[str]:
    """Nomes chamados como função: nome(...), sem ponto nem palavra antes."""
    achadas = set(re.findall(r"(?<![\w$.?])([a-z][\w$]*)\s*\(", codigo))
    return {nome for nome in achadas if nome not in PALAVRAS_DA_LINGUAGEM}


ARQUIVOS = sorted(JS_DIR.glob("*.js"))


def test_a_pasta_de_js_foi_encontrada():
    assert ARQUIVOS, f"nenhum .js em {JS_DIR}"


@pytest.mark.parametrize("arquivo", ARQUIVOS, ids=lambda p: p.name)
def test_js_nao_chama_funcao_que_nao_existe(arquivo: Path):
    codigo = _sem_texto_nem_comentario(arquivo.read_text(encoding="utf-8"))
    perdidas = sorted(_chamadas(codigo) - _declarados(codigo) - DO_NAVEGADOR)
    assert not perdidas, (
        f"{arquivo.name} chama {', '.join(perdidas)}, que não está declarada no arquivo. "
        "Função que ficou num template não existe na página nova: o render quebra e a tela fica vazia."
    )


def test_a_varredura_pega_a_funcao_que_ficou_no_template(tmp_path: Path):
    """Contraprova com o defeito de 18/12/2026, do jeito que ele estava escrito."""
    arquivo = tmp_path / "exemplo.js"
    arquivo.write_text(
        "(() => {\n"
        "    const fmtNum = (v) => String(v);\n"
        "    const linha = (m) => `<img src=\"${buildStableStaticPhotoUrl(m.foto, '')}\">${fmtNum(m.saldo)}`;\n"
        "    return linha;\n"
        "})();\n",
        encoding="utf-8",
    )
    codigo = _sem_texto_nem_comentario(arquivo.read_text(encoding="utf-8"))
    perdidas = _chamadas(codigo) - _declarados(codigo) - DO_NAVEGADOR
    assert perdidas == {"buildStableStaticPhotoUrl"}


def test_texto_e_expressao_regular_nao_viram_chamada(tmp_path: Path):
    """Aspas dentro de comentário, de texto e de /[&<>"']/ não podem bagunçar a leitura."""
    arquivo = tmp_path / "exemplo.js"
    arquivo.write_text(
        "(() => {\n"
        "    // o usuário disse: 'não funciona(mais)' e pediu para corrigir\n"
        "    const limpar = (v) => String(v).replace(/[&<>\"']/g, ' ').replace(/^static\\//i, '');\n"
        "    const aviso = 'ITEM (SEM FOTO) sumiu(de novo)';\n"
        "    return limpar(aviso);\n"
        "})();\n",
        encoding="utf-8",
    )
    codigo = _sem_texto_nem_comentario(arquivo.read_text(encoding="utf-8"))
    assert _chamadas(codigo) - _declarados(codigo) - DO_NAVEGADOR == set()
