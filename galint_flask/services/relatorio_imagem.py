"""Relatório em imagem: o mesmo PDF, em PNG, para mandar no WhatsApp (17/12/2026).

Pedido do usuário: "quero que todos gerem relatórios em imagem tb...", com o print da tela de categoria, em
que só havia o botão "Relatório PDF" e o Salvar como do Chrome. PDF no celular dá trabalho: abre em outro
aplicativo, não aparece na conversa. A imagem vai direto.

Como funciona: qualquer página do site que devolve PDF aceita `?como=imagem`. O PDF é gerado do mesmo jeito
de sempre e, na saída, vira PNG — uma imagem só, com as páginas emendadas de cima para baixo e um risco
separando cada uma. Assim não existe relatório que tenha imagem e outro que não tenha: vale para todos, hoje
e para os que vierem.

A conversão usa pypdfium2, que já é o leitor de PDF do Ler NF (o conversor antigo do app pedia poppler
instalado à parte, que este servidor não tem).
"""
from __future__ import annotations

from io import BytesIO

PEDIDO = "como"           # ?como=imagem
VALOR = "imagem"
ESCALA = 2.0              # ~144 dpi: dá para ler no celular sem deixar o arquivo gigante
LARGURA_MAXIMA = 1600
PAGINAS_MAXIMAS = 12      # relatório maior que isto vira um PNG enorme demais para o WhatsApp
SEPARADOR = 10            # risco cinza entre uma página e outra


class ImagemIndisponivel(RuntimeError):
    """Não dá para converter neste servidor (falta pypdfium2 ou Pillow)."""


def nome_da_imagem(nome_pdf: str | None) -> str:
    base = (nome_pdf or "relatorio").rsplit("/", 1)[-1]
    if base.lower().endswith(".pdf"):
        base = base[:-4]
    return f"{base or 'relatorio'}.png"


def pdf_para_png(dados_pdf: bytes) -> bytes:
    """O PDF inteiro numa imagem só, páginas emendadas de cima para baixo."""
    if not dados_pdf:
        raise ValueError("RELATÓRIO VAZIO.")
    try:
        import pypdfium2
        from PIL import Image
    except Exception as erro:  # pragma: no cover - servidor sem as bibliotecas
        raise ImagemIndisponivel("RELATÓRIO EM IMAGEM INDISPONÍVEL NESTE SERVIDOR.") from erro

    documento = pypdfium2.PdfDocument(dados_pdf)
    try:
        paginas = []
        for indice in range(min(len(documento), PAGINAS_MAXIMAS)):
            pagina = documento[indice].render(scale=ESCALA).to_pil().convert("RGB")
            if pagina.width > LARGURA_MAXIMA:
                altura = max(1, int(pagina.height * LARGURA_MAXIMA / pagina.width))
                pagina = pagina.resize((LARGURA_MAXIMA, altura))
            paginas.append(pagina)
    finally:
        documento.close()

    if not paginas:
        raise ValueError("RELATÓRIO SEM PÁGINAS.")

    largura = max(pagina.width for pagina in paginas)
    altura = sum(pagina.height for pagina in paginas) + SEPARADOR * (len(paginas) - 1)
    juntas = Image.new("RGB", (largura, altura), (255, 255, 255))
    topo = 0
    for indice, pagina in enumerate(paginas):
        if indice:
            juntas.paste(Image.new("RGB", (largura, SEPARADOR), (203, 213, 225)), (0, topo))
            topo += SEPARADOR
        juntas.paste(pagina, ((largura - pagina.width) // 2, topo))
        topo += pagina.height

    saida = BytesIO()
    juntas.save(saida, format="PNG", optimize=True)
    return saida.getvalue()


def pediram_imagem(args) -> bool:
    return str(args.get(PEDIDO) or "").strip().lower() == VALOR
