<%inherit file="/base.mako"/>

<%block name="title">Registro de Saídas</%block>

<%block name="extra_css">
<style>
    /* 01/12/2026 (prints do usuário): sem a moldura clara de cantos redondos em volta do formulário (deixava ver o
       fundo nas laterais); a aba escolhida fica na cor de destaque da Aparência; o formulário só aparece pronto. */
    .hub-container {
        max-width: 1240px;
        margin: 0 auto;
        padding: 0.5rem 1rem 1rem;
    }

    .hub-shell {
        background: transparent;
    }

    .saida-mode-picker {
        margin: 0 auto 1rem;
        max-width: 820px;
    }

    .saida-mode-label {
        display: block;
        margin-bottom: 0.5rem;
        color: var(--skin-muted, var(--galint-neutro-700, #334155));
        font-size: 0.85rem;
        font-weight: 700;
        text-align: center;
    }

    .saida-mode-track {
        --mode-shift: 0px;
        --mode-width: 0px;
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        position: relative;
        width: 100%;
        gap: 0;
        padding: 4px;
        border-radius: 999px;
        background: #ffffff;
        border: 1px solid #dfe4ea;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
        isolation: isolate;
    }

    .saida-mode-track::before {
        content: "";
        position: absolute;
        z-index: -1;
        top: 4px;
        bottom: 4px;
        left: 4px;
        width: var(--mode-width);
        border-radius: 999px;
        background: var(--skin-accent, var(--galint-azul-500, #2563eb));
        box-shadow: 0 2px 8px color-mix(in srgb, var(--skin-accent, #2563eb) 35%, transparent);
        transform: translateX(var(--mode-shift));
        transition: transform 320ms cubic-bezier(.3, .8, .25, 1), background-color 250ms ease;
    }

    .saida-mode-button {
        min-width: 0;
        padding: 0.55rem 1rem;
        border: 0;
        border-radius: 999px;
        background: transparent;
        color: #64748b;
        font-weight: 700;
        line-height: 1.2;
        white-space: nowrap;
        transition: color 250ms ease;
    }

    .saida-mode-button[aria-checked="true"] {
        color: var(--skin-on-accent, #ffffff);
    }

    .saida-mode-button:focus-visible {
        outline: 2px solid var(--skin-accent, #2563eb);
        outline-offset: 3px;
    }

    .saida-mode-description {
        margin: 0.45rem 0 0;
        color: var(--skin-muted, #475569);
        text-align: center;
        font-size: 0.88rem;
    }

    .saida-form-panel {
        position: relative;
        min-height: 320px;
        background: transparent;
    }

    .saida-form-frame {
        display: block;
        width: 100%;
        min-height: 320px;
        border: 0;
        background: transparent;
        /* Igual ao das páginas (galint-tokens.css): com esquemas diferentes o navegador pinta um fundo opaco atrás
           do quadro, e aparecia uma faixa clara atrás dos cartões. */
        color-scheme: light;
    }

    .saida-form-frame[hidden] {
        display: none !important;
    }

    /* Até o formulário estar pronto (sem menu e molduras), o quadro não aparece: só o "Carregando" no meio. */
    .saida-form-frame:not(.is-ready) {
        visibility: hidden;
    }

    .saida-form-loading {
        position: absolute;
        inset: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 0.5rem;
        min-height: 320px;
        color: var(--skin-muted, #475569);
        font-size: 0.92rem;
    }

    .saida-form-loading .spinner-border {
        color: var(--skin-accent, #2563eb);
    }

    .saida-form-loading[hidden] {
        display: none !important;
    }

    @media (prefers-reduced-motion: reduce) {
        .saida-mode-track::before,
        .saida-mode-button {
            transition: none;
        }
    }
    @media (max-width: 768px) {
        .hub-shell {
            padding: 0.75rem;
            border-radius: 22px;
        }

        .saida-mode-button {
            padding: 0.45rem 0.25rem;
            font-size: 0.72rem;
            white-space: normal;
        }

        .saida-mode-button i {
            display: block;
            margin: 0 0 0.2rem !important;
        }
    }
</style>
</%block>

<%block name="content">
<div class="hub-container">
    <div class="hub-shell">
        <section class="saida-mode-picker" aria-label="Tipo de operação">
            <span class="saida-mode-label" id="saida-mode-label">Tipo de operação</span>
            <div class="saida-mode-track" id="saida-mode-track" role="radiogroup" aria-labelledby="saida-mode-label">
                <button class="saida-mode-button" type="button" role="radio" aria-checked="true" data-mode="materiais">
                    <i class="bi bi-box-seam me-1" aria-hidden="true"></i>Materiais
                </button>
                <button class="saida-mode-button" type="button" role="radio" aria-checked="false" data-mode="ferramentas" tabindex="-1">
                    <i class="bi bi-tools me-1" aria-hidden="true"></i>Ferramentas
                </button>
                <button class="saida-mode-button" type="button" role="radio" aria-checked="false" data-mode="fracionados" tabindex="-1">
                    <i class="bi bi-droplet-half me-1" aria-hidden="true"></i>Fracionados
                </button>
                <button class="saida-mode-button" type="button" role="radio" aria-checked="false" data-mode="devolucoes" tabindex="-1">
                    <i class="bi bi-arrow-return-left me-1" aria-hidden="true"></i>Devoluções
                </button>
            </div>
            <p class="saida-mode-description" id="saida-mode-description" aria-live="polite"></p>
        </section>

        <%doc>
            16/12/2026 (print do usuário: "olha isso!!! está errado"): data-entrada e data-sessao deixam o
            quadro reconhecer a tela de entrada e conferir a sessão sem recarregar a página toda.
        </%doc>
        <div class="saida-form-panel" id="saida-form-panel" aria-busy="true"
            data-entrada="${url_for('auth.login_form')}" data-sessao="${url_for('auth.session_activity')}">
            <div class="saida-form-loading" id="saida-form-loading" role="status">
                <span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>
                Carregando formulário...
            </div>
            <iframe class="saida-form-frame" title="Formulário de saída" data-mode="materiais"
                data-src="${url_for('movements.saida_page')}" aria-label="Formulário de saída de materiais"></iframe>
            <iframe class="saida-form-frame" title="Formulário de retirada de ferramentas" data-mode="ferramentas"
                data-src="${url_for('ferramentas.retirar_page')}" aria-label="Formulário de retirada de ferramentas" hidden></iframe>
            <iframe class="saida-form-frame" title="Formulário de saída de itens fracionados" data-mode="fracionados"
                data-src="${url_for('movements.saida_fracionada_page')}" aria-label="Formulário de saída de itens fracionados" hidden></iframe>
            <iframe class="saida-form-frame" title="Formulário de devolução" data-mode="devolucoes"
                data-src="${url_for('movements.entrada_page')}" aria-label="Formulário de devolução" hidden></iframe>
        </div>
    </div>
</div>
</%block>

<%block name="scripts">
<script>
    document.addEventListener('DOMContentLoaded', function () {
        const track = document.getElementById('saida-mode-track');
        const panel = document.getElementById('saida-form-panel');
        const loading = document.getElementById('saida-form-loading');
        const description = document.getElementById('saida-mode-description');
        const buttons = Array.from(track.querySelectorAll('[data-mode]'));
        const frames = Array.from(panel.querySelectorAll('iframe[data-mode]'));
        const labels = {
            materiais: 'Materiais comuns e ferramentas disponíveis, em uma lista de retirada.',
            ferramentas: 'Retirada especial de ferramentas com controle de custódia.',
            fracionados: 'Retirada de itens fracionados com informação de peso ou volume.',
            devolucoes: 'Registro de materiais e itens devolvidos ao estoque.'
        };
        let activeMode = null;
        const frameStylesBeforeModal = new WeakMap();
        const enderecoDaEntrada = panel.dataset.entrada || '/auth/login';
        const enderecoDaSessao = panel.dataset.sessao || '/auth/session-activity';
        let conferindoSessao = false;

        function updateIndicator(button) {
            const first = buttons[0].getBoundingClientRect();
            const current = button.getBoundingClientRect();
            track.style.setProperty('--mode-shift', (current.left - first.left) + 'px');
            track.style.setProperty('--mode-width', first.width + 'px');
        }

        function setFrameHeight(frame) {
            if (frameStylesBeforeModal.has(frame)) return;
            const doc = frame.contentDocument;
            if (!doc || !doc.body || !doc.documentElement) return;
            const height = Math.max(doc.body.scrollHeight, doc.documentElement.scrollHeight, 320);
            frame.style.height = height + 'px';
        }

        function avisarQuadroIndisponivel(frame) {
            if (activeMode !== frame.dataset.mode) return;
            panel.setAttribute('aria-busy', 'false');
            loading.textContent = 'Não foi possível exibir este formulário. Atualize a página e tente novamente.';
            loading.hidden = false;
        }

        // 16/12/2026, print do usuário ("olha isso!!! está errado"): o quadro dos Lançamentos aparecia como um
        // retângulo escuro com o ◆ do menu no canto — era a TELA DE ENTRADA desenhada dentro do quadro, porque o
        // pedido do formulário voltou para ela (sessão terminada na aba aberta há horas). Entrar é da janela
        // inteira: nunca dentro do quadro.
        function ehTelaDeEntrada(url) {
            return url.pathname === enderecoDaEntrada;
        }

        async function estadoDaSessao() {
            try {
                const resposta = await fetch(enderecoDaSessao, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: { 'Accept': 'application/json' }
                });
                if (resposta.ok) return 'viva';
                if (resposta.status === 401 || resposta.status === 403) return 'terminada';
                return 'sem-resposta';
            } catch (error) {
                return 'sem-resposta';  // sem resposta do GALINT: a página fica como está, sem jogar ninguém fora
            }
        }

        async function tratarQuadroNaEntrada(frame) {
            if (conferindoSessao) return;
            conferindoSessao = true;
            const estado = await estadoDaSessao();
            conferindoSessao = false;

            if (estado === 'terminada') {
                const destino = new URL(enderecoDaEntrada, window.location.origin);
                destino.searchParams.set('next', window.location.href);
                try {
                    (window.top || window).location.replace(destino.href);
                } catch (error) {
                    window.location.replace(destino.href);  // janela de fora em outra origem
                }
                return;
            }

            // Sessão viva e mesmo assim veio a entrada (resposta guardada no navegador): pede o formulário de novo,
            // uma única vez e sem o guardado. Se repetir, fica o aviso em vez da tela escura.
            if (estado === 'viva' && frame.dataset.entradaNoQuadro !== 'true') {
                frame.dataset.entradaNoQuadro = 'true';
                delete frame.dataset.loaded;
                const base = frame.dataset.src;
                frame.src = base + (base.indexOf('?') >= 0 ? '&' : '?') + '_novo=' + Date.now();
                return;
            }
            avisarQuadroIndisponivel(frame);
        }

        function prepareLoadedFrame(frame) {
            try {
                const loadedUrl = new URL(frame.contentWindow.location.href);
                if (loadedUrl.protocol === 'about:' && loadedUrl.pathname === 'blank') return;
                if (loadedUrl.origin !== window.location.origin) {
                    throw new Error('O formulário foi carregado em uma origem inesperada.');
                }
                if (ehTelaDeEntrada(loadedUrl)) {
                    frame.classList.remove('is-ready');  // o quadro fica escondido; só o "Carregando" no meio
                    delete frame.dataset.loading;
                    tratarQuadroNaEntrada(frame);
                    return;
                }
                frame.dataset.loaded = 'true';
                delete frame.dataset.loading;
                prepareFrame(frame);
            } catch (error) {
                avisarQuadroIndisponivel(frame);
            }
        }

        // 02/12/2026 (print do usuário: "sempre que clico em adicionar a tela toda se preenche"): o quadro vai para a
        // tela cheia para a janela caber, e o formulário ia junto, desenhado do topo da tela por cima do menu e do
        // cabeçalho. Agora, com janela aberta, só a janela e o fundo escurecido aparecem (saida-hub-modal-aberto).
        function marcarModalAberto(frame, aberto) {
            try {
                frame.contentDocument.documentElement.classList.toggle('saida-hub-modal-aberto', aberto);
            } catch (error) {
                // quadro de outra origem: nada a marcar
            }
        }

        function showModalOnScreen(frame) {
            marcarModalAberto(frame, true);
            if (frameStylesBeforeModal.has(frame)) return;
            const panelHeight = panel.getBoundingClientRect().height;
            frameStylesBeforeModal.set(frame, {
                frame: {
                    position: frame.style.position,
                    top: frame.style.top,
                    right: frame.style.right,
                    bottom: frame.style.bottom,
                    left: frame.style.left,
                    width: frame.style.width,
                    height: frame.style.height,
                    zIndex: frame.style.zIndex,
                    margin: frame.style.margin,
                    maxWidth: frame.style.maxWidth
                },
                panelHeight: panel.style.height
            });
            // Keep the iframe's original space in the page while it is fixed over the viewport.
            panel.style.height = panelHeight + 'px';
            Object.assign(frame.style, {
                position: 'fixed',
                top: '0',
                right: '0',
                bottom: '0',
                left: '0',
                width: '100vw',
                height: '100vh',
                zIndex: '2000',
                margin: '0',
                maxWidth: 'none'
            });
        }

        function restoreFrameAfterModal(frame) {
            marcarModalAberto(frame, false);
            const previousStyles = frameStylesBeforeModal.get(frame);
            if (!previousStyles) return;
            Object.assign(frame.style, previousStyles.frame);
            panel.style.height = previousStyles.panelHeight;
            frameStylesBeforeModal.delete(frame);
            setFrameHeight(frame);
        }

        function prepareFrame(frame) {
            try {
                const doc = frame.contentDocument;
                if (!doc || !doc.head || !doc.body) throw new Error('O formulário não está disponível.');

                if (!doc.getElementById('saida-hub-embedded-style')) {
                    const style = doc.createElement('style');
                    style.id = 'saida-hub-embedded-style';
                    style.textContent = [
                        'html,body{height:auto!important;min-height:0!important;margin:0!important;}',
                        'body.layout-shell{display:block!important;min-height:0!important;overflow:visible!important;}',
                        '.topbar,#sidebar-column,.content-panel>.page-header{display:none!important;}',
                        '.app-body{display:block!important;min-height:0!important;margin:0!important;padding:0!important;}',
                        '.content-panel{width:100%!important;min-height:0!important;margin:0!important;padding:0!important;overflow:visible!important;}',
                        '.modal{position:fixed!important;inset:0!important;box-sizing:border-box!important;width:100vw!important;height:100vh!important;max-width:none!important;margin:0!important;}',
                        '.modal.show{display:block!important;}',
                        '.modal-dialog{margin:var(--bs-modal-margin,1rem) auto!important;}',
                        '.modal-dialog-centered{display:flex!important;align-items:center!important;min-height:calc(100vh - 2 * var(--bs-modal-margin,1rem))!important;}',
                        'html.saida-hub-modal-aberto,html.saida-hub-modal-aberto body{background:transparent!important;overflow:hidden!important;}',
                        'html.saida-hub-modal-aberto body *{visibility:hidden!important;}',
                        'html.saida-hub-modal-aberto :is(.modal,.modal *,.modal-backdrop,.swal2-container,.swal2-container *){visibility:visible!important;}'
                    ].join('');
                    doc.head.appendChild(style);
                }

                if (!doc.documentElement.dataset.saidaHubModalEvents) {
                    doc.addEventListener('show.bs.modal', function () {
                        showModalOnScreen(frame);
                    });
                    doc.addEventListener('hidden.bs.modal', function () {
                        if (!doc.querySelector('.modal.show')) restoreFrameAfterModal(frame);
                    });
                    doc.documentElement.dataset.saidaHubModalEvents = 'true';
                }

                setFrameHeight(frame);
                if (typeof ResizeObserver !== 'undefined' && !frame.dataset.observing) {
                    const observer = new ResizeObserver(function () { setFrameHeight(frame); });
                    observer.observe(doc.body);
                    frame.dataset.observing = 'true';
                }
                frame.classList.add('is-ready');
                if (activeMode === frame.dataset.mode) {
                    panel.setAttribute('aria-busy', 'false');
                    loading.hidden = true;
                }
            } catch (error) {
                avisarQuadroIndisponivel(frame);
            }
        }

        function activate(mode, updateAddress) {
            const button = buttons.find(function (item) { return item.dataset.mode === mode; });
            const frame = frames.find(function (item) { return item.dataset.mode === mode; });
            if (!button || !frame) return;

            activeMode = mode;
            updateIndicator(button);
            buttons.forEach(function (item) {
                const selected = item === button;
                item.setAttribute('aria-checked', String(selected));
                item.tabIndex = selected ? 0 : -1;
            });
            frames.forEach(function (item) {
                item.hidden = item !== frame;
            });
            description.textContent = labels[mode];

            const loaded = frame.dataset.loaded === 'true';
            panel.setAttribute('aria-busy', String(!loaded));
            loading.hidden = loaded;
            if (!loaded) {
                loading.innerHTML = '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Carregando formulário...';
                if (frame.dataset.loading !== 'true') {
                    frame.dataset.loading = 'true';
                    if (frame.dataset.loadListener !== 'true') {
                        frame.dataset.loadListener = 'true';
                        frame.addEventListener('load', function () {
                            prepareLoadedFrame(frame);
                        });
                    }
                    frame.src = frame.dataset.src;
                } else {
                    prepareLoadedFrame(frame);
                }
            } else {
                setFrameHeight(frame);
            }

            if (updateAddress) history.replaceState(null, '', '#' + mode);
        }

        buttons.forEach(function (button, index) {
            button.addEventListener('click', function () { activate(button.dataset.mode, true); });
            button.addEventListener('keydown', function (event) {
                let nextIndex = index;
                if (event.key === 'ArrowRight' || event.key === 'ArrowDown') nextIndex = (index + 1) % buttons.length;
                else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') nextIndex = (index - 1 + buttons.length) % buttons.length;
                else if (event.key === 'Home') nextIndex = 0;
                else if (event.key === 'End') nextIndex = buttons.length - 1;
                else return;
                event.preventDefault();
                buttons[nextIndex].focus();
                activate(buttons[nextIndex].dataset.mode, true);
            });
        });
        window.addEventListener('resize', function () {
            const button = buttons.find(function (item) { return item.dataset.mode === activeMode; });
            if (button) updateIndicator(button);
        });

        const requestedMode = window.location.hash.slice(1);
        activate(labels[requestedMode] ? requestedMode : 'materiais', false);
    });
</script>
${parent.scripts()}
</%block>
