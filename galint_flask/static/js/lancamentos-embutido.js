/*
 * Lançamentos (01/12/2026). Os formulários de Materiais, Ferramentas, Fracionados e Devoluções abrem dentro da página
 * de Lançamentos (iframe .saida-form-frame). Até aqui o menu, o topo e as molduras da página de dentro só sumiam
 * depois que ela terminava de carregar: aparecia um menu lateral dentro do quadro (print do usuário).
 * Carregado no <head>, antes do corpo: dentro da Lançamentos a página já nasce com a classe lanc-embutido, e as regras
 * de lancamentos.css escondem tudo isso desde a primeira pintura.
 */
(function () {
    try {
        var quadro = window.frameElement;
        if (quadro && quadro.classList && quadro.classList.contains('saida-form-frame')) {
            document.documentElement.classList.add('lanc-embutido');
        }
    } catch (erro) {
        // fora de um quadro do mesmo site: página normal
    }
})();
