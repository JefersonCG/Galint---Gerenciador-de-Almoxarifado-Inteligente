<%inherit file="/base.mako"/>
<%!
%>

<%block name="title">Registro de Saída</%block>

<%block name="extra_css">
<link rel="stylesheet" href="${url_for('static', filename='css/express-return-modal.css')}?v=20260414b">
<link rel="stylesheet" href="${url_for('static', filename='css/movements-saida.css')}?v=20261208">
<%doc>Lançamentos (01/12/2026): cartões na cor do menu e página embutida sem molduras.</%doc>
<link rel="stylesheet" href="${url_for('static', filename='css/lancamentos.css')}?v=20261201">
<script src="${url_for('static', filename='js/lancamentos-embutido.js')}?v=20261201"></script>
</%block>

<%block name="page_header">
    <h2><i class="bi bi-box-arrow-right me-2"></i>Registro de Saída</h2>
    <p>Adicione materiais comuns ou ferramentas à lista e registre a saída em lote, mantendo o fluxo centralizado de lançamentos.</p>
    <div class="page-header-actions">
        <a class="btn-mirror-screen" data-mirror-screen="1" href="${url_for('movements.painel_espelho_page')}" target="_blank" rel="noopener">
            <span class="btn-mirror-screen-icon"><img src="${url_for('static', filename='img/galint-icon.png')}" alt="GALINT"></span>
            <span class="btn-mirror-screen-label">Painel de Visualização</span>
        </a>
        <button class="btn-mirror-screen btn-express-return" type="button" id="btn-open-express-return">
            <span class="btn-mirror-screen-icon"><i class="bi bi-arrow-return-left"></i></span>
            <span class="btn-mirror-screen-label">Devolução Expressa</span>
        </button>
    </div>
</%block>

<%block name="content">
<div class="saida-container">
    <div class="saida-shell">

    <div class="draft-restore-banner" id="draft-restore-banner" style="display: none;">
        <i class="bi bi-arrow-counterclockwise"></i>
        <div class="draft-restore-banner-text" id="draft-restore-banner-text">
            <strong>Lista recuperada</strong>
            <span id="draft-restore-banner-detail">Retomamos a lista da sessão anterior.</span>
        </div>
        <button class="btn-draft-discard" type="button" id="btn-descartar-rascunho">
            <i class="bi bi-trash me-1"></i>Descartar lista recuperada
        </button>
    </div>

    <div class="alert-info-custom">
        <i class="bi bi-info-circle me-2"></i>
        <strong>Dica:</strong> Esta tela também aceita ferramentas disponíveis. Quando o item for ferramenta, a custódia é aberta automaticamente no registro da saída. A lista em preparação é salva neste computador e volta sozinha se a página fechar sem querer.
    </div>

    <div class="input-card">
        <div class="row g-3">
            <div class="col-md-6 position-relative">
                <label class="form-label"><i class="bi bi-person-badge me-1"></i>Crachá/Matrícula</label>
                <input class="form-control" id="input-usuario" placeholder="Leia ou digite o crachá ou nome" autocomplete="off">
                <div id="autocomplete-dropdown-usuario" class="autocomplete-dropdown"></div>
            </div>
            <div class="col-md-6">
                <label class="form-label"><i class="bi bi-geo-alt me-1"></i>Local do Serviço / Finalidade</label>
                <input class="form-control" id="input-local" placeholder="Ex: Instalação elétrica no bloco 5" autocomplete="off">
            </div>
        </div>
        
        <hr class="my-3">
        
        <div class="row g-3">
            <div class="col-md-6 position-relative">
                <label class="form-label"><i class="bi bi-upc-scan me-1"></i>Código do Item / Ferramenta</label>
                <input class="form-control" id="input-codigo" placeholder="Leia ou digite o código do item ou da ferramenta" autocomplete="off">
                <div id="autocomplete-dropdown-codigo" class="autocomplete-dropdown"></div>
            </div>
            <div class="col-md-3">
                <label class="form-label"><i class="bi bi-hash me-1"></i>Quantidade</label>
                <input class="form-control" type="number" id="input-quantidade" value="1" min="1" step="1" inputmode="decimal">
                <div class="form-text text-muted small" id="input-quantidade-helper">Somente números inteiros neste item.</div>
            </div>
            <div class="col-md-3 d-flex align-items-end">
                <button class="btn btn-add-item w-100" type="button" id="btn-adicionar">
                    <i class="bi bi-plus-circle me-1"></i>Adicionar Item
                </button>
            </div>
            <div class="col-12 d-grid gap-2">
                <button class="btn btn-new-group" type="button" id="btn-novo-funcionario">
                    <i class="bi bi-people me-2"></i>Adicionar Funcionário
                </button>
            </div>
        </div>
    </div>

    <div class="operation-preview is-empty" id="current-item-preview">
        <div class="operation-preview-body">
            <span class="operation-preview-eyebrow"><i class="bi bi-display"></i> Painel operacional</span>
            <div class="operation-preview-placeholder">
                <i class="bi bi-card-image"></i>
                <div>
                    <strong>Nenhum item em foco</strong>
                    <div class="operation-preview-note">Selecione ou adicione um item para ver foto, quantidade e contexto da saida.</div>
                </div>
            </div>
        </div>
    </div>
    
    <div class="items-table" id="items-container" style="display: none;">
        <div class="items-table-header">
            <i class="bi bi-list-check"></i>
            <span>Itens para Saída</span>
            <span class="saida-dia-anterior" id="saida-dia-anterior" hidden></span>
            <button type="button" class="btn-share-saida ms-auto" id="btn-compartilhar-saida" title="Compartilhar no WhatsApp" aria-label="Compartilhar no WhatsApp">
                <i class="bi bi-share" aria-hidden="true"></i>
            </button>
            <span class="total-items-badge" id="total-items-badge">0 itens</span>
        </div>
        <table class="table mb-0">
            <thead>
                <tr>
                    <th style="width: 18%;">Código</th>
                    <th style="width: 39%;">Descrição</th>
                    <th style="width: 15%;" class="text-center">Quantidade</th>
                    <th style="width: 13%;" class="text-end">Valor</th>
                    <th style="width: 15%;" class="text-end">Ações</th>
                </tr>
            </thead>
            <tbody id="items-list">
            </tbody>
        </table>
    </div>
    
    <div class="empty-state" id="empty-state">
        <i class="bi bi-inbox"></i>
        <p>Nenhum item adicionado ainda</p>
        <small class="text-muted">Use o formulário acima para adicionar itens</small>
    </div>
    
    <div class="modal fade" id="saidaRegistradaModal" tabindex="-1" aria-labelledby="saidaRegistradaTitulo" aria-hidden="true" data-bs-backdrop="static">
        <div class="modal-dialog modal-dialog-centered modal-sm">
            <div class="modal-content saida-registrada-modal">
                <div class="modal-body text-center">
                    <i class="bi bi-check-circle-fill saida-registrada-icone" aria-hidden="true"></i>
                    <h2 class="saida-registrada-titulo" id="saidaRegistradaTitulo">Saídas registradas</h2>
                    <img class="saida-registrada-colagem d-none" id="saida-registrada-colagem" alt="Fotos dos itens da saída">
                    <div class="d-grid gap-2">
                        <button type="button" class="btn btn-whatsapp-saida" id="btn-saida-registrada-whatsapp">
                            <i class="bi bi-whatsapp me-2" aria-hidden="true"></i>Compartilhar no WhatsApp
                        </button>
                        <button type="button" class="btn btn-outline-secondary" id="btn-saida-registrada-ok">OK</button>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <div class="d-grid gap-2 mt-4">
        <button class="btn btn-register" type="button" id="btn-registrar" disabled>
            <i class="bi bi-check-circle me-2"></i>Registrar Saída
        </button>
        <div class="draft-autosave-status" id="draft-autosave-status">
            <i class="bi bi-cloud-check"></i>
            <span id="draft-autosave-status-text">Salvamento automático ativo: a lista é guardada neste computador a cada 60 segundos.</span>
        </div>
    </div>
    </div>
</div>

<div class="modal fade" id="modalAlterarColaborador" tabindex="-1" aria-labelledby="modalAlterarColaboradorTitulo" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title" id="modalAlterarColaboradorTitulo"><i class="bi bi-person-gear me-2"></i>Alterar colaborador</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Fechar"></button>
            </div>
            <div class="modal-body">
                <label class="form-label" for="alterar-colaborador-busca">Busque por nome ou matrícula</label>
                <input class="form-control" id="alterar-colaborador-busca" autocomplete="off" placeholder="Digite o nome ou matrícula">
                <div class="alterar-colaborador-resultados mt-2" id="alterar-colaborador-resultados" role="listbox" aria-label="Colaboradores encontrados"></div>
                <div class="form-text" id="alterar-colaborador-status">Selecione o colaborador para atualizar todos os itens deste grupo.</div>
            </div>
        </div>
    </div>
</div>

<!-- Modal de Escolha de Unidade -->
<div class="modal fade" id="modalUnidade" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content">
            <div class="modal-header" style="background: linear-gradient(120deg, #2563eb 0%, #3b82f6 100%); color: white;">
                <h5 class="modal-title"><i class="bi bi-question-circle me-2"></i>Escolha a Unidade</h5>
                <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body">
                <p class="mb-3">O item <strong id="modal-item-desc"></strong> usa sistema de embalagens.</p>
                <p class="text-muted small mb-3" id="modal-estoque-fisico"></p>
                <p class="mb-3">Como deseja registrar a saída de <strong id="modal-qtd"></strong>?</p>
                
                <div class="d-grid gap-2" id="modal-opcoes-padrao">
                    <button type="button" class="btn btn-lg btn-outline-primary" id="btn-embalagens">
                        <i class="bi bi-box-seam me-2"></i><strong id="modal-qtd-emb"></strong> <span id="modal-nome-emb-plural"></span>
                        <small class="d-block text-muted" id="modal-total-emb"></small>
                    </button>
                    <button type="button" class="btn btn-lg btn-outline-secondary" id="btn-unidades">
                        <i class="bi bi-upc me-2"></i><strong id="modal-qtd-unit"></strong> <span id="modal-unidade-base">unidades</span>
                        <small class="d-block text-muted" id="modal-unidade-desc">(quantidade individual)</small>
                    </button>
                    <button type="button" class="btn btn-lg btn-outline-secondary" id="btn-centimetros" style="display: none;">
                        <i class="bi bi-rulers me-2"></i><strong id="modal-qtd-centimetros"></strong> cm
                        <small class="d-block text-muted">(convertido para metros)</small>
                    </button>
                </div>
            </div>
        </div>
    </div>
</div>

<div class="modal fade" id="modalErroSaida" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content">
            <div class="modal-header" style="background: linear-gradient(120deg, #dc2626 0%, #ef4444 100%); color: white;">
                <h5 class="modal-title" id="modalErroSaidaTitle"><i class="bi bi-exclamation-triangle me-2"></i>Atenção</h5>
                <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Fechar"></button>
            </div>
            <div class="modal-body">
                <p class="mb-2" id="modalErroSaidaMsg"></p>
                <div id="modalErroSaidaDetailsWrap" style="display: none;">
                    <hr>
                    <ul class="mb-0" id="modalErroSaidaDetails"></ul>
                </div>
            </div>
            <div class="modal-footer">
                <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Fechar</button>
            </div>
        </div>
    </div>
</div>

<div class="modal fade" id="modalDevolucaoExpressa" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered modal-lg express-return-modal">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title"><i class="bi bi-arrow-return-left me-2"></i>Devolução Expressa</h5>
                <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Fechar"></button>
            </div>
            <div class="modal-body">
                <div class="express-return-window-note" id="express-return-window-note">A devolução expressa mostra só retiradas do dia e some automaticamente às 17:00.</div>
                <div class="alert alert-secondary express-return-status" data-express-return-role="status" role="status">Abra o painel para carregar os colaboradores com devolução pendente.</div>
                <section class="express-return-section">
                    <div class="express-return-section-title"><i class="bi bi-people"></i>Colaboradores com saídas pendentes</div>
                    <div class="express-return-collaborators" data-express-return-role="collaborators">
                        <div class="express-return-empty">Abra o painel para carregar os colaboradores.</div>
                    </div>
                </section>
                <section class="express-return-section">
                    <div class="express-return-section-title"><i class="bi bi-box-seam"></i>Itens do colaborador selecionado</div>
                    <div class="express-return-list" data-express-return-role="items">
                        <div class="express-return-empty">Selecione um colaborador acima.</div>
                    </div>
                </section>
                <div class="express-return-detail is-empty" data-express-return-role="detail">
                    <strong>Nenhum item selecionado.</strong>
                    <div class="express-return-hint">Escolha um item da lista abaixo para liberar a devolução.</div>
                </div>
            </div>
            <div class="modal-footer">
                <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Fechar</button>
                <button type="button" class="btn btn-register" data-express-return-role="submit" disabled>Fazer devolução</button>
            </div>
        </div>
    </div>
</div>

<form method="post" action="${url_for('movements.registrar_saida')}" id="hidden-form" style="display: none;">
    <input type="hidden" name="liquido_habilitado" value="0">
</form>

</%block>

<%block name="scripts">
${parent.scripts()}
<script src="${url_for('static', filename='js/mirror-screen-launcher.js')}"></script>
<script src="${url_for('static', filename='js/express-return-modal.js')}?v=20260414b"></script>
<script>
(function() {
    const items = [];
    const STOCK_TOLERANCE = 1e-6;
    let itemCounter = 0;
    let pendingItem = null; // Item aguardando escolha de unidade
    const usuariosAutocompleteData = ${tojson(usuarios)|n};
    const itemSearchUrl = '${url_for("movements.buscar_item")}';

    function normalizeAutocompleteText(value) {
        return window.GalintCore.normalizeText(value);
    }

    async function fetchItemSuggestions(query) {
        // Itens indisponíveis continuam na busca para aparecerem em vermelho na lista.
        const response = await window.galintFetchWithAuth(itemSearchUrl + '?q=' + encodeURIComponent(query), {
            headers: { 'Accept': 'application/json' }
        }, 'Sua sessão expirou durante a busca de itens. Faça login novamente.');
        if (!response.ok) {
            throw new Error('Falha ao buscar itens');
        }
        const data = await response.json();
        return (data.items || data.itens || []).slice(0, 20);
    }
    
    const inputUsuario = document.getElementById('input-usuario');
    const inputLocal = document.getElementById('input-local');
    const inputCodigo = document.getElementById('input-codigo');
    const inputQuantidade = document.getElementById('input-quantidade');
    const inputQuantidadeHelper = document.getElementById('input-quantidade-helper');
    const btnAdicionar = document.getElementById('btn-adicionar');
    const btnNovoFuncionario = document.getElementById('btn-novo-funcionario');
    const btnRegistrar = document.getElementById('btn-registrar');
    const itemsContainer = document.getElementById('items-container');
    const itemsList = document.getElementById('items-list');
    const emptyState = document.getElementById('empty-state');
    const totalBadge = document.getElementById('total-items-badge');
    const saidaDiaAnterior = document.getElementById('saida-dia-anterior');
    const groups = [];
    let groupCounter = 0;
    let currentGroupId = null;
    let currentPreviewItem = null;
    const modalAlterarColaboradorElement = document.getElementById('modalAlterarColaborador');
    const modalAlterarColaborador = new bootstrap.Modal(modalAlterarColaboradorElement);
    const inputAlterarColaborador = document.getElementById('alterar-colaborador-busca');
    const resultadosAlterarColaborador = document.getElementById('alterar-colaborador-resultados');
    const statusAlterarColaborador = document.getElementById('alterar-colaborador-status');
    let groupIdBeingEdited = null;
    
    // Modal
    const modalUnidade = new bootstrap.Modal(document.getElementById('modalUnidade'));
    const modalItemDesc = document.getElementById('modal-item-desc');
    const modalEstoqueFisico = document.getElementById('modal-estoque-fisico');
    const modalQtd = document.getElementById('modal-qtd');
    const modalQtdEmb = document.getElementById('modal-qtd-emb');
    const modalQtdUnit = document.getElementById('modal-qtd-unit');
    const modalNomeEmbPlural = document.getElementById('modal-nome-emb-plural');
    const modalTotalEmb = document.getElementById('modal-total-emb');
    const modalUnidadeBase = document.getElementById('modal-unidade-base');
    const modalUnidadeDesc = document.getElementById('modal-unidade-desc');
    const modalOpcoesPadrao = document.getElementById('modal-opcoes-padrao');
    const modalQtdCentimetros = document.getElementById('modal-qtd-centimetros');
    const btnEmbalagens = document.getElementById('btn-embalagens');
    const btnUnidades = document.getElementById('btn-unidades');
    const btnCentimetros = document.getElementById('btn-centimetros');
    const currentItemPreview = document.getElementById('current-item-preview');
    const mirrorChannelName = 'galint-operation-mirror-v1';
    const mirrorStorageKey = 'galint.operationMirrorState.v1';
    const mirrorChannel = typeof window.BroadcastChannel !== 'undefined' ? new BroadcastChannel(mirrorChannelName) : null;
        let mirrorActivityTimer = null;
    
    const nomesEmbalagem = {
        'lata': { singular: 'lata', plural: 'latas' },
        'bombona': { singular: 'bombona', plural: 'bombonas' },
        'rolo': { singular: 'rolo', plural: 'rolos' },
        'pacote': { singular: 'pacote', plural: 'pacotes' },
        'caixa': { singular: 'caixa', plural: 'caixas' },
        'balde': { singular: 'balde', plural: 'baldes' },
        'litro': { singular: 'litro', plural: 'litros' },
        'saco': { singular: 'saco', plural: 'sacos' }
    };

    // Rascunho da lista de saída: sobrevive a fechamento acidental da aba, queda de energia
    // ou recarregamento da página. Fica só neste navegador e é apagado ao registrar a saída.
    const draftStorageKey = 'galint.saidaDraftState.v1';
    const draftMaxAgeMs = 24 * 60 * 60 * 1000;
    // Guarda de 60 segundos: mesmo sem nenhum clique, a lista que ainda não foi
    // registrada é salva sozinha, para nada se perder se a tela fechar de repente.
    const draftAutoSaveIntervalMs = 60000;
    const draftBanner = document.getElementById('draft-restore-banner');
    const draftBannerDetail = document.getElementById('draft-restore-banner-detail');
    const btnDescartarRascunho = document.getElementById('btn-descartar-rascunho');
    const draftAutoSaveStatus = document.getElementById('draft-autosave-status');
    const draftAutoSaveStatusText = document.getElementById('draft-autosave-status-text');
    let draftRestoreRunning = false;
    let draftPersistDisabled = false;
    let draftPersistTimer = null;
    let draftAutoSaveTimer = null;

    function buildDraftSnapshot() {
        return {
            version: 1,
            savedAt: new Date().toISOString(),
            groupCounter: groupCounter,
            itemCounter: itemCounter,
            currentGroupId: currentGroupId,
            inputs: {
                usuario: String(inputUsuario.value || ''),
                local: String(inputLocal.value || '')
            },
            itemOrder: items.map((item) => item.id),
            groups: groups.map((group) => ({
                id: group.id,
                usuario: group.usuario,
                local: group.local,
                itens: (group.itens || []).map((item) => ({ ...item }))
            }))
        };
    }

    function persistDraftState() {
        if (draftRestoreRunning || draftPersistDisabled) {
            return false;
        }
        try {
            const temConteudo = items.length > 0
                || String(inputUsuario.value || '').trim() !== ''
                || String(inputLocal.value || '').trim() !== '';
            if (!temConteudo) {
                window.localStorage.removeItem(draftStorageKey);
                updateAutoSaveStatus(null);
                return false;
            }
            window.localStorage.setItem(draftStorageKey, JSON.stringify(buildDraftSnapshot()));
            updateAutoSaveStatus(new Date());
            return true;
        } catch (error) {
            console.warn('Não foi possível salvar a lista de saída neste navegador:', error);
            updateAutoSaveStatus(null, 'Não foi possível salvar a lista automaticamente neste navegador.');
            return false;
        }
    }

    function updateAutoSaveStatus(savedAt, mensagemAlternativa) {
        if (!draftAutoSaveStatus || !draftAutoSaveStatusText) {
            return;
        }
        if (mensagemAlternativa) {
            draftAutoSaveStatus.classList.remove('is-saved');
            draftAutoSaveStatusText.textContent = mensagemAlternativa;
            return;
        }
        if (!savedAt) {
            draftAutoSaveStatus.classList.remove('is-saved');
            draftAutoSaveStatusText.textContent = 'Salvamento automático ativo: a lista é guardada neste computador a cada 60 segundos.';
            return;
        }
        const hora = savedAt.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        draftAutoSaveStatus.classList.add('is-saved');
        draftAutoSaveStatusText.textContent = 'Lista salva automaticamente às ' + hora + '. Se a tela fechar, ela volta do jeito que está.';
    }

    function runDraftAutoSave() {
        if (draftPersistDisabled || draftRestoreRunning) {
            return;
        }
        if (items.length === 0) {
            return;
        }
        persistDraftState();
    }

    function startDraftAutoSave() {
        if (draftAutoSaveTimer) {
            return;
        }
        draftAutoSaveTimer = setInterval(runDraftAutoSave, draftAutoSaveIntervalMs);
    }

    function stopDraftAutoSave() {
        if (!draftAutoSaveTimer) {
            return;
        }
        clearInterval(draftAutoSaveTimer);
        draftAutoSaveTimer = null;
    }

    function schedulePersistDraftState() {
        clearTimeout(draftPersistTimer);
        draftPersistTimer = setTimeout(persistDraftState, 400);
    }

    function clearDraftState() {
        clearTimeout(draftPersistTimer);
        try {
            window.localStorage.removeItem(draftStorageKey);
        } catch (error) {
            console.warn('Não foi possível limpar a lista salva neste navegador:', error);
        }
        updateAutoSaveStatus(null);
    }

    function readStoredDraft() {
        let parsed = null;
        try {
            const raw = window.localStorage.getItem(draftStorageKey);
            if (!raw) {
                return null;
            }
            parsed = JSON.parse(raw);
        } catch (error) {
            console.warn('Lista salva anteriormente está ilegível e foi descartada:', error);
            clearDraftState();
            return null;
        }

        if (!parsed || typeof parsed !== 'object') {
            clearDraftState();
            return null;
        }

        const savedAtMs = Date.parse(String(parsed.savedAt || ''));
        if (Number.isFinite(savedAtMs) && (Date.now() - savedAtMs) > draftMaxAgeMs) {
            clearDraftState();
            return null;
        }

        const storedGroups = Array.isArray(parsed.groups) ? parsed.groups : [];
        const temItens = storedGroups.some((group) => Array.isArray(group?.itens) && group.itens.length > 0);
        const inputs = parsed.inputs || {};
        if (!temItens && !String(inputs.usuario || '').trim() && !String(inputs.local || '').trim()) {
            clearDraftState();
            return null;
        }
        return parsed;
    }

    function showDraftRestoreBanner(draft) {
        if (!draftBanner || !draftBannerDetail) {
            return;
        }
        const totalItens = items.length;
        const totalGrupos = groups.length;
        const savedAtMs = Date.parse(String(draft?.savedAt || ''));
        const horaTexto = Number.isFinite(savedAtMs)
            ? new Date(savedAtMs).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
            : '';
        const itemTexto = totalItens === 1 ? '1 item' : totalItens + ' itens';
        const grupoTexto = totalGrupos === 1 ? '1 colaborador' : totalGrupos + ' colaboradores';
        let detalhe = totalItens > 0
            ? 'Retomamos ' + itemTexto + ' de ' + grupoTexto + ' da sessão anterior.'
            : 'Retomamos os dados preenchidos na sessão anterior.';
        if (horaTexto) {
            detalhe += ' Salvo em ' + horaTexto + '.';
        }
        detalhe += ' Confira os saldos e registre normalmente.';
        draftBannerDetail.textContent = detalhe;
        draftBanner.style.display = 'flex';
    }

    function hideDraftRestoreBanner() {
        if (draftBanner) {
            draftBanner.style.display = 'none';
        }
    }

    function restoreDraftState() {
        const draft = readStoredDraft();
        if (!draft) {
            return;
        }

        draftRestoreRunning = true;
        try {
            groups.length = 0;
            items.length = 0;
            const itensPorId = new Map();

            (Array.isArray(draft.groups) ? draft.groups : []).forEach((storedGroup) => {
                const itensRestaurados = (Array.isArray(storedGroup?.itens) ? storedGroup.itens : [])
                    .filter(Boolean)
                    .map((item) => ({ ...item }));
                if (itensRestaurados.length === 0) {
                    return;
                }
                const groupId = Number(storedGroup.id) || (++groupCounter);
                groups.push({
                    id: groupId,
                    usuario: String(storedGroup.usuario || '').trim(),
                    local: String(storedGroup.local || '').trim(),
                    itens: itensRestaurados
                });
                groupCounter = Math.max(groupCounter, groupId);
                itensRestaurados.forEach((item) => {
                    // Item salvo antes de 08/12/2026 não tem a hora em que entrou na lista: vale a do último salvamento.
                    if (!item.adicionado_em && draft.savedAt) {
                        item.adicionado_em = String(draft.savedAt);
                    }
                    const itemId = Number(item.id) || (++itemCounter);
                    item.id = itemId;
                    itemCounter = Math.max(itemCounter, itemId);
                    itensPorId.set(itemId, item);
                });
            });

            const ordemSalva = Array.isArray(draft.itemOrder) ? draft.itemOrder : [];
            ordemSalva.forEach((id) => {
                const item = itensPorId.get(Number(id));
                if (item && items.indexOf(item) === -1) {
                    items.push(item);
                }
            });
            itensPorId.forEach((item) => {
                if (items.indexOf(item) === -1) {
                    items.push(item);
                }
            });

            const inputs = draft.inputs || {};
            if (String(inputs.usuario || '').trim()) {
                inputUsuario.value = String(inputs.usuario);
            }
            if (String(inputs.local || '').trim()) {
                inputLocal.value = String(inputs.local);
            }

            const grupoSalvoAtivo = groups.some((group) => group.id === draft.currentGroupId);
            currentGroupId = grupoSalvoAtivo
                ? draft.currentGroupId
                : (groups.length ? groups[groups.length - 1].id : null);
            currentPreviewItem = items.length ? { ...items[items.length - 1] } : null;
        } finally {
            draftRestoreRunning = false;
        }

        renderItems();
        renderCurrentPreview(currentPreviewItem, currentPreviewItem ? 'queued' : 'idle');
        showDraftRestoreBanner(draft);
        refreshRestoredDraftAvailability();
    }

    // apenasCodigo (30/11/2026): só esse item, depois de o estoque dele ser editado no modal.
    async function refreshRestoredDraftAvailability(apenasCodigo) {
        // Linha de grupo (14/12/2026): o saldo dela é a SOMA das NFs dos membros; revalidar pelo código do
        // representante traria só o saldo daquele lote e desfaria a soma. Essas linhas ficam de fora.
        const codigos = Array.from(new Set(
            items.filter((item) => !item?.grupo_id).map((item) => String(item?.codigo || '').trim()).filter(Boolean)
        )).filter((codigo) => !apenasCodigo || codigo === String(apenasCodigo).trim());
        if (codigos.length === 0) {
            return;
        }

        const atualizados = new Map();
        for (const codigo of codigos) {
            try {
                const response = await window.galintFetchWithAuth(
                    '/movimentos/item-info/' + encodeURIComponent(codigo),
                    undefined,
                    'Sua sessão expirou ao revalidar a lista recuperada. Faça login novamente.'
                );
                const data = await response.json();
                if (response.ok && data && data.found) {
                    atualizados.set(codigo, data);
                }
            } catch (error) {
                if (error && error.isAuthRedirect) {
                    return;
                }
                console.warn('Não foi possível revalidar o saldo do item ' + codigo + ':', error);
            }
        }

        if (atualizados.size === 0) {
            return;
        }

        items.forEach((item) => {
            if (item?.grupo_id) {
                return;  // saldo somado do grupo: não sobrescrever pelo saldo de um lote só
            }
            const data = atualizados.get(String(item.codigo || '').trim());
            if (!data) {
                return;
            }
            item.saldo = data.saldo;
            item.saldo_disponivel = data.saldo_disponivel;
            item.saldo_display = data.saldo_display;
            item.saldo_embalagens = data.saldo_embalagens;
            item.saldo_unidades_soltas = data.saldo_unidades_soltas;
            item.is_available = data.is_available;
            item.unavailable_reason = data.unavailable_reason;
            item.unavailable_detail = data.unavailable_detail;
            item.custodia_resumo = data.custodia_resumo;
            item.custodia_detalhes = data.custodia_detalhes;
            if (data.foto_url) {
                item.foto_url = data.foto_url;
            }
            if (data.valor_referencia) {
                item.valor_referencia = data.valor_referencia;
            }
        });

        renderItems();
        if (currentPreviewItem) {
            const dadosPreview = atualizados.get(String(currentPreviewItem.codigo || '').trim());
            if (dadosPreview) {
                currentPreviewItem = { ...currentPreviewItem, ...dadosPreview };
                renderCurrentPreview(currentPreviewItem, 'queued');
            }
        }
    }

    // 07/12/2026: o preço do PONTEIRO SEXTAVADO foi gravado com o item já na fila, e a fila seguiu sem valor (só relia
    // ao recuperar o rascunho). Ao voltar para a aba e a cada 2 min com ela à vista, saldo e valor da fila são relidos;
    // não relê com o cursor num campo da fila, para não atrapalhar quem digita.
    let ultimaRevalidacaoFila = Date.now();
    function revalidarFilaAberta() {
        if (document.hidden || items.length === 0 || draftRestoreRunning) {
            return;
        }
        if (Date.now() - ultimaRevalidacaoFila < 15000) {
            return;
        }
        if (itemsContainer && itemsContainer.contains(document.activeElement)) {
            return;
        }
        ultimaRevalidacaoFila = Date.now();
        refreshRestoredDraftAvailability();
    }
    document.addEventListener('visibilitychange', revalidarFilaAberta);
    window.addEventListener('focus', revalidarFilaAberta);
    window.setInterval(revalidarFilaAberta, 120000);

    function discardDraftState() {
        items.length = 0;
        groups.length = 0;
        currentGroupId = null;
        currentPreviewItem = null;
        inputUsuario.value = '';
        inputLocal.value = '';
        inputCodigo.value = '';
        inputQuantidade.value = '1';
        syncQuantityFieldMode(null);
        clearDraftState();
        hideDraftRestoreBanner();
        renderItems();
        renderCurrentPreview(null, 'idle');
        inputUsuario.focus();
    }

    function clearCurrentItemInputs() {
        inputCodigo.value = '';
        inputQuantidade.value = '1';
        syncQuantityFieldMode(null);
        dropdownCodigo.classList.remove('show');
    }

    function getDefaultFractionUnitCode(item) {
        const unitCode = normalizeOperationalUnitCode(
            item?.fracao_unidade_padrao || item?.devolucao_unidade_codigo || item?.devolucao_unidade_label || ''
        );
        if (unitCode === 'kg' || unitCode === 'litro' || unitCode === 'metro') {
            return unitCode;
        }
        return '';
    }

    function supportsCommonFractional(item) {
        return Boolean(item?.permite_saida_fracionada) && Boolean(getDefaultFractionUnitCode(item));
    }

    function getFractionUnitLabel(unitCode) {
        if (unitCode === 'kg') return 'kg';
        if (unitCode === 'litro') return 'litros';
        if (unitCode === 'metro') return 'metros';
        return 'frações';
    }

    function readQuantidadeInputValue(fallbackValue) {
        const normalized = String(inputQuantidade.value || '').replace(',', '.').trim();
        const parsed = parseFloat(normalized);
        return Number.isFinite(parsed) ? parsed : (fallbackValue || 0);
    }

    function syncQuantityFieldMode(item) {
        const fractionUnitCode = getDefaultFractionUnitCode(item);
        if (supportsCommonFractional(item)) {
            inputQuantidade.min = '0.01';
            inputQuantidade.step = '0.01';
            inputQuantidade.placeholder = 'Ex.: 2,5';
            if (inputQuantidadeHelper) {
                let helperText = 'Saída fracionada disponível: informe em ' + getFractionUnitLabel(fractionUnitCode) + '.';
                if (fractionUnitCode === 'metro') {
                    helperText += ' Para rolos, centímetros continuam disponíveis no modal.';
                }
                inputQuantidadeHelper.textContent = helperText;
            }
            return;
        }

        inputQuantidade.min = '1';
        inputQuantidade.step = '1';
        inputQuantidade.placeholder = '';
        if (inputQuantidadeHelper) {
            inputQuantidadeHelper.textContent = 'Somente números inteiros neste item.';
        }
    }

    function normalizePackageText(value) {
        return String(value || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLowerCase()
            .trim();
    }

    function normalizeOperationalUnitCode(value) {
        const normalized = normalizePackageText(value);
        if (!normalized) return '';
        if (/(^|\b)(par|pares)(\b|$)/.test(normalized)) return 'par';
        if (/(^|\b)(cm|centimetro|centimetros)(\b|$)/.test(normalized)) return 'cm';
        if (/(^|\b)(metro|metros|m|mt|mts)(\b|$)/.test(normalized)) return 'metro';
        if (/(^|\b)(litro|litros|l|lt|lts)(\b|$)/.test(normalized)) return 'litro';
        if (/(^|\b)(kg|quilo|quilos|kilo|kilos)(\b|$)/.test(normalized)) return 'kg';
        if (/(^|\b)(un|und|unidade|unidades|peca|pecas)(\b|$)/.test(normalized)) return 'unidade';
        return normalized;
    }

    function getOperationalUnitCode(item) {
        const candidates = [
            item?.return_unit_code,
            item?.devolucao_unidade_codigo,
            item?.fracao_unidade_padrao,
        ];

        for (const candidate of candidates) {
            const normalized = normalizeOperationalUnitCode(candidate);
            if (normalized) {
                return normalized;
            }
        }

        return '';
    }

    function getOperationalUnitBaseFactor(item) {
        const parsed = parseFloat(item?.devolucao_unidade_fator_base);
        return Number.isFinite(parsed) && parsed > 0 ? parsed : 1;
    }

    function formatStockBalanceBreakdown(item, quantityBase) {
        const numericBalance = Number(quantityBase) || 0;
        const capacity = getPackagingCapacity(item);
        const packagingType = inferPackagingType(item);
        if (!packagingType || !(capacity > 0)) {
            return '';
        }

        const packageCount = Math.floor((numericBalance + STOCK_TOLERANCE) / capacity);
        const looseQuantity = Math.max(0, numericBalance - (packageCount * capacity));
        const packageLabel = getPackagingDisplayName(item, packageCount) || packagingType;
        const looseDisplay = formatBaseQuantityForDisplay(
            { ...item, tipo_embalagem: '', tipo_embalagem_novo: '', capacidade_embalagem: 0, unidades_por_embalagem: 0 },
            looseQuantity
        );

        if (packageCount > 0 && looseQuantity > STOCK_TOLERANCE) {
            return formatarNumeroSimples(packageCount) + ' ' + packageLabel + ' + ' + looseDisplay;
        }
        if (packageCount > 0) {
            return formatarNumeroSimples(packageCount) + ' ' + packageLabel;
        }
        return looseDisplay;
    }

    function hasExplicitOperationalUnit(item) {
        return Boolean(getOperationalUnitCode(item));
    }

    function convertOperationalQuantityToBase(item, quantity) {
        const numericQuantity = Number(quantity) || 0;
        if (numericQuantity <= 0) {
            return 0;
        }
        if (!hasExplicitOperationalUnit(item)) {
            return numericQuantity;
        }

        return numericQuantity * getOperationalUnitBaseFactor(item);
    }

    function convertBaseQuantityToOperational(item, quantity) {
        const numericQuantity = Number(quantity) || 0;
        if (numericQuantity <= 0) {
            return 0;
        }
        if (!hasExplicitOperationalUnit(item)) {
            return numericQuantity;
        }

        const factor = getOperationalUnitBaseFactor(item);
        return factor > 0 ? (numericQuantity / factor) : numericQuantity;
    }

    function getOperationalUnitLabels(item, quantity) {
        const unitCode = getOperationalUnitCode(item);
        const numericQuantity = Number(quantity) || 0;

        if (unitCode === 'par') {
            return {
                singular: 'par',
                plural: numericQuantity === 1 ? 'par' : 'pares'
            };
        }
        if (unitCode === 'litro') {
            return { singular: 'litro', plural: 'litros' };
        }
        if (unitCode === 'kg') {
            return { singular: 'kg', plural: 'kg' };
        }
        if (unitCode === 'metro') {
            return { singular: 'metro', plural: 'metros' };
        }
        if (unitCode === 'cm') {
            return { singular: 'cm', plural: 'cm' };
        }
        if (unitCode === 'unidade') {
            return {
                singular: 'unidade',
                plural: numericQuantity === 1 ? 'unidade' : 'unidades'
            };
        }

        return null;
    }

    function formatBaseQuantityForDisplay(item, quantityBase) {
        const displayQuantity = hasExplicitOperationalUnit(item)
            ? convertBaseQuantityToOperational(item, quantityBase)
            : (Number(quantityBase) || 0);
        const labels = getOperationalUnitLabels(item, displayQuantity) || obterRotuloMedida(item, displayQuantity);
        return formatarQuantidadeMedida(displayQuantity, labels);
    }

    function shouldOfferPackagingChoice(item) {
        if (item?.permite_saida_em_embalagens === true) {
            return true;
        }
        if (item?.permite_saida_em_embalagens === false) {
            return false;
        }
        return null;
    }

    function inferLinearMeasureFromItem(item) {
        const fracaoPadrao = String(item?.fracao_unidade_padrao || '').trim().toLowerCase();
        const unidadeItem = String(item?.unidade || '').trim().toLowerCase();
        const unidadeExibicao = String(item?.unidade_exibicao_total || '').trim().toLowerCase();

        if (/(^|\b)(metro|metros|m|cm)(\b|$)/.test(fracaoPadrao)) return true;
        if (/(^|\b)(metro|metros|m|cm)(\b|$)/.test(unidadeExibicao)) return true;
        if (/(^|\b)(metro|metros|m|cm)(\b|$)/.test(unidadeItem)) return true;
        return false;
    }

    function inferPackagingType(item) {
        const packagingDecision = shouldOfferPackagingChoice(item);
        if (packagingDecision === false) {
            return '';
        }

        const directCandidates = [item?.tipo_embalagem, item?.tipo_embalagem_novo, item?.nome_embalagem];
        for (const candidate of directCandidates) {
            const normalized = normalizePackageText(candidate);
            if (normalized && nomesEmbalagem[normalized]) {
                return normalized;
            }
        }

        const fallbackText = [item?.unidade, item?.categoria, item?.descricao]
            .map(normalizePackageText)
            .join(' ');

        for (const candidate of Object.keys(nomesEmbalagem)) {
            if (fallbackText.includes(candidate)) {
                return candidate;
            }
        }

        if (fallbackText.includes('fita') && inferLinearMeasureFromItem(item)) {
            return 'rolo';
        }

        return '';
    }

    function getPackagingCapacity(item) {
        const explicitCapacity = parseFloat(item?.capacidade_embalagem);
        if (Number.isFinite(explicitCapacity) && explicitCapacity > 0) {
            return explicitCapacity;
        }

        if (shouldOfferPackagingChoice(item) === false) {
            return 0;
        }

        const candidates = [
            item?.unidades_por_embalagem,
            item?.capacidade_embalagem,
            item?.grandeza_referencia,
            item?.litros_por_embalagem,
        ];

        for (const candidate of candidates) {
            const parsed = parseFloat(candidate);
            if (Number.isFinite(parsed) && parsed > 0) {
                return parsed;
            }
        }

        return 0;
    }

    function formatPreviewQuantity(item) {
        if (!item) return '1';
        const quantidade = Number(item.quantidade_exibicao || item.quantidade_input || item.quantidade || inputQuantidade.value || 1);
        const unidade = String(item.unidade_label || '').trim();
        if (unidade) {
            return quantidade + ' ' + unidade;
        }

        const explicitLabels = getOperationalUnitLabels(item, quantidade);
        if (explicitLabels) {
            return formatarQuantidadeMedida(quantidade, explicitLabels);
        }

        return String(quantidade);
    }

    function getBaseStockValue(item) {
        const saldoDisponivel = Number(item?.saldo_disponivel);
        if (Number.isFinite(saldoDisponivel) && saldoDisponivel >= 0) {
            return saldoDisponivel;
        }
        const saldoTotal = Number(item?.saldo);
        if (Number.isFinite(saldoTotal) && saldoTotal >= 0) {
            return saldoTotal;
        }
        return 0;
    }

    function getItemRequestedBaseQuantity(item) {
        if (!item) {
            return 0;
        }

        if (item.em_embalagens === true) {
            const quantidadePacotes = Number(item.quantidade_input ?? item.quantidade_exibicao ?? item.quantidade) || 0;
            const capacidade = getPackagingCapacity(item);
            if (capacidade > 0) {
                return quantidadePacotes * capacidade;
            }
        }

        if (hasExplicitOperationalUnit(item)) {
            const quantidadeOperacional = Number(item.quantidade_input ?? item.quantidade_exibicao ?? item.quantidade);
            return Number.isFinite(quantidadeOperacional) && quantidadeOperacional > 0
                ? convertOperationalQuantityToBase(item, quantidadeOperacional)
                : 0;
        }

        const quantidadeBase = Number(item.quantidade);
        if (Number.isFinite(quantidadeBase) && quantidadeBase > 0) {
            return quantidadeBase;
        }

        const quantidadeDigitada = Number(item.quantidade_input ?? item.quantidade_exibicao);
        return Number.isFinite(quantidadeDigitada) && quantidadeDigitada > 0 ? quantidadeDigitada : 0;
    }

    function formatCurrencyBR(value) {
        return window.GalintCore.formatCurrencyBR(value);
    }

    function getItemFinancialReference(item) {
        const reference = item && item.valor_referencia && typeof item.valor_referencia === 'object'
            ? item.valor_referencia
            : null;
        const unitPriceBase = Number(reference?.valor_unitario_base);
        const hasValue = Boolean(reference?.disponivel) && Number.isFinite(unitPriceBase) && unitPriceBase > 0;

        return {
            hasValue: hasValue,
            unitPriceBase: hasValue ? unitPriceBase : 0,
            unitPriceDisplay: String(reference?.valor_unitario_display || '').trim(),
            unitPriceDisplayFull: String(reference?.valor_unitario_display_full || '').trim(),
            sourceLabel: String(reference?.origem_label || '').trim(),
        };
    }

    function getPackagingDisplayName(item, quantidade) {
        const numericQuantity = Number(quantidade) || 0;
        const singularName = String(item?.nome_embalagem || inferPackagingType(item) || '').trim();
        const pluralName = String(item?.nome_embalagem_plural || '').trim();

        if (!singularName && !pluralName) {
            return '';
        }

        if (numericQuantity > 0 && numericQuantity < 2) {
            return singularName || pluralName;
        }

        return pluralName || singularName;
    }

    function buildItemConversionDisplay(item, baseQuantity) {
        if (!item || !(baseQuantity > 0)) {
            return '';
        }

        const previewQuantity = formatPreviewQuantity(item);
        const baseDisplay = formatBaseQuantityForDisplay(item, baseQuantity);
        if (previewQuantity && baseDisplay && previewQuantity !== baseDisplay) {
            return previewQuantity + ' = ' + baseDisplay;
        }

        const packagingType = inferPackagingType(item);
        const packagingCapacity = getPackagingCapacity(item);
        if (!packagingType || !(packagingCapacity > 0) || item.em_embalagens === true) {
            return '';
        }

        const packagingQuantity = baseQuantity / packagingCapacity;
        if (!Number.isFinite(packagingQuantity) || packagingQuantity <= 0) {
            return '';
        }
        if (Math.abs(packagingQuantity - Math.round(packagingQuantity)) <= 0.000001) {
            return '';
        }

        const packagingLabel = getPackagingDisplayName(item, packagingQuantity);
        if (!packagingLabel) {
            return '';
        }

        return baseDisplay + ' = ' + formatarNumeroSimples(packagingQuantity) + ' ' + packagingLabel;
    }

    function buildItemFinancialSummary(item) {
        const reference = getItemFinancialReference(item);
        if (!reference.hasValue) {
            return null;
        }

        const baseQuantity = getItemRequestedBaseQuantity(item);
        if (!(baseQuantity > 0)) {
            return null;
        }

        const totalValue = reference.unitPriceBase * baseQuantity;
        if (!(totalValue > 0)) {
            return null;
        }

        const conversionDisplay = buildItemConversionDisplay(item, baseQuantity);
        return {
            totalValue: totalValue,
            totalDisplay: formatCurrencyBR(totalValue),
            detailDisplay: conversionDisplay || reference.unitPriceDisplay || '',
            detailDisplayFull: conversionDisplay || reference.unitPriceDisplayFull || '',
            detailKind: conversionDisplay ? 'conversion' : (reference.unitPriceDisplay ? 'unit-price' : ''),
            sourceLabel: reference.sourceLabel,
        };
    }

    function buildItemValueHtml(item) {
        const summary = buildItemFinancialSummary(item);
        if (!summary || !summary.totalDisplay) {
            return '';
        }

        return '<div class="item-value-total">' + escapeHtml(summary.totalDisplay) + '</div>'
            + (summary.detailDisplay
                ? '<div class="item-value-detail">' + escapeHtml(summary.detailDisplay) + '</div>'
                : '');
    }

    function getPendingBaseQuantityForCode(codigo, options) {
        const normalizedCode = String(codigo || '').trim();
        if (!normalizedCode) {
            return 0;
        }

        const extraOptions = options || {};
        const excludeItemId = extraOptions.excludeItemId;

        return items.reduce((accumulator, queuedItem) => {
            if (String(queuedItem?.codigo || '').trim() !== normalizedCode) {
                return accumulator;
            }
            if (excludeItemId != null && queuedItem?.id === excludeItemId) {
                return accumulator;
            }
            return accumulator + getItemRequestedBaseQuantity(queuedItem);
        }, 0);
    }

    function buildRuntimeStockSnapshot(item, options) {
        const extraOptions = options || {};
        const capacity = getPackagingCapacity(item);
        const baseTotal = Math.max(0, getBaseStockValue(item));
        const pendingBase = Math.max(0, getPendingBaseQuantityForCode(item?.codigo, extraOptions));
        const currentDraftBase = Math.max(0, Number(extraOptions.currentDraftBase) || 0);
        const availableBeforeDraft = Math.max(0, baseTotal - pendingBase);
        const availableAfterDraft = Math.max(0, availableBeforeDraft - currentDraftBase);
        const packagingAvailableBeforeDraft = capacity > 0
            ? Math.max(0, Math.floor((availableBeforeDraft + STOCK_TOLERANCE) / capacity))
            : 0;
        const packagingAvailableAfterDraft = capacity > 0
            ? Math.max(0, Math.floor((availableAfterDraft + STOCK_TOLERANCE) / capacity))
            : 0;

        return {
            baseTotal,
            capacity,
            pendingBase,
            currentDraftBase,
            availableBeforeDraft,
            availableAfterDraft,
            packagingAvailableBeforeDraft,
            packagingAvailableAfterDraft,
        };
    }

    function buildAdjustedBalanceItem(item, snapshot, options) {
        if (!item) {
            return item;
        }

        const effectiveSnapshot = snapshot || buildRuntimeStockSnapshot(item, options);
        const adjustedItem = { ...item };
        adjustedItem.saldo = effectiveSnapshot.availableAfterDraft;
        adjustedItem.saldo_disponivel = effectiveSnapshot.availableAfterDraft;
        if (effectiveSnapshot.capacity > 0) {
            adjustedItem.saldo_embalagens = effectiveSnapshot.packagingAvailableAfterDraft;
            adjustedItem.saldo_unidades_soltas = Math.max(
                0,
                effectiveSnapshot.availableAfterDraft - (effectiveSnapshot.packagingAvailableAfterDraft * effectiveSnapshot.capacity)
            );
        }
        return adjustedItem;
    }

    function formatStockShortageMessage(item, requestedDisplay, availableDisplay, stockLabel) {
        const description = String(item?.descricao || item?.codigo || 'Item').trim();
        const requestedText = String(requestedDisplay || '').trim();
        const availableText = String(availableDisplay || '').trim();
        const stockText = String(stockLabel || 'Saldo disponível').trim();
        return description + '\n\nSolicitado: ' + requestedText + '\nDisponível agora: ' + availableText + '\n' + stockText;
    }

    function showStockShortageMessage(title, item, requestedDisplay, availableDisplay, stockLabel) {
        const heading = String(title || 'Saldo insuficiente').trim() || 'Saldo insuficiente';
        const message = formatStockShortageMessage(item, requestedDisplay, availableDisplay, stockLabel);
        if (typeof showErrorModal === 'function') {
            showErrorModal(heading, message);
            return;
        }
        window.alert(heading + '\n\n' + message);
    }

    function validateDraftAgainstRuntimeStock(item, options) {
        const extraOptions = options || {};
        const draftMode = extraOptions.mode || 'base';
        const silent = extraOptions.silent === true;
        const effectiveItem = item || {};
        const rotuloMedida = obterRotuloMedida(effectiveItem, effectiveItem.quantidade_input);
        let currentDraftBase = 0;
        let requestedDisplay = formatarQuantidadeMedida(effectiveItem.quantidade_input, rotuloMedida);

        if (draftMode === 'package') {
            const capacidade = getPackagingCapacity(effectiveItem);
            currentDraftBase = (Number(effectiveItem.quantidade_input) || 0) * capacidade;
            const nomes = nomesEmbalagem[effectiveItem.tipo_embalagem] || { singular: 'embalagem', plural: 'embalagens' };
            requestedDisplay = formatarNumeroSimples(effectiveItem.quantidade_input) + ' ' + ((Number(effectiveItem.quantidade_input) || 0) === 1 ? nomes.singular : nomes.plural);
        } else if (draftMode === 'cm') {
            currentDraftBase = (Number(effectiveItem.quantidade_input) || 0) / 100;
            requestedDisplay = formatarNumeroSimples(effectiveItem.quantidade_input) + ' cm';
        } else {
            currentDraftBase = Number(effectiveItem.quantidade_input) || Number(effectiveItem.quantidade) || 0;
        }

        const snapshot = buildRuntimeStockSnapshot(effectiveItem, {
            excludeItemId: extraOptions.excludeItemId,
            currentDraftBase,
        });

        if (draftMode === 'package') {
            const availablePackagesDisplay = formatarNumeroSimples(snapshot.packagingAvailableBeforeDraft) + ' ' + (
                snapshot.packagingAvailableBeforeDraft === 1
                    ? ((nomesEmbalagem[effectiveItem.tipo_embalagem] || { singular: 'embalagem' }).singular)
                    : ((nomesEmbalagem[effectiveItem.tipo_embalagem] || { plural: 'embalagens' }).plural)
            );
            if ((Number(effectiveItem.quantidade_input) || 0) > snapshot.packagingAvailableBeforeDraft + STOCK_TOLERANCE) {
                if (!silent) {
                    showStockShortageMessage(
                        'Saldo insuficiente para embalagens fechadas',
                        effectiveItem,
                        requestedDisplay,
                        availablePackagesDisplay,
                        'Estoque fechado disponível agora.'
                    );
                }
                return { ok: false, snapshot };
            }
            return { ok: true, snapshot };
        }

        if (currentDraftBase > snapshot.availableBeforeDraft + STOCK_TOLERANCE) {
            const availableDisplay = formatBaseQuantityForDisplay(effectiveItem, snapshot.availableBeforeDraft);
            if (!silent) {
                showStockShortageMessage(
                    'Saldo insuficiente',
                    effectiveItem,
                    requestedDisplay,
                    availableDisplay,
                    'Saldo disponível agora, já descontando o que está pendente na lista.'
                );
            }
            return { ok: false, snapshot };
        }

        return { ok: true, snapshot };
    }

    function buildMirrorDraftPayload() {
        const quantidadeDigitada = readQuantidadeInputValue(1) || 1;
        return {
            codigo: String(inputCodigo.value || '').trim(),
            quantidade: quantidadeDigitada,
            quantidade_display: formatarNumeroSimples(quantidadeDigitada),
            usuario: String(inputUsuario.value || '').trim(),
            local_servico: String(inputLocal.value || '').trim(),
        };
    }

    function cloneMirrorBatchItem(item, status) {
        if (!item) {
            return null;
        }

        const financial = buildItemFinancialSummary(item);

        return {
            codigo: item.codigo || '',
            descricao: item.descricao || item.codigo || '',
            quantidade: item.quantidade_exibicao || item.quantidade_input || item.quantidade || 1,
            quantidade_display: formatPreviewQuantity(item),
            usuario: String(item.usuario || inputUsuario.value || '').trim(),
            local: String(item.local || inputLocal.value || '').trim(),
            foto_url: item.foto_url || '',
            valor_total_display: financial?.totalDisplay || '',
            valor_detalhe_display: financial?.detailDisplay || '',
            valor_origem_label: financial?.sourceLabel || '',
            status: status || 'queued',
        };
    }

    function buildMirrorBatchItems(previewItem, config) {
        const extraConfig = config || {};
        const defaultStatus = String(extraConfig.defaultStatus || 'queued').trim().toLowerCase() || 'queued';
        const sourceItems = Array.isArray(extraConfig.batchItems) ? extraConfig.batchItems : items;
        const batchItems = sourceItems
            .map((entry) => cloneMirrorBatchItem(entry, defaultStatus))
            .filter(Boolean);

        if (previewItem && String(extraConfig.previewStatus || '').trim().toLowerCase() === 'preview') {
            const previewEntry = cloneMirrorBatchItem(previewItem, 'preview');
            const duplicateIndex = batchItems.findIndex((entry) => {
                return entry.codigo === previewEntry.codigo
                    && entry.usuario === previewEntry.usuario
                    && entry.local === previewEntry.local
                    && entry.quantidade_display === previewEntry.quantidade_display;
            });
            if (duplicateIndex === -1) {
                batchItems.push(previewEntry);
            }
        }

        return batchItems.slice(-8);
    }

    function publishMirrorState(payload) {
        const launcher = window.GalintMirrorScreenLauncher;
        if (launcher && typeof launcher.publishMirrorState === 'function') {
            launcher.publishMirrorState(payload, {
                storageKey: mirrorStorageKey,
                channel: mirrorChannel,
            });
            return;
        }
        try {
            window.localStorage.setItem(mirrorStorageKey, JSON.stringify(payload));
        } catch (error) {
            console.error('Erro ao persistir estado do painel espelho:', error);
        }
        if (mirrorChannel) {
            try {
                mirrorChannel.postMessage(payload);
            } catch (error) {
                console.error('Erro ao publicar estado do painel espelho:', error);
            }
        }
    }

    function buildMirrorPayload(status, item, extra) {
        const extraConfig = extra || {};
        const actor = String((item && item.usuario) || inputUsuario.value || '').trim();
        const local = String((item && item.local) || inputLocal.value || '').trim();
        const batchItems = buildMirrorBatchItems(item, {
            batchItems: extraConfig.batchItems,
            previewStatus: status,
            defaultStatus: extraConfig.batchItemStatus || (status === 'completed' ? 'completed' : 'queued'),
        });
        const batchTotalCandidate = Number(extraConfig.batchTotal);
        const batchTotal = Number.isFinite(batchTotalCandidate) && batchTotalCandidate > 0
            ? batchTotalCandidate
            : batchItems.length;
        const payload = {
            kind: 'saida',
            kind_label: 'Saida',
            status: status,
            generated_at: new Date().toISOString(),
            source_label: String(extraConfig.sourceLabel || 'registro de saida'),
            batch_label: String(extraConfig.batchLabel || (batchTotal + ' item(ns) na coleta')),
            batch_total: batchTotal,
            batch_items: batchItems,
            draft: buildMirrorDraftPayload(),
            actor: {
                nome: actor,
            },
            context: {
                local_servico: local,
            },
        };

        if (extraConfig.operatorActive) {
            payload.operator_active = true;
        }

        if (item) {
            const previewDraftBase = status === 'preview'
                ? getItemRequestedBaseQuantity({ ...item, quantidade: item.quantidade_input })
                : 0;
            const adjustedItem = buildAdjustedBalanceItem(item, buildRuntimeStockSnapshot(item, {
                currentDraftBase: previewDraftBase,
            }));
            const financial = buildItemFinancialSummary(item);
            payload.item = {
                codigo: item.codigo || '',
                descricao: item.descricao || item.codigo || '',
                categoria: item.categoria || '',
                marca: item.marca || '',
                foto_url: item.foto_url || '',
                saldo: adjustedItem.saldo,
                saldo_display: formatarSaldoItem(adjustedItem) || item.saldo_display || '',
                financial: financial ? {
                    valor_total_display: financial.totalDisplay,
                    valor_detalhe_display: financial.detailDisplay,
                    valor_origem_label: financial.sourceLabel || '',
                } : null,
            };
            payload.movement = {
                quantidade: item.quantidade_exibicao || item.quantidade_input || item.quantidade || 1,
                quantidade_display: formatPreviewQuantity(item),
                valor_total_display: financial?.totalDisplay || '',
                valor_detalhe_display: financial?.detailDisplay || '',
            };
        }

        return payload;
    }

    function scheduleMirrorOperatorHeartbeat() {
        if (currentPreviewItem) {
            renderCurrentPreview(currentPreviewItem, 'preview');
            return;
        }

        if (mirrorActivityTimer !== null) {
            window.clearTimeout(mirrorActivityTimer);
        }

        mirrorActivityTimer = window.setTimeout(function() {
            mirrorActivityTimer = null;
            publishMirrorState(buildMirrorPayload('idle', null, {
                operatorActive: true,
                sourceLabel: 'preparacao da saida',
            }));
        }, 80);
    }

    function renderCurrentPreview(item, status, publishState) {
        const previewStatus = status || (item ? 'preview' : 'idle');
        const shouldPublish = publishState !== false;
        if (!currentItemPreview) return;
        if (!item) {
            currentItemPreview.className = 'operation-preview is-empty';
            currentItemPreview.innerHTML = '' +
                '<div class="operation-preview-body">' +
                    '<span class="operation-preview-eyebrow"><i class="bi bi-display"></i> Painel operacional</span>' +
                    '<div class="operation-preview-placeholder">' +
                        '<i class="bi bi-card-image"></i>' +
                        '<div><strong>Nenhum item em foco</strong><div class="operation-preview-note">Selecione ou adicione um item para ver foto, quantidade e contexto da saida.</div></div>' +
                    '</div>' +
                '</div>';
            if (shouldPublish) {
                publishMirrorState(buildMirrorPayload(previewStatus, null));
            }
            return;
        }

        const fotoHtml = item.foto_url
            ? '<img src="' + escapeHtml(item.foto_url) + '" alt="' + escapeHtml(item.descricao || item.codigo || 'Item') + '">' 
            : '<div class="operation-preview-placeholder"><i class="bi bi-image"></i><div>Sem foto do item</div></div>';
        const usuario = String(item.usuario || inputUsuario.value || '').trim() || 'Nao informado';
        const local = String(item.local || inputLocal.value || '').trim() || 'Nao informado';
        const previewDraftBase = previewStatus === 'preview' ? getItemRequestedBaseQuantity({ ...item, quantidade: item.quantidade_input }) : 0;
        const stockSnapshot = buildRuntimeStockSnapshot(item, {
            currentDraftBase: previewDraftBase,
        });
        const adjustedBalanceItem = buildAdjustedBalanceItem(item, stockSnapshot);
        const saldo = formatarSaldoItem(adjustedBalanceItem) || String(item.saldo_display || item.saldo || '').trim() || 'Nao informado';
        const quantidade = formatPreviewQuantity(item);
        const categoriaNorm = normalizeAutocompleteText(item.categoria || '');
        const runtimeStockNote = stockSnapshot.pendingBase > STOCK_TOLERANCE
            ? 'Pendente na lista: ' + formatBaseQuantityForDisplay(item, stockSnapshot.pendingBase) + '. '
            : '';
        const availabilityNote = previewStatus === 'preview'
            ? runtimeStockNote + 'Disponivel apos esta retirada: ' + formatBaseQuantityForDisplay(item, stockSnapshot.availableAfterDraft) + '.'
            : runtimeStockNote + 'Disponivel para novas retiradas: ' + formatBaseQuantityForDisplay(item, stockSnapshot.availableAfterDraft) + '.';
        const custodyNote = String(item.custodia_resumo || '').trim() ? ' ' + String(item.custodia_resumo).trim() : '';
        const previewNote = categoriaNorm.includes('ferrament')
            ? availabilityNote + custodyNote + ' Custodia automatica sera registrada quando esta saida for confirmada.'
            : availabilityNote + ' Este painel e a base da futura tela espelho para segundo monitor.';

        currentItemPreview.className = 'operation-preview';
        currentItemPreview.innerHTML = '' +
            '<div class="operation-preview-media">' + fotoHtml + '</div>' +
            '<div class="operation-preview-body">' +
                '<span class="operation-preview-eyebrow"><i class="bi bi-box-arrow-right"></i> Em preparacao</span>' +
                '<div>' +
                    '<h3 class="operation-preview-title">' + escapeHtml(item.descricao || item.codigo || 'Item') + '</h3>' +
                    '<div class="operation-preview-subtitle">Codigo ' + escapeHtml(item.codigo || '—') + (item.categoria ? ' • ' + escapeHtml(item.categoria) : '') + (item.marca ? ' • ' + escapeHtml(item.marca) : '') + '</div>' +
                '</div>' +
                '<div class="operation-preview-grid">' +
                    '<div class="operation-preview-stat"><span class="operation-preview-stat-label">Quantidade</span><span class="operation-preview-stat-value">' + escapeHtml(quantidade) + '</span></div>' +
                    '<div class="operation-preview-stat"><span class="operation-preview-stat-label">Saldo</span><span class="operation-preview-stat-value">' + escapeHtml(saldo) + '</span></div>' +
                    '<div class="operation-preview-stat"><span class="operation-preview-stat-label">Colaborador</span><span class="operation-preview-stat-value">' + escapeHtml(usuario) + '</span></div>' +
                    '<div class="operation-preview-stat"><span class="operation-preview-stat-label">Local</span><span class="operation-preview-stat-value">' + escapeHtml(local) + '</span></div>' +
                '</div>' +
                '<div class="operation-preview-note">' + escapeHtml(previewNote) + '</div>' +
            '</div>';
        if (shouldPublish) {
            publishMirrorState(buildMirrorPayload(previewStatus, item));
        }
    }

    async function loadPreviewForCode(codigo) {
        const rawCodigo = String(codigo || '').trim();
        if (!rawCodigo) {
            currentPreviewItem = null;
            syncQuantityFieldMode(null);
            renderCurrentPreview(null);
            return;
        }
        try {
            const response = await window.galintFetchWithAuth(
                '/movimentos/item-info/' + encodeURIComponent(rawCodigo),
                undefined,
                'Sua sessão expirou ao carregar o item. Faça login novamente.'
            );
            const data = await response.json();
            if (!response.ok || !data?.found) {
                return;
            }
            currentPreviewItem = {
                ...currentPreviewItem,
                ...data,
                codigo: data.codigo || rawCodigo,
                usuario: String(inputUsuario.value || '').trim(),
                local: String(inputLocal.value || '').trim(),
                quantidade_input: readQuantidadeInputValue(1) || 1,
                unidade_fracionada: supportsCommonFractional(data) ? getDefaultFractionUnitCode(data) : null,
            };
            syncQuantityFieldMode(currentPreviewItem);
            renderCurrentPreview(currentPreviewItem, 'preview');
        } catch (error) {
            if (error && error.isAuthRedirect) {
                return;
            }
            console.error('Erro ao carregar preview do item:', error);
        }
    }
    
    const dropdownUsuario = document.getElementById('autocomplete-dropdown-usuario');
    const dropdownCodigo = document.getElementById('autocomplete-dropdown-codigo');
    let debounceTimerUsuario = null;
    let debounceTimerCodigo = null;
    let itemSearchRequestId = 0;
    let currentFuncionarios = [];
    let currentItens = [];
    const scannerCommitDelay = 2000;
    const scannerState = {
        codigo: '',
        quantidade: 0,
        timer: null,
        inputTimer: null,
        keyTimes: [],
        committing: false
    };

    function normalizeScannerCode(value) {
        return String(value || '').replace(/[\r\n\t]+/g, '').trim();
    }

    function clearScannerTimers() {
        if (scannerState.timer) {
            window.clearTimeout(scannerState.timer);
            scannerState.timer = null;
        }
        if (scannerState.inputTimer) {
            window.clearTimeout(scannerState.inputTimer);
            scannerState.inputTimer = null;
        }
    }

    // preventScroll mantém o leitor de código ativo sem arrastar a página de volta ao topo
    // quando o operador está mexendo na lista mais abaixo.
    function focusWithoutScroll(element) {
        if (!element || typeof element.focus !== 'function') {
            return;
        }
        try {
            element.focus({ preventScroll: true });
        } catch (error) {
            element.focus();
        }
    }

    function focusScannerField() {
        window.setTimeout(function() {
            if (!inputCodigo) return;
            const activeModal = document.querySelector('.modal.show');
            if (!activeModal) {
                focusWithoutScroll(inputCodigo);
            }
        }, 40);
    }

    function playFeedbackTone(kind) {
        const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextCtor) return;
        try {
            const context = new AudioContextCtor();
            const oscillator = context.createOscillator();
            const gain = context.createGain();
            oscillator.type = 'sine';
            oscillator.frequency.value = kind === 'error' ? 220 : 660;
            gain.gain.value = 0.035;
            oscillator.connect(gain);
            gain.connect(context.destination);
            oscillator.start();
            oscillator.stop(context.currentTime + 0.08);
            oscillator.addEventListener('ended', function() {
                context.close().catch(function() {});
            });
        } catch (error) {
            // Sem áudio disponível no navegador atual.
        }
    }

    function isLikelyScannerTyping() {
        const now = Date.now();
        scannerState.keyTimes = scannerState.keyTimes.filter(function(entryTime) {
            return now - entryTime < 1200;
        });
        if (scannerState.keyTimes.length < 5) {
            return false;
        }
        const intervals = [];
        for (let index = 1; index < scannerState.keyTimes.length; index += 1) {
            intervals.push(scannerState.keyTimes[index] - scannerState.keyTimes[index - 1]);
        }
        const averageInterval = intervals.reduce(function(total, value) { return total + value; }, 0) / intervals.length;
        return averageInterval <= 85;
    }

    function scheduleScannerCommit() {
        if (scannerState.timer) {
            window.clearTimeout(scannerState.timer);
        }
        scannerState.timer = window.setTimeout(function() {
            commitPendingScannerReads();
        }, scannerCommitDelay);
    }

    async function commitPendingScannerReads() {
        const codigo = normalizeScannerCode(scannerState.codigo);
        const quantidade = Number(scannerState.quantidade || 0);
        if (scannerState.committing) {
            if (codigo && quantidade > 0) {
                scheduleScannerCommit();
            }
            return;
        }
        if (!codigo || quantidade <= 0) {
            return;
        }

        clearScannerTimers();
        scannerState.codigo = '';
        scannerState.quantidade = 0;
        scannerState.committing = true;

        try {
            inputCodigo.value = codigo;
            inputQuantidade.value = String(quantidade);
            const added = await adicionarItemDosCampos({ fromScanner: true, codigo: codigo, quantidade: quantidade });
            playFeedbackTone(added ? 'success' : 'error');
        } catch (error) {
            playFeedbackTone('error');
        } finally {
            scannerState.committing = false;
            inputCodigo.value = '';
            inputQuantidade.value = '1';
            syncQuantityFieldMode(null);
            if (scannerState.codigo && scannerState.quantidade > 0) {
                scheduleScannerCommit();
            }
            focusScannerField();
        }
    }

    function registerScannerRead(rawCode) {
        const codigo = normalizeScannerCode(rawCode);
        if (!codigo) {
            return;
        }

        if (scannerState.codigo && scannerState.codigo !== codigo) {
            commitPendingScannerReads();
            scannerState.codigo = codigo;
            scannerState.quantidade = 1;
        } else {
            scannerState.codigo = codigo;
            scannerState.quantidade = Number(scannerState.quantidade || 0) + 1;
        }

        inputCodigo.value = '';
        dropdownCodigo.classList.remove('show');
        scheduleScannerCommit();
        focusScannerField();
    }

    function scheduleScannerInputCommit(rawCode) {
        const codigo = normalizeScannerCode(rawCode);
        if (!codigo || codigo.length < 4 || !isLikelyScannerTyping()) {
            if (scannerState.inputTimer) {
                window.clearTimeout(scannerState.inputTimer);
                scannerState.inputTimer = null;
            }
            return;
        }
        if (scannerState.inputTimer) {
            window.clearTimeout(scannerState.inputTimer);
        }
        scannerState.inputTimer = window.setTimeout(function() {
            const currentCode = normalizeScannerCode(inputCodigo.value);
            if (currentCode === codigo) {
                scannerState.codigo = codigo;
                scannerState.quantidade = Math.max(Number(scannerState.quantidade || 0), 1);
                commitPendingScannerReads();
            }
        }, scannerCommitDelay);
    }
    
    // Autocomplete de usuário
    inputUsuario.addEventListener('input', function() {
        const query = this.value.trim();
        clearTimeout(debounceTimerUsuario);
        
        if (query.length < 1) {
            dropdownUsuario.classList.remove('show');
            return;
        }
        
        debounceTimerUsuario = setTimeout(() => {
            const normalizedQuery = normalizeAutocompleteText(query);
            currentFuncionarios = usuariosAutocompleteData.filter(func => {
                const nome = normalizeAutocompleteText(func.nome);
                const matricula = normalizeAutocompleteText(func.matricula);
                return nome.includes(normalizedQuery) || matricula.includes(normalizedQuery);
            }).slice(0, 20);

            showAutocompleteUsuario(currentFuncionarios);
        }, 150);
    });
    
    function showAutocompleteUsuario(funcionarios) {
        if (funcionarios.length === 0) {
            dropdownUsuario.classList.remove('show');
            return;
        }
        
        dropdownUsuario.innerHTML = funcionarios.map((func, index) => {
            return '<div class=\"autocomplete-item\" data-index=\"' + index + '\">' +
                '<div class=\"autocomplete-item-title\">' + func.nome + '</div>' +
                '<div class=\"autocomplete-item-details\">Matrícula: ' + func.matricula +
                (func.setor ? ' | Setor: ' + func.setor : '') +
                (func.cargo ? ' | Cargo: ' + func.cargo : '') + '</div>' +
                '</div>';
        }).join('');
        
        dropdownUsuario.classList.add('show');
        
        dropdownUsuario.querySelectorAll('.autocomplete-item').forEach(item => {
            item.addEventListener('click', function() {
                const index = parseInt(this.getAttribute('data-index'));
                selectUsuario(currentFuncionarios[index]);
            });
        });
    }
    
    function selectUsuario(func) {
        inputUsuario.value = func.nome + ' — ' + func.matricula;
        dropdownUsuario.classList.remove('show');
        if (!inputLocal.value) {
            inputLocal.focus();
        } else {
            inputCodigo.focus();
        }
    }
    
    // Keyboard navigation para usuário
    inputUsuario.addEventListener('keydown', function(e) {
        const items = dropdownUsuario.querySelectorAll('.autocomplete-item');
        const activeItem = dropdownUsuario.querySelector('.autocomplete-item.active');
        let currentIndex = -1;
        
        if (activeItem) {
            currentIndex = Array.from(items).indexOf(activeItem);
        }
        
        if (e.key === 'ArrowDown') {
            e.preventDefault();
            if (currentIndex < items.length - 1) {
                setActiveItem(items, currentIndex + 1);
            }
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            if (currentIndex > 0) {
                setActiveItem(items, currentIndex - 1);
            }
        } else if (e.key === 'Enter' && activeItem) {
            e.preventDefault();
            const index = parseInt(activeItem.getAttribute('data-index'));
            selectUsuario(currentFuncionarios[index]);
        } else if (e.key === 'Escape') {
            dropdownUsuario.classList.remove('show');
        }
    });
    
    // Autocomplete de código
    inputCodigo.addEventListener('input', function() {
        const query = this.value.trim();
        clearTimeout(debounceTimerCodigo);
        scheduleMirrorOperatorHeartbeat();
        scheduleScannerInputCommit(query);
        
        if (query.length < 1) {
            dropdownCodigo.classList.remove('show');
            return;
        }
        
        debounceTimerCodigo = setTimeout(async () => {
            const requestId = ++itemSearchRequestId;
            try {
                currentItens = await fetchItemSuggestions(query);
                if (requestId !== itemSearchRequestId) {
                    return;
                }
                showAutocompleteCodigo(currentItens);
            } catch (error) {
                if (error && error.isAuthRedirect) {
                    return;
                }
                console.error('Erro ao buscar itens:', error);
                if (requestId === itemSearchRequestId) {
                    currentItens = [];
                    dropdownCodigo.classList.remove('show');
                }
            }
        }, 150);
    });
    
    function formatarSaldoItem(item) {
        try {
            if (!item || item.saldo === undefined || item.saldo === null) return '';
            
            const saldo = parseFloat(item.saldo) || 0;
            const packagingBreakdown = formatStockBalanceBreakdown(item, saldo);
            if (packagingBreakdown) {
                return packagingBreakdown;
            }
            if (hasExplicitOperationalUnit(item)) {
                return formatBaseQuantityForDisplay(item, saldo);
            }

            const tipoEmbalagem = inferPackagingType(item);
            const unidadesPorEmb = getPackagingCapacity(item);
            const grandezaRef = parseFloat(item.grandeza_referencia) || 0;
            const litrosPorEmb = parseFloat(item.litros_por_embalagem) || 0;
            
            // Se tem embalagem com unidades_por_embalagem
            if (tipoEmbalagem && unidadesPorEmb > 0) {
                const qtdEmbalagens = Math.floor(saldo / unidadesPorEmb);
                const unidadesSoltas = saldo - (qtdEmbalagens * unidadesPorEmb);
                const plural = (qtdEmbalagens !== 1 ? 's' : '');

                // No sistema, `grandeza_referencia` e `litros_por_embalagem` são numéricos.
                // Usamos isso para inferir a unidade interna (kg/L/m/un).
                let unidadeSolta = 'un';
                if (litrosPorEmb > 0) {
                    unidadeSolta = 'L';
                } else if (grandezaRef > 0 && (tipoEmbalagem === 'balde' || tipoEmbalagem === 'bombona' || tipoEmbalagem === 'lata' || tipoEmbalagem === 'pacote' || tipoEmbalagem === 'saco')) {
                    unidadeSolta = 'kg';
                } else if (tipoEmbalagem === 'rolo') {
                    unidadeSolta = 'm';
                }

                if (qtdEmbalagens > 0) {
                    if (unidadesSoltas > 0.000001) {
                        const soltaTxt = (unidadeSolta === 'un') ? Math.round(unidadesSoltas) : unidadesSoltas.toFixed(2);
                        const looseSuffix = Math.abs(unidadesSoltas - 1) <= 0.000001 ? 'solto' : 'soltos';
                        return qtdEmbalagens + ' ' + tipoEmbalagem + plural + ' + ' + soltaTxt + ' ' + unidadeSolta + ' ' + looseSuffix;
                    }
                    return qtdEmbalagens + ' ' + tipoEmbalagem + plural;
                }

                // Sem embalagens completas: mostra o total na unidade interna.
                const totalTxt = (unidadeSolta === 'un') ? Math.round(saldo) : saldo.toFixed(2);
                const looseSuffix = Math.abs(saldo - 1) <= 0.000001 ? 'solto' : 'soltos';
                return totalTxt + ' ' + unidadeSolta + ' ' + looseSuffix;
            }
            
            // Fallback: mostra saldo usando a unidade operacional do item.
            return formatarQuantidadeMedida(saldo, obterRotuloMedida(item, saldo));
        } catch (e) {
            console.error('Erro ao formatar saldo:', e);
            return item.saldo_display ? String(item.saldo_display) : (item.saldo ? String(item.saldo) : '');
        }
    }

    function normalizarUnidadeMedida(item) {
        const explicitUnitCode = getOperationalUnitCode(item);
        if (explicitUnitCode === 'par') return 'par';
        if (explicitUnitCode === 'litro') return 'litro';
        if (explicitUnitCode === 'kg') return 'kg';
        if (explicitUnitCode === 'metro' || explicitUnitCode === 'cm') return 'metro';
        if (explicitUnitCode === 'unidade') return 'unidade';

        const fracaoPadrao = String(item.fracao_unidade_padrao || '').trim().toLowerCase();
        const unidadeItem = String(item.unidade || '').trim().toLowerCase();
        const unidadeExibicao = String(item.unidade_exibicao_total || '').trim().toLowerCase();
        const litrosPorEmb = parseFloat(item.litros_por_embalagem) || 0;
        const grandezaRef = parseFloat(item.grandeza_referencia) || 0;
        const tipoEmbalagem = inferPackagingType(item);

        if (tipoEmbalagem === 'rolo') return 'metro';
        if (litrosPorEmb > 0) return 'litro';
        if (grandezaRef > 0 && (tipoEmbalagem === 'balde' || tipoEmbalagem === 'bombona' || tipoEmbalagem === 'lata' || tipoEmbalagem === 'pacote' || tipoEmbalagem === 'saco')) return 'kg';
        if (/(^|\b)(par|pares)(\b|$)/.test(unidadeItem)) return 'par';
        if (/(^|\b)(kg|quilo|quilos)(\b|$)/.test(unidadeItem)) return 'kg';
        if (/(^|\b)(litro|litros|l|lt|lts)(\b|$)/.test(unidadeItem)) return 'litro';
        if (/(^|\b)(metro|metros|m)(\b|$)/.test(unidadeItem)) return 'metro';
        if (fracaoPadrao === 'quilo' || unidadeExibicao === 'kg') return 'kg';
        if (fracaoPadrao === 'litro' || unidadeExibicao === 'l') return 'litro';
        return 'unidade';
    }

    function obterRotuloMedida(item, quantidade) {
        const medida = normalizarUnidadeMedida(item);
        const qty = Number(quantidade) || 0;

        if (medida === 'par') {
            return { singular: 'par', plural: qty === 1 ? 'par' : 'pares' };
        }
        if (medida === 'litro') {
            return { singular: 'litro', plural: 'litros' };
        }
        if (medida === 'kg') {
            return { singular: 'kg', plural: 'kg' };
        }
        if (medida === 'metro') {
            return { singular: 'metro', plural: 'metros' };
        }
        return {
            singular: 'unidade',
            plural: qty === 1 ? 'unidade' : 'unidades'
        };
    }

    function formatarQuantidadeMedida(valor, rotulo) {
        const numero = Number(valor) || 0;
        const precisaDecimal = Math.abs(numero - Math.round(numero)) > 0.000001;
        const textoNumero = precisaDecimal ? numero.toFixed(2) : String(Math.round(numero));
        const unidade = numero === 1 ? rotulo.singular : rotulo.plural;
        return textoNumero + ' ' + unidade;
    }

    function formatarNumeroSimples(valor) {
        const numero = Number(valor) || 0;
        const precisaDecimal = Math.abs(numero - Math.round(numero)) > 0.000001;
        return precisaDecimal ? numero.toFixed(2) : String(Math.round(numero));
    }

    function obterSaldoEmbalagensDisponiveis(item) {
        return buildRuntimeStockSnapshot(item).packagingAvailableBeforeDraft;
    }

    function podeRetirarEmbalagensFechadas(item) {
        return validateDraftAgainstRuntimeStock(item, { mode: 'package', silent: true }).ok;
    }

    function buildObservationUnitCode(item, unidadeLabel) {
        const explicitUnitCode = getOperationalUnitCode(item);
        if (explicitUnitCode === 'par') return 'PAR';
        if (explicitUnitCode === 'litro') return 'L';
        if (explicitUnitCode === 'kg') return 'KG';
        if (explicitUnitCode === 'metro' || explicitUnitCode === 'cm') return 'METROS';
        if (explicitUnitCode === 'unidade') return 'UNIDADE';

        const medida = normalizarUnidadeMedida(item);
        if (medida === 'par') return 'PAR';
        if (medida === 'litro') return 'L';
        if (medida === 'kg') return 'KG';
        if (medida === 'metro') return 'METROS';
        return String(unidadeLabel || 'unidade').toUpperCase();
    }

    function getUnavailableMessage(item) {
        return String(item?.unavailable_detail || item?.unavailable_reason || 'Item indisponível para retirada.').trim();
    }

    function getUnavailableTitle(item) {
        return String(item?.unavailable_reason || 'Item indisponível').trim() || 'Item indisponível';
    }

    function getCustodyDetailLines(item) {
        const detalhes = Array.isArray(item?.custodia_detalhes) ? item.custodia_detalhes : [];
        if (detalhes.length > 0) {
            return detalhes.map((linha) => String(linha || '').trim()).filter(Boolean);
        }

        const holders = Array.isArray(item?.custodia_ativa) ? item.custodia_ativa : [];
        return holders.map((holder) => {
            const partes = [String(holder?.label || '').trim() || 'Colaborador não identificado'];
            if (holder?.desde_label) {
                partes.push('desde ' + String(holder.desde_label));
            }
            if (holder?.local_servico) {
                partes.push('local: ' + String(holder.local_servico));
            }
            if (holder?.status_label && String(holder.status_label) !== 'em uso') {
                partes.push('situação: ' + String(holder.status_label));
            }
            return partes.join(' — ');
        }).filter(Boolean);
    }

    function showUnavailableItemModal(item) {
        showErrorModal(getUnavailableTitle(item), getUnavailableMessage(item), getCustodyDetailLines(item));
    }

    function showAutocompleteCodigo(itens) {
        if (itens.length === 0) {
            dropdownCodigo.classList.remove('show');
            return;
        }

        // Itens indisponíveis seguem na lista, marcados em vermelho, para o operador
        // entender por que não consegue retirar (estoque zerado, reparo ou ferramenta em uso).
        const listItems = itens.map((item) => (
            item && item.is_available === false
                ? item
                : buildAdjustedBalanceItem(item, buildRuntimeStockSnapshot(item))
        ));
        currentItens = listItems;

        dropdownCodigo.innerHTML = listItems.map((item, index) => {
            const indisponivel = Boolean(item && item.is_available === false);
            const saldoFormatado = indisponivel
                ? (String(item.saldo_disponivel_display || '').trim() || formatarSaldoItem(item))
                : formatarSaldoItem(item);
            const custodyLine = indisponivel ? String(item.custodia_resumo || '').trim() : '';
            return '<div class=\"autocomplete-item' + (indisponivel ? ' is-unavailable' : '') + '\" data-index=\"' + index + '\">' +
                '<div class=\"autocomplete-item-title\">' + (item.descricao || item.codigo) + '</div>' +
                '<div class=\"autocomplete-item-details\">' +
                '<span class=\"autocomplete-item-code\">Código: ' + item.codigo + '</span>' +
                (saldoFormatado ? ' | Saldo: ' + saldoFormatado : '') +
                (item.categoria ? ' | Categoria: ' + item.categoria : '') +
                (item.marca ? ' | Marca: ' + item.marca : '') + '</div>' +
                (indisponivel
                    ? '<div class=\"autocomplete-item-status\"><i class=\"bi bi-exclamation-octagon me-1\"></i>' + escapeHtml(getUnavailableTitle(item)) + ' — não pode ser retirado agora</div>'
                    : '') +
                (custodyLine ? '<div class=\"autocomplete-item-custody\">' + escapeHtml(custodyLine) + '</div>' : '') +
                '</div>';
        }).join('');

        dropdownCodigo.classList.add('show');

        dropdownCodigo.querySelectorAll('.autocomplete-item').forEach(item => {
            item.addEventListener('click', function() {
                const index = parseInt(this.getAttribute('data-index'));
                selectCodigo(currentItens[index]);
            });
        });
    }

    function selectCodigo(item) {
        if (item && item.is_available === false) {
            showUnavailableItemModal(item);
            return;
        }
        inputCodigo.value = item.codigo;
        dropdownCodigo.classList.remove('show');
        loadPreviewForCode(item.codigo);
        inputQuantidade.focus();
    }
    
    // Keyboard navigation para código
    inputCodigo.addEventListener('keydown', function(e) {
        if (e.key && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            scannerState.keyTimes.push(Date.now());
            if (scannerState.keyTimes.length > 24) {
                scannerState.keyTimes = scannerState.keyTimes.slice(-24);
            }
        }
        if (e.key === 'Tab' && normalizeScannerCode(inputCodigo.value)) {
            e.preventDefault();
            registerScannerRead(inputCodigo.value);
            return;
        }
        const items = dropdownCodigo.querySelectorAll('.autocomplete-item');
        const activeItem = dropdownCodigo.querySelector('.autocomplete-item.active');
        let currentIndex = -1;
        
        if (activeItem) {
            currentIndex = Array.from(items).indexOf(activeItem);
        }
        
        if (e.key === 'ArrowDown') {
            e.preventDefault();
            if (currentIndex < items.length - 1) {
                setActiveItem(items, currentIndex + 1);
            }
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            if (currentIndex > 0) {
                setActiveItem(items, currentIndex - 1);
            }
        } else if (e.key === 'Enter' && activeItem) {
            e.preventDefault();
            const index = parseInt(activeItem.getAttribute('data-index'));
            selectCodigo(currentItens[index]);
        } else if (e.key === 'Escape') {
            dropdownCodigo.classList.remove('show');
        }
    });
    
    function setActiveItem(items, index) {
        items.forEach(item => item.classList.remove('active'));
        if (items[index]) {
            items[index].classList.add('active');
            items[index].scrollIntoView({ block: 'nearest' });
        }
    }
    
    // Fechar dropdowns ao clicar fora
    document.addEventListener('click', function(e) {
        if (e.target !== inputUsuario && !dropdownUsuario.contains(e.target)) {
            dropdownUsuario.classList.remove('show');
        }
        if (e.target !== inputCodigo && !dropdownCodigo.contains(e.target)) {
            dropdownCodigo.classList.remove('show');
        }
    });
    
    btnEmbalagens.addEventListener('click', () => {
        if (pendingItem) {
            const validation = validateDraftAgainstRuntimeStock(pendingItem, { mode: 'package' });
            if (!validation.ok) {
                return;
            }
            const nomes = nomesEmbalagem[pendingItem.tipo_embalagem] || { singular: 'embalagem', plural: 'embalagens' };
            pendingItem.em_embalagens = true;
            pendingItem.unidade_fracionada = null;
            pendingItem.quantidade = pendingItem.quantidade_input;
            pendingItem.unidade_label = pendingItem.quantidade_input === 1 ? nomes.singular : nomes.plural;
            pendingItem.quantidade_exibicao = pendingItem.quantidade_input;
            pendingItem.observacao_unit = null;
            adicionarItemFinal(pendingItem);
            modalUnidade.hide();
            pendingItem = null;
            clearCurrentItemInputs();
            inputCodigo.focus();
        }
    });
    
    btnUnidades.addEventListener('click', () => {
        if (pendingItem) {
            const validation = validateDraftAgainstRuntimeStock(pendingItem, { mode: 'base' });
            if (!validation.ok) {
                return;
            }
            const rotuloMedida = obterRotuloMedida(pendingItem, pendingItem.quantidade_input);
            const unidadeBaseSafe = String(pendingItem.quantidade_input === 1 ? rotuloMedida.singular : rotuloMedida.plural);
            pendingItem.em_embalagens = false;
            pendingItem.unidade_fracionada = supportsCommonFractional(pendingItem) ? getDefaultFractionUnitCode(pendingItem) : null;
            pendingItem.quantidade = pendingItem.quantidade_input;
            pendingItem.unidade_label = unidadeBaseSafe;
            pendingItem.quantidade_exibicao = pendingItem.quantidade_input;
            pendingItem.observacao_unit = 'UNIDADE=' + buildObservationUnitCode(pendingItem, unidadeBaseSafe) + ';QTD_ORIGINAL=' + pendingItem.quantidade_input;
            adicionarItemFinal(pendingItem);
            modalUnidade.hide();
            pendingItem = null;
            clearCurrentItemInputs();
            inputCodigo.focus();
        }
    });

    btnCentimetros.addEventListener('click', () => {
        if (pendingItem) {
            const validation = validateDraftAgainstRuntimeStock(pendingItem, { mode: 'cm' });
            if (!validation.ok) {
                return;
            }
            const convertido = pendingItem.quantidade_input / 100;
            pendingItem.em_embalagens = false;
            pendingItem.unidade_fracionada = 'cm';
            pendingItem.quantidade = convertido;
            pendingItem.unidade_label = 'cm';
            pendingItem.quantidade_exibicao = pendingItem.quantidade_input;
            pendingItem.observacao_unit = 'UNIDADE=CM;QTD_ORIGINAL=' + pendingItem.quantidade_input;
            adicionarItemFinal(pendingItem);
            modalUnidade.hide();
            pendingItem = null;
            clearCurrentItemInputs();
            inputCodigo.focus();
        }
    });
    
    // Previne envio ao pressionar Enter no código
    inputCodigo.addEventListener('keypress', function(e) {
        if (e.key === 'Enter') {
            e.preventDefault();
            const activeItem = dropdownCodigo.querySelector('.autocomplete-item.active');
            if (activeItem) {
                return;
            }
            const codigoLido = normalizeScannerCode(inputCodigo.value);
            if (codigoLido) {
                registerScannerRead(codigoLido);
            }
        }
    });
    
    inputQuantidade.addEventListener('input', function() {
        if (supportsCommonFractional(currentPreviewItem)) {
            let normalized = String(this.value || '').replace(',', '.').replace(/[^0-9.]/g, '');
            const firstDotIndex = normalized.indexOf('.');
            if (firstDotIndex >= 0) {
                normalized = normalized.slice(0, firstDotIndex + 1) + normalized.slice(firstDotIndex + 1).replace(/\./g, '');
            }
            this.value = normalized;
        } else {
            this.value = this.value.replace(/[^0-9]/g, '');
            if (this.value === '' || parseInt(this.value, 10) < 1) {
                this.value = '1';
            }
        }
        if (currentPreviewItem) {
            currentPreviewItem.quantidade_input = readQuantidadeInputValue(0);
            renderCurrentPreview(currentPreviewItem, 'preview');
            return;
        }
        scheduleMirrorOperatorHeartbeat();
    });

    inputUsuario.addEventListener('input', function() {
        scheduleMirrorOperatorHeartbeat();
        schedulePersistDraftState();
    });

    inputUsuario.addEventListener('focus', function() {
        scheduleMirrorOperatorHeartbeat();
    });

    inputUsuario.addEventListener('blur', function() {
        syncCurrentGroupContextFromInputs();
        persistDraftState();
        if (currentPreviewItem) {
            currentPreviewItem.usuario = String(inputUsuario.value || '').trim();
            renderCurrentPreview(currentPreviewItem, 'preview');
        }
    });

    inputLocal.addEventListener('input', function() {
        schedulePersistDraftState();
        const groupSynced = syncCurrentGroupContextFromInputs();
        if (currentPreviewItem) {
            currentPreviewItem.local = String(inputLocal.value || '').trim();
            renderCurrentPreview(currentPreviewItem, 'preview');
            return;
        }
        if (groupSynced) {
            scheduleMirrorOperatorHeartbeat();
            return;
        }
        scheduleMirrorOperatorHeartbeat();
    });

    inputLocal.addEventListener('focus', function() {
        scheduleMirrorOperatorHeartbeat();
    });

    inputCodigo.addEventListener('focus', function() {
        scheduleMirrorOperatorHeartbeat();
    });

    inputQuantidade.addEventListener('focus', function() {
        scheduleMirrorOperatorHeartbeat();
    });

    inputCodigo.addEventListener('blur', function() {
        const codigo = String(inputCodigo.value || '').trim();
        if (codigo) {
            loadPreviewForCode(codigo);
        }
    });
    
    btnAdicionar.addEventListener('click', function() {
        adicionarItemDosCampos();
    });

    async function adicionarItemDosCampos(options) {
        const addOptions = options || {};
        const usuario = inputUsuario.value.trim();
        const local = inputLocal.value.trim();
        const codigo = normalizeScannerCode(addOptions.codigo !== undefined ? addOptions.codigo : inputCodigo.value);
        const quantidade = addOptions.quantidade !== undefined ? Number(addOptions.quantidade) : readQuantidadeInputValue(0);
        const fromScanner = addOptions.fromScanner === true;
        
        if (!usuario) {
            alert('Informe o crachá/matrícula');
            inputUsuario.focus();
            return false;
        }
        
        if (!codigo) {
            alert('Informe o código do item');
            inputCodigo.focus();
            return false;
        }
        
        if (!(quantidade > 0)) {
            alert('Quantidade deve ser maior que zero');
            inputQuantidade.focus();
            return false;
        }
        
        // Busca informações do item
        btnAdicionar.disabled = true;
        btnAdicionar.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Buscando...';
        
        try {
            const response = await window.galintFetchWithAuth(
                '/movimentos/item-info/' + encodeURIComponent(codigo),
                undefined,
                'Sua sessão expirou ao consultar o item. Faça login novamente.'
            );
            const data = await response.json();
            
            if (!data.descricao) {
                throw new Error('Item não encontrado');
            }
            if (data.is_available === false) {
                showUnavailableItemModal(data);
                inputCodigo.focus();
                return false;
            }

            const baseDraftValidation = validateDraftAgainstRuntimeStock({
                ...data,
                codigo: codigo,
                quantidade_input: quantidade,
            }, { mode: 'base' });
            if (!baseDraftValidation.ok) {
                inputCodigo.focus();
                return false;
            }
            
            // Verificar se o item usa sistema de embalagens
            const tipoEmbalagemDetectado = inferPackagingType(data);
            const capacidadeEmbalagem = getPackagingCapacity(data);
            const unidadeFracionada = supportsCommonFractional(data) ? getDefaultFractionUnitCode(data) : null;
            if (tipoEmbalagemDetectado && capacidadeEmbalagem > 0) {
                // Tem embalagem - mostrar modal
                pendingItem = {
                    id: ++itemCounter,
                    codigo: codigo,
                    descricao: data.descricao,
                    quantidade: quantidade,
                    quantidade_input: quantidade,
                    usuario: usuario,
                    local: local,
                    grupo_id: data.grupo_id || null,
                    tipo_embalagem: tipoEmbalagemDetectado,
                    unidades_por_embalagem: capacidadeEmbalagem,
                    nome_embalagem: data.nome_embalagem,
                    nome_embalagem_plural: data.nome_embalagem_plural,
                    saldo_embalagens: data.saldo_embalagens,
                    saldo_unidades_soltas: data.saldo_unidades_soltas,
                    unidade: data.unidade,
                    categoria: data.categoria,
                    marca: data.marca,
                    permite_saida_fracionada: data.permite_saida_fracionada,
                    unidade_fracionada: unidadeFracionada,
                    fracao_unidade_padrao: data.fracao_unidade_padrao,
                    unidade_exibicao_total: data.unidade_exibicao_total,
                    devolucao_unidade_codigo: data.devolucao_unidade_codigo,
                    devolucao_unidade_exibicao: data.devolucao_unidade_exibicao,
                    devolucao_unidade_label: data.devolucao_unidade_label,
                    devolucao_unidade_fator_base: data.devolucao_unidade_fator_base,
                    grandeza_referencia: data.grandeza_referencia,
                    litros_por_embalagem: data.litros_por_embalagem,
                    capacidade_embalagem: data.capacidade_embalagem,
                    permite_saida_em_embalagens: data.permite_saida_em_embalagens,
                    em_embalagens: null,
                    saldo: data.saldo,
                    saldo_disponivel: data.saldo_disponivel,
                    saldo_display: data.saldo_display,
                    foto_url: data.foto_url,
                    valor_referencia: data.valor_referencia || null
                };

                currentPreviewItem = { ...pendingItem };
                renderCurrentPreview(currentPreviewItem, 'preview');
                
                mostrarModalUnidade(pendingItem);
                return true;
                
            } else {
                // Não tem embalagem - adiciona direto
                const rotuloMedida = obterRotuloMedida(data, quantidade);
                const unidadeBaseSafe = String(quantidade === 1 ? rotuloMedida.singular : rotuloMedida.plural);
                adicionarItemFinal({
                    id: ++itemCounter,
                    codigo: codigo,
                    descricao: data.descricao,
                    quantidade: quantidade,
                    quantidade_input: quantidade,
                    quantidade_exibicao: quantidade,
                    usuario: usuario,
                    local: local,
                    grupo_id: data.grupo_id || null,
                    em_embalagens: false,
                    unidade_label: unidadeBaseSafe,
                    observacao_unit: 'UNIDADE=' + buildObservationUnitCode(data, unidadeBaseSafe) + ';QTD_ORIGINAL=' + quantidade,
                    categoria: data.categoria,
                    marca: data.marca,
                    unidade: data.unidade,
                    unidade_exibicao_total: data.unidade_exibicao_total,
                    devolucao_unidade_codigo: data.devolucao_unidade_codigo,
                    devolucao_unidade_exibicao: data.devolucao_unidade_exibicao,
                    devolucao_unidade_label: data.devolucao_unidade_label,
                    devolucao_unidade_fator_base: data.devolucao_unidade_fator_base,
                    permite_saida_fracionada: data.permite_saida_fracionada,
                    unidade_fracionada: unidadeFracionada,
                    fracao_unidade_padrao: data.fracao_unidade_padrao,
                    capacidade_embalagem: data.capacidade_embalagem,
                    permite_saida_em_embalagens: data.permite_saida_em_embalagens,
                    saldo: data.saldo,
                    saldo_disponivel: data.saldo_disponivel,
                    saldo_display: data.saldo_display,
                    foto_url: data.foto_url,
                    valor_referencia: data.valor_referencia || null
                });
            }
            
            // Limpa campos
            clearCurrentItemInputs();
            inputCodigo.focus();
            return true;
            
        } catch (error) {
            if (error && error.isAuthRedirect) {
                return false;
            }
            alert(error.message || 'Erro ao buscar item');
            return false;
        } finally {
            btnAdicionar.disabled = false;
            btnAdicionar.innerHTML = '<i class="bi bi-plus-circle me-1"></i>Adicionar Item';
            if (fromScanner) {
                focusScannerField();
            }
        }
    }
    
    function mostrarModalUnidade(item) {
        const nomes = nomesEmbalagem[item.tipo_embalagem] || { singular: 'embalagem', plural: 'embalagens' };
        const totalUnidades = item.quantidade_input * item.unidades_por_embalagem;
        const rotuloMedida = obterRotuloMedida(item, item.quantidade_input);
        const permiteCentimetros = item.tipo_embalagem === 'rolo' && normalizarUnidadeMedida(item) === 'metro';
        const baseValidation = validateDraftAgainstRuntimeStock(item, { mode: 'base', silent: true });
        const packageValidation = validateDraftAgainstRuntimeStock(item, { mode: 'package', silent: true });
        const quantidadePacotesInteira = Math.abs((Number(item.quantidade_input) || 0) - Math.round(Number(item.quantidade_input) || 0)) <= 0.000001;
        const cmValidation = permiteCentimetros
            ? validateDraftAgainstRuntimeStock(item, { mode: 'cm', silent: true })
            : { ok: true };
        const stockSnapshot = buildRuntimeStockSnapshot(item);
        const saldoEmbalagensDisponivel = stockSnapshot.packagingAvailableBeforeDraft;
        const retiradaEmEmbalagensDisponivel = packageValidation.ok && quantidadePacotesInteira;
        const saldoUnidadesSoltas = stockSnapshot.capacity > 0
            ? Math.max(0, stockSnapshot.availableBeforeDraft - (saldoEmbalagensDisponivel * stockSnapshot.capacity))
            : stockSnapshot.availableBeforeDraft;
        const estoqueFechadoTexto = formatarNumeroSimples(saldoEmbalagensDisponivel) + ' ' + (Math.abs(saldoEmbalagensDisponivel - 1) <= 0.000001 ? nomes.singular : nomes.plural);
        const estoqueSoltoTexto = Number.isFinite(saldoUnidadesSoltas) && saldoUnidadesSoltas > 0.000001
            ? formatarQuantidadeMedida(saldoUnidadesSoltas, obterRotuloMedida(item, saldoUnidadesSoltas))
            : null;
        
        modalItemDesc.textContent = item.descricao;
        modalEstoqueFisico.textContent = estoqueSoltoTexto
            ? 'Estoque em embalagens fechadas: ' + estoqueFechadoTexto + '. Estoque na unidade base: ' + estoqueSoltoTexto + '.'
            : 'Estoque em embalagens fechadas: ' + estoqueFechadoTexto + '.';
        modalQtd.textContent = formatarQuantidadeMedida(item.quantidade_input, rotuloMedida);
        modalOpcoesPadrao.style.display = 'grid';
        modalQtdUnit.textContent = formatarNumeroSimples(item.quantidade_input);
        modalUnidadeBase.textContent = item.quantidade_input === 1 ? rotuloMedida.singular : rotuloMedida.plural;
        modalUnidadeDesc.textContent = permiteCentimetros ? '(saída em metros)' : '(quantidade individual)';
        btnCentimetros.style.display = permiteCentimetros ? '' : 'none';
        modalQtdCentimetros.textContent = formatarNumeroSimples(item.quantidade_input);

        btnEmbalagens.disabled = !retiradaEmEmbalagensDisponivel;
        btnEmbalagens.classList.toggle('disabled', !retiradaEmEmbalagensDisponivel);
        if (retiradaEmEmbalagensDisponivel) {
            modalQtdEmb.textContent = formatarNumeroSimples(item.quantidade_input);
            modalNomeEmbPlural.textContent = item.quantidade_input === 1 ? nomes.singular : nomes.plural;
            modalTotalEmb.textContent = '= ' + formatarQuantidadeMedida(totalUnidades, rotuloMedida) + ' no total';
        } else {
            modalQtdEmb.textContent = '';
            modalNomeEmbPlural.textContent = nomes.plural + ' completas indisponíveis';
            modalTotalEmb.textContent = 'Estoque físico fechado disponível: ' + estoqueFechadoTexto + '. Para ' + formatarQuantidadeMedida(item.quantidade_input, rotuloMedida) + ', registre em ' + rotuloMedida.plural + '.';
        }

        btnUnidades.disabled = !baseValidation.ok;
        btnUnidades.classList.toggle('disabled', !baseValidation.ok);
        btnCentimetros.disabled = permiteCentimetros && !cmValidation.ok;
        btnCentimetros.classList.toggle('disabled', btnCentimetros.disabled);
        
        modalUnidade.show();
    }
    
    function findMatchingGroup(usuario, local) {
        const usuarioKey = normalizeAutocompleteText(usuario);
        const localKey = normalizeAutocompleteText(local);
        const exactMatch = groups.find((entry) => {
            return normalizeAutocompleteText(entry.usuario) === usuarioKey
                && normalizeAutocompleteText(entry.local) === localKey;
        }) || null;

        if (exactMatch) {
            return exactMatch;
        }

        return groups.find((entry) => {
            if (normalizeAutocompleteText(entry.usuario) !== usuarioKey) {
                return false;
            }

            const entryLocalKey = normalizeAutocompleteText(entry.local);
            return !localKey || !entryLocalKey;
        }) || null;
    }

    function getQueuedItemDisplayQuantity(item) {
        const quantidadeExibicao = Number(item?.quantidade_exibicao);
        if (Number.isFinite(quantidadeExibicao) && quantidadeExibicao > 0) {
            return quantidadeExibicao;
        }

        const quantidadeInput = Number(item?.quantidade_input);
        if (Number.isFinite(quantidadeInput) && quantidadeInput > 0) {
            return quantidadeInput;
        }

        const quantidade = Number(item?.quantidade);
        return Number.isFinite(quantidade) && quantidade > 0 ? quantidade : 0;
    }

    function extractObservationUnitCode(item) {
        const observacao = String(item?.observacao_unit || '').trim();
        const match = observacao.match(/(?:^|;)UNIDADE=([^;]+)/i);
        if (match && match[1]) {
            return String(match[1]).trim().toUpperCase();
        }

        return buildObservationUnitCode(item, item?.unidade_label);
    }

    function buildQueuedItemMergeKey(item) {
        const codigo = String(item?.codigo || '').trim();
        if (!codigo) {
            return '';
        }

        if (item?.em_embalagens === true) {
            return codigo + '|PACK:' + normalizePackageText(item?.tipo_embalagem || item?.nome_embalagem || item?.unidade_label);
        }

        return codigo + '|UNIT:' + extractObservationUnitCode(item);
    }

    function resolveMergedUnitLabel(item, quantidadeExibicao) {
        if (item?.em_embalagens === true) {
            const nomes = nomesEmbalagem[item.tipo_embalagem] || { singular: 'embalagem', plural: 'embalagens' };
            return quantidadeExibicao === 1 ? nomes.singular : nomes.plural;
        }

        const unitCode = extractObservationUnitCode(item);
        if (unitCode === 'CM') {
            return 'cm';
        }
        if (unitCode === 'L') {
            return quantidadeExibicao === 1 ? 'litro' : 'litros';
        }
        if (unitCode === 'KG') {
            return 'kg';
        }
        if (unitCode === 'METROS') {
            return quantidadeExibicao === 1 ? 'metro' : 'metros';
        }
        return quantidadeExibicao === 1 ? 'unidade' : 'unidades';
    }

    function buildMergedObservationUnit(item, quantidadeExibicao) {
        if (item?.em_embalagens === true) {
            return null;
        }
        return 'UNIDADE=' + extractObservationUnitCode(item) + ';QTD_ORIGINAL=' + formatarNumeroSimples(quantidadeExibicao);
    }

    function showErrorModal(title, message, details) {
        const modalEl = document.getElementById('modalErroSaida');
        const titleEl = document.getElementById('modalErroSaidaTitle');
        const msgEl = document.getElementById('modalErroSaidaMsg');
        const detailsWrap = document.getElementById('modalErroSaidaDetailsWrap');
        const detailsEl = document.getElementById('modalErroSaidaDetails');

        if (!modalEl || !titleEl || !msgEl || !detailsWrap || !detailsEl) {
            window.alert((title || 'Atenção') + '\n\n' + (message || ''));
            return;
        }

        titleEl.textContent = title || 'Atenção';
        msgEl.textContent = message || '';

        const detailLines = Array.isArray(details) ? details.filter(Boolean) : [];
        if (detailLines.length > 0) {
            detailsEl.innerHTML = detailLines.map(detail => '<li>' + escapeHtml(String(detail)) + '</li>').join('');
            detailsWrap.style.display = 'block';
        } else {
            detailsEl.innerHTML = '';
            detailsWrap.style.display = 'none';
        }

        try {
            bootstrap.Modal.getOrCreateInstance(modalEl).show();
        } catch (error) {
            window.alert((title || 'Atenção') + '\n\n' + (message || ''));
        }
    }

    function findMatchingQueuedItem(group, item) {
        if (!group || !Array.isArray(group.itens) || !item) {
            return null;
        }

        const mergeKey = buildQueuedItemMergeKey(item);
        if (!mergeKey) {
            return null;
        }

        return group.itens.find((queuedItem) => buildQueuedItemMergeKey(queuedItem) === mergeKey) || null;
    }

    function mergeQueuedItems(targetItem, incomingItem) {
        const mergedBaseQuantity = (Number(targetItem?.quantidade) || 0) + (Number(incomingItem?.quantidade) || 0);
        const mergedDisplayQuantity = getQueuedItemDisplayQuantity(targetItem) + getQueuedItemDisplayQuantity(incomingItem);

        targetItem.quantidade = mergedBaseQuantity;
        targetItem.quantidade_input = mergedDisplayQuantity;
        targetItem.quantidade_exibicao = mergedDisplayQuantity;
        targetItem.unidade_label = resolveMergedUnitLabel(targetItem, mergedDisplayQuantity);
        targetItem.observacao_unit = buildMergedObservationUnit(targetItem, mergedDisplayQuantity);
        targetItem.usuario = String(incomingItem?.usuario || targetItem?.usuario || '').trim();
        targetItem.local = String(incomingItem?.local || targetItem?.local || '').trim();

        if (!targetItem.foto_url && incomingItem?.foto_url) {
            targetItem.foto_url = incomingItem.foto_url;
        }
        if (!targetItem.categoria && incomingItem?.categoria) {
            targetItem.categoria = incomingItem.categoria;
        }
        if (!targetItem.marca && incomingItem?.marca) {
            targetItem.marca = incomingItem.marca;
        }
        if (incomingItem?.valor_referencia) {
            targetItem.valor_referencia = incomingItem.valor_referencia;
        }
        if (incomingItem?.saldo !== undefined) {
            targetItem.saldo = incomingItem.saldo;
        }
        if (incomingItem?.saldo_disponivel !== undefined) {
            targetItem.saldo_disponivel = incomingItem.saldo_disponivel;
        }
        if (incomingItem?.saldo_display) {
            targetItem.saldo_display = incomingItem.saldo_display;
        }
        if (incomingItem?.devolucao_unidade_codigo) {
            targetItem.devolucao_unidade_codigo = incomingItem.devolucao_unidade_codigo;
        }
        if (incomingItem?.devolucao_unidade_exibicao) {
            targetItem.devolucao_unidade_exibicao = incomingItem.devolucao_unidade_exibicao;
        }
        if (incomingItem?.devolucao_unidade_label) {
            targetItem.devolucao_unidade_label = incomingItem.devolucao_unidade_label;
        }
        if (incomingItem?.devolucao_unidade_fator_base !== undefined) {
            targetItem.devolucao_unidade_fator_base = incomingItem.devolucao_unidade_fator_base;
        }
        if (incomingItem?.unidade_fracionada) {
            targetItem.unidade_fracionada = incomingItem.unidade_fracionada;
        }
        if (incomingItem?.capacidade_embalagem !== undefined) {
            targetItem.capacidade_embalagem = incomingItem.capacidade_embalagem;
        }
        if (incomingItem?.permite_saida_em_embalagens !== undefined) {
            targetItem.permite_saida_em_embalagens = incomingItem.permite_saida_em_embalagens;
        }
        if (incomingItem?.error) {
            targetItem.error = incomingItem.error;
        }

        return targetItem;
    }

    function adicionarItemFinal(item) {
        const usuario = String(item.usuario || '').trim();
        const local = String(item.local || '').trim();
        let group = findMatchingGroup(usuario, local);
        if (!group) {
            group = {
                id: ++groupCounter,
                usuario: usuario,
                local: local,
                itens: []
            };
            groups.push(group);
        }
        const resolvedLocal = local || String(group.local || '').trim();
        if (resolvedLocal && group.local !== resolvedLocal) {
            group.local = resolvedLocal;
        }
        item.usuario = group.usuario;
        item.local = resolvedLocal;
        currentGroupId = group.id;

        // Hora em que o item entrou na lista (08/12/2026): se a saída passar para outro dia, a data aparece.
        // O item que volta depois de falhar no registro mantém a dele.
        if (!item.adicionado_em) {
            item.adicionado_em = new Date().toISOString();
        }

        const matchingItem = findMatchingQueuedItem(group, item);
        if (matchingItem) {
            mergeQueuedItems(matchingItem, item);
            currentPreviewItem = { ...matchingItem };
        } else {
            group.itens.push(item);
            items.push(item);
            currentPreviewItem = { ...item };
        }

        renderCurrentPreview(currentPreviewItem, 'queued');
        hideDraftRestoreBanner();
        renderItems();
    }

    function getCurrentGroup() {
        return groups.find((group) => group.id === currentGroupId) || null;
    }

    function syncCurrentGroupContextFromInputs(options) {
        const group = getCurrentGroup();
        if (!group) {
            return false;
        }

        const usuario = String(inputUsuario.value || group.usuario || '').trim();
        const local = String(inputLocal.value || '').trim();
        const effectiveLocal = local || String(group.local || '').trim();
        let changed = false;

        if (usuario && group.usuario !== usuario) {
            group.usuario = usuario;
            changed = true;
        }
        if (group.local !== effectiveLocal) {
            group.local = effectiveLocal;
            changed = true;
        }

        group.itens.forEach((entry) => {
            entry.usuario = group.usuario;
            entry.local = group.local;
        });

        if (currentPreviewItem) {
            currentPreviewItem.usuario = group.usuario;
            currentPreviewItem.local = group.local;
        }

        if (changed && (!options || options.render !== false)) {
            renderItems();
        }
        return changed;
    }

    // 26/11/2026 (pedido do usuário): nome e matrícula em verde, na cor do botão "Registrar Saída".
    function normalizeGroupLabel(usuario, local) {
        const localLabel = String(local || '').trim();
        const userLabel = '<span class="group-user">' + escapeHtml(usuario) + '</span>';
        return localLabel ? (userLabel + ' <span class="group-meta">• ' + escapeHtml(localLabel) + '</span>') : userLabel;
    }

    // Valor total de cada saída (colaborador + local), em vermelho: soma do valor de cada linha, o mesmo da coluna
    // de valor. Linha sem preço não soma e aparece como "N sem valor".
    function buildGroupTotalHtml(group) {
        let total = 0;
        let semValor = 0;
        (group.itens || []).forEach((item) => {
            const summary = buildItemFinancialSummary(item);
            if (summary && summary.totalValue > 0) {
                total += summary.totalValue;
            } else {
                semValor += 1;
            }
        });
        if (!(total > 0) && !semValor) {
            return '';
        }
        return '<span class="group-total">' + escapeHtml(formatCurrencyBR(total)) + '</span>'
            + (semValor ? '<span class="group-total-missing">' + semValor + ' sem valor</span>' : '');
    }

    function openCollaboratorEditor(groupId) {
        const group = groups.find((entry) => entry.id === groupId);
        if (!group) {
            return;
        }
        groupIdBeingEdited = groupId;
        inputAlterarColaborador.value = '';
        statusAlterarColaborador.textContent = 'Selecione o colaborador para atualizar todos os itens deste grupo.';
        renderCollaboratorChoices('');
        modalAlterarColaborador.show();
        window.setTimeout(() => inputAlterarColaborador.focus(), 150);
    }

    function renderCollaboratorChoices(query) {
        const normalizedQuery = normalizeAutocompleteText(query);
        const choices = usuariosAutocompleteData.filter((func) => {
            const nome = normalizeAutocompleteText(func.nome);
            const matricula = normalizeAutocompleteText(func.matricula);
            return !normalizedQuery || nome.includes(normalizedQuery) || matricula.includes(normalizedQuery);
        }).slice(0, 20);

        resultadosAlterarColaborador.replaceChildren();
        if (!choices.length) {
            const empty = document.createElement('div');
            empty.className = 'alterar-colaborador-vazio';
            empty.textContent = 'Nenhum colaborador encontrado.';
            resultadosAlterarColaborador.appendChild(empty);
            return;
        }

        choices.forEach((func) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'alterar-colaborador-opcao';
            button.setAttribute('role', 'option');
            const name = document.createElement('strong');
            name.textContent = func.nome || 'Colaborador';
            const details = document.createElement('span');
            details.textContent = 'Matrícula: ' + (func.matricula || '-')
                + (func.setor ? ' • ' + func.setor : '')
                + (func.cargo ? ' • ' + func.cargo : '');
            button.append(name, details);
            button.addEventListener('click', () => applyGroupCollaborator(func));
            resultadosAlterarColaborador.appendChild(button);
        });
    }

    function applyGroupCollaborator(func) {
        let group = groups.find((entry) => entry.id === groupIdBeingEdited);
        if (!group || !func || !func.matricula) {
            statusAlterarColaborador.textContent = 'Não foi possível alterar o colaborador. Tente novamente.';
            return;
        }

        group.usuario = func.nome + ' — ' + func.matricula;
        group.itens.forEach((entry) => {
            entry.usuario = group.usuario;
        });

        const duplicateGroup = groups.find((entry) => entry !== group
            && normalizeAutocompleteText(entry.usuario) === normalizeAutocompleteText(group.usuario)
            && normalizeAutocompleteText(entry.local) === normalizeAutocompleteText(group.local));
        if (duplicateGroup) {
            duplicateGroup.itens.push(...group.itens);
            duplicateGroup.itens.forEach((entry) => {
                entry.usuario = duplicateGroup.usuario;
                entry.local = duplicateGroup.local;
            });
            const oldGroupId = group.id;
            groups.splice(groups.indexOf(group), 1);
            if (currentGroupId === oldGroupId) {
                currentGroupId = duplicateGroup.id;
            }
            group = duplicateGroup;
        }

        const previewBelongsToGroup = currentPreviewItem
            && group.itens.some((entry) => entry.id === currentPreviewItem.id);
        if (previewBelongsToGroup) {
            currentPreviewItem.usuario = group.usuario;
        }
        if (currentGroupId === group.id) {
            inputUsuario.value = group.usuario;
        }

        renderItems();
        if (previewBelongsToGroup) {
            renderCurrentPreview(currentPreviewItem, 'queued');
        }
        scheduleMirrorOperatorHeartbeat();
        modalAlterarColaborador.hide();
    }

    inputAlterarColaborador.addEventListener('input', () => {
        renderCollaboratorChoices(inputAlterarColaborador.value);
    });

    inputAlterarColaborador.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter') {
            return;
        }
        const firstChoice = resultadosAlterarColaborador.querySelector('.alterar-colaborador-opcao');
        if (firstChoice) {
            event.preventDefault();
            firstChoice.click();
        }
    });

    function resetCurrentGroupForm(suppressMirrorReset) {
        currentGroupId = null;
        inputUsuario.value = '';
        inputLocal.value = '';
        inputCodigo.value = '';
        inputQuantidade.value = '1';
        syncQuantityFieldMode(null);
        dropdownUsuario.classList.remove('show');
        dropdownCodigo.classList.remove('show');
        currentPreviewItem = null;
        renderCurrentPreview(null, 'idle', suppressMirrorReset !== true);
        inputUsuario.focus();
    }
    
    // Saída que ficou na lista de um dia para o outro (08/12/2026). Pedido do usuário, com o print da lista e
    // "SAÍDA DO DIA ANTERIOR: 07 DE DEZEMBRO DE 2026" escrito no cabeçalho: "quero que coloque datas nas saídas que
    // ficaram aqui de um dia para o outro. assim sabemos que mesmo que ela foi feita no dia anterior, mas não houve uma
    // saída oficial no sistema". Cada item guarda a hora em que entrou na lista (adicionado_em). O que veio de outro
    // dia mostra a data no cabeçalho (a mais antiga), no colaborador e, se o colaborador junta dias diferentes, no item.
    const MESES_POR_EXTENSO = ['JANEIRO', 'FEVEREIRO', 'MARÇO', 'ABRIL', 'MAIO', 'JUNHO', 'JULHO', 'AGOSTO', 'SETEMBRO', 'OUTUBRO', 'NOVEMBRO', 'DEZEMBRO'];
    let diaDaListaDesenhada = null;

    function inicioDoDia(data) {
        return new Date(data.getFullYear(), data.getMonth(), data.getDate()).getTime();
    }

    // Data em que o item entrou na lista, só quando foi antes de hoje.
    function dataDeDiaAnterior(item) {
        const ms = Date.parse(String(item?.adicionado_em || ''));
        if (!Number.isFinite(ms) || ms >= inicioDoDia(new Date())) {
            return null;
        }
        return new Date(ms);
    }

    function maisAntigaDeDiaAnterior(lista) {
        let antiga = null;
        (lista || []).forEach((item) => {
            const data = dataDeDiaAnterior(item);
            if (data && (!antiga || data < antiga)) {
                antiga = data;
            }
        });
        return antiga;
    }

    function formatarDataHoraDaLista(data) {
        const dia = String(data.getDate()).padStart(2, '0');
        const mes = String(data.getMonth() + 1).padStart(2, '0');
        const hora = String(data.getHours()).padStart(2, '0') + ':' + String(data.getMinutes()).padStart(2, '0');
        return dia + '/' + mes + '/' + data.getFullYear() + ' ' + hora;
    }

    function buildDataDaListaHtml(data, classe) {
        if (!data) {
            return '';
        }
        return '<span class="' + classe + '"><i class="bi bi-calendar-event me-1" aria-hidden="true"></i>'
            + escapeHtml(formatarDataHoraDaLista(data)) + '</span>';
    }

    function atualizarAvisoDiaAnterior() {
        diaDaListaDesenhada = inicioDoDia(new Date());
        if (!saidaDiaAnterior) {
            return;
        }
        const antiga = maisAntigaDeDiaAnterior(items);
        if (!antiga) {
            saidaDiaAnterior.hidden = true;
            saidaDiaAnterior.textContent = '';
            return;
        }
        const ontem = new Date();
        ontem.setDate(ontem.getDate() - 1);
        const rotulo = inicioDoDia(antiga) === inicioDoDia(ontem) ? 'SAÍDA DO DIA ANTERIOR: ' : 'SAÍDA PENDENTE DESDE: ';
        saidaDiaAnterior.textContent = rotulo + String(antiga.getDate()).padStart(2, '0') + ' DE '
            + MESES_POR_EXTENSO[antiga.getMonth()] + ' DE ' + antiga.getFullYear();
        saidaDiaAnterior.hidden = false;
    }

    // Lista aberta na virada do dia: a data aparece sem precisar mexer nela.
    window.setInterval(() => {
        if (items.length === 0 || diaDaListaDesenhada === inicioDoDia(new Date())) {
            return;
        }
        if (itemsContainer && itemsContainer.contains(document.activeElement)) {
            return;
        }
        renderItems();
    }, 60000);

    function renderItems() {
        if (items.length === 0) {
            itemsContainer.style.display = 'none';
            emptyState.style.display = 'block';
            btnRegistrar.disabled = true;
            atualizarAvisoDiaAnterior();
            persistDraftState();
            return;
        }
        
        itemsContainer.style.display = 'block';
        emptyState.style.display = 'none';
        btnRegistrar.disabled = false;
        
        const itemText = items.length === 1 ? 'item' : 'itens';
        totalBadge.textContent = items.length + ' ' + itemText;
        atualizarAvisoDiaAnterior();

        const activeGroups = groups.filter(group => Array.isArray(group.itens) && group.itens.length > 0);
        itemsList.innerHTML = activeGroups.map(group => {
            const dataDoGrupo = maisAntigaDeDiaAnterior(group.itens);
            const diasDoGrupo = new Set(group.itens.map((item) => {
                const data = dataDeDiaAnterior(item);
                return data ? inicioDoDia(data) : 'hoje';
            }));
            const grupoComDiasDiferentes = diasDoGrupo.size > 1;
            const groupHeader =
                '<tr class="group-row">' +
                    '<td colspan="5"><div class="group-row-content">' +
                        '<span class="group-row-label">' + normalizeGroupLabel(group.usuario, group.local) + buildGroupTotalHtml(group) + buildDataDaListaHtml(dataDoGrupo, 'group-row-data') + '</span>' +
                        '<button type="button" class="btn-change-group-user" data-group-action="change-user" data-group-id="' + group.id + '" title="Alterar colaborador deste grupo">' +
                            '<i class="bi bi-person-gear me-1"></i>Alterar colaborador' +
                        '</button>' +
                    '</div></td>' +
                '</tr>';
            const groupItems = group.itens.map(item => {
                const rowFlag = buildQueuedItemStockFlag(item);
                return '<tr' + (rowFlag ? ' class="item-row-zerado"' : '') + '>' +
                    '<td><code>' + escapeHtml(item.codigo) + '</code></td>' +
                    '<td>' +
                        '<div class="item-thumb-cell">' +
                            (item.foto_url
                                ? '<img class="item-thumb" src="' + escapeHtml(item.foto_url) + '" alt="' + escapeHtml(item.descricao || item.codigo) + '">'
                                : '<span class="item-thumb-placeholder"><i class="bi bi-image"></i></span>') +
                            '<div><strong>' + escapeHtml(item.descricao) + '</strong>' +
                            '<span class="item-desc-meta">' + escapeHtml(item.categoria || 'Sem categoria') + (item.marca ? ' • ' + escapeHtml(item.marca) : '') + '</span>' +
                            (grupoComDiasDiferentes ? buildDataDaListaHtml(dataDeDiaAnterior(item), 'item-row-data') : '') +
                            buildQueuedItemStockLineHtml(item) +
                            (rowFlag ? '<span class="item-row-flag"><i class="bi bi-exclamation-octagon me-1"></i>' + escapeHtml(rowFlag) + '</span>' : '') +
                            '</div>' +
                        '</div>' +
                    '</td>' +
                    '<td class="text-center">' +
                        '<div class="qty-adjust-wrap">' +
                            '<button type="button" class="btn-qty-adjust" title="Diminuir quantidade" data-item-action="qty" data-item-id="' + item.id + '" data-item-delta="-1"' + (getQueuedItemDisplayQuantity(item) <= 1 ? ' disabled' : '') + '><i class="bi bi-dash"></i></button>' +
                            '<span class="badge-qty">' + (item.quantidade_exibicao || item.quantidade) + (item.unidade_label ? ' ' + item.unidade_label : '') + '</span>' +
                            '<button type="button" class="btn-qty-adjust" title="Aumentar quantidade" data-item-action="qty" data-item-id="' + item.id + '" data-item-delta="1"><i class="bi bi-plus"></i></button>' +
                        '</div>' +
                    '</td>' +
                    '<td class="text-end item-value-cell">' + buildItemValueHtml(item) + '</td>' +
                    '<td class="text-end">' +
                        '<button type="button" class="btn-remove-item" data-item-action="remove" data-item-id="' + item.id + '">' +
                            '<i class="bi bi-trash me-1"></i>Remover' +
                        '</button>' +
                    '</td>' +
                '</tr>';
            }).join('');
            return groupHeader + groupItems;
        }).join('');

        persistDraftState();
    }

    // Quantidade em estoque na linha (30/11/2026). Pedido do usuário, com o desenho da linha: "preciso que nas saídas a
    // quantidade em estoque fique exposta, e clicável para edição direta em um modal; essa opção de edição só será
    // disponível para administradores". O modal é o da contagem física (base.mako, stock-count-modal.js), que grava
    // pelo motor auditado; o servidor também confere a permissão ao gravar.
    const PODE_EDITAR_ESTOQUE = ${'true' if bool(getattr(current_user, 'is_admin', 0)) else 'false'};

    function buildQueuedItemStockLineHtml(item) {
        const saldoTexto = String(formatarSaldoItem(item) || item?.saldo_display || '').trim();
        if (!saldoTexto) {
            return '';
        }
        const texto = 'Quantidade em estoque: ' + escapeHtml(saldoTexto);
        // O script do modal carrega no fim da página (depois desta lista); ele é conferido na hora do clique.
        if (PODE_EDITAR_ESTOQUE) {
            return '<button type="button" class="item-stock-line" data-item-action="stock-edit" data-item-id="' + item.id + '" title="Editar o estoque">' +
                texto + '<i class="bi bi-pencil-square" aria-hidden="true"></i></button>';
        }
        return '<span class="item-stock-line">' + texto + '</span>';
    }

    // Compartilhar a saída no WhatsApp (30/11/2026). Pedido do usuário: "quero que o GALINT web, ao fazermos uma saída
    // de material, tenha a opção de compartilhar as saídas via WhatsApp; ter aquele símbolo de compartilhamento" (no
    // cabeçalho "Itens para Saída"). O texto é o mesmo do app (galint-mobile/src/utils/shareWhatsApp.js), com um bloco
    // por colaborador. Depois de "Registrar Saída", a janela "Saídas registradas" oferece o mesmo compartilhar (abrir o
    // WhatsApp precisa de um clique: depois do registro, o navegador bloquearia a janela aberta sozinha).
    const REGISTRADO_POR = ${tojson(str(getattr(current_user, 'nome', '') or ''))|n};

    // 01/12/2026, pedido do usuário: "quero que a formatação das informações das saídas seja mais organizada; as
    // informações mais importantes, como Colaborador, Local e Material/Ferramenta, fiquem em negrito; preciso que a
    // saída via web tenha a mesma mesclagem das imagens dos itens que saiu; ao ler no WhatsApp, não pode ser cansativo,
    // e sim agradável de se ler". Texto no formato que ele escolheu ("com rótulos"), igual ao do app
    // (galint-mobile/src/utils/shareWhatsApp.js, saidaMessage). As fotos dos itens vão junto:
    // - navegador que entrega arquivos ao WhatsApp (endereço https ou localhost; no celular, o Chrome): fotos e texto
    //   numa mensagem só, como no app;
    // - endereço http da rede (ex.: http://10.0.0.245:5000): o navegador não deixa a página entregar arquivos. O WhatsApp
    //   abre com o texto, e a imagem com as fotos juntas é baixada para anexar (ela também aparece na janela
    //   "Saídas registradas" e pode ser arrastada para a conversa).
    const RECUO_QUANTIDADE = '      ';

    function quantidadeParaMensagem(item) {
        return String((item.quantidade_exibicao || item.quantidade) + (item.unidade_label ? ' ' + item.unidade_label : '')).trim();
    }

    // *texto* do WhatsApp: sem sinais de formatação dentro e sem espaço nas pontas (senão o negrito não pega).
    function negritoWhatsApp(texto) {
        const limpo = String(texto ?? '').replace(/[*_~`]/g, '').replace(/\s+/g, ' ').trim();
        return limpo ? '*' + limpo + '*' : '';
    }

    function dataHoraAgora() {
        const agora = new Date();
        const dois = (numero) => String(numero).padStart(2, '0');
        return dois(agora.getDate()) + '/' + dois(agora.getMonth() + 1) + '/' + agora.getFullYear() +
            ' às ' + dois(agora.getHours()) + ':' + dois(agora.getMinutes());
    }

    function montarMensagemSaida(listaGrupos) {
        const grupos = (listaGrupos || []).filter((grupo) => Array.isArray(grupo.itens) && grupo.itens.length > 0);
        const linhas = ['📤 *SAÍDA DE MATERIAL*'];
        grupos.forEach((grupo) => {
            linhas.push('');
            if (grupo.usuario) {
                linhas.push('👤 Colaborador: ' + negritoWhatsApp(grupo.usuario));
            }
            if (grupo.local) {
                linhas.push('📍 Local: ' + negritoWhatsApp(grupo.local));
            }
            if (grupo.usuario || grupo.local) {
                linhas.push('');
            }
            grupo.itens.forEach((item) => {
                linhas.push('📦 ' + negritoWhatsApp(item.descricao || item.codigo || 'Item'));
                const quantidade = quantidadeParaMensagem(item);
                if (quantidade) {
                    linhas.push(RECUO_QUANTIDADE + quantidade);
                }
            });
        });
        linhas.push('', '🗓️ ' + dataHoraAgora());
        if (REGISTRADO_POR) {
            linhas.push('✍️ Registrado por: ' + REGISTRADO_POR);
        }
        return linhas.join('\n');
    }

    // Fotos dos itens da saída (sem repetir), na ordem da lista.
    function fotosDaSaida(listaGrupos) {
        const fotos = [];
        (listaGrupos || []).forEach((grupo) => (grupo.itens || []).forEach((item) => {
            const foto = String(item?.foto_url || '').trim();
            if (foto && !fotos.includes(foto)) {
                fotos.push(foto);
            }
        }));
        return fotos;
    }

    function carregarImagem(endereco) {
        return new Promise((resolve) => {
            const imagem = new Image();
            imagem.onload = () => resolve(imagem.naturalWidth ? imagem : null);
            imagem.onerror = () => resolve(null);
            imagem.src = endereco;
        });
    }

    // toDataURL (na hora) em vez de toBlob (que espera o navegador ficar ocioso).
    function canvasParaArquivo(canvas, nome) {
        try {
            const base64 = canvas.toDataURL('image/jpeg', 0.88).split(',')[1] || '';
            const binario = atob(base64);
            const bytes = new Uint8Array(binario.length);
            for (let indice = 0; indice < binario.length; indice += 1) {
                bytes[indice] = binario.charCodeAt(indice);
            }
            return bytes.length ? new File([bytes], nome, { type: 'image/jpeg' }) : null;
        } catch (erro) {
            return null; // foto que o navegador não deixa copiar: segue sem ela
        }
    }

    // A foto inteira dentro do quadro, em fundo branco (rótulo da lata sem corte), como o álbum do WhatsApp do app.
    function desenharNoQuadro(contexto, imagem, x, y, largura, altura) {
        contexto.fillStyle = '#ffffff';
        contexto.fillRect(x, y, largura, altura);
        const margem = Math.round(Math.min(largura, altura) * 0.04);
        const escala = Math.min((largura - 2 * margem) / imagem.naturalWidth, (altura - 2 * margem) / imagem.naturalHeight);
        const w = imagem.naturalWidth * escala;
        const h = imagem.naturalHeight * escala;
        contexto.drawImage(imagem, x + (largura - w) / 2, y + (altura - h) / 2, w, h);
    }

    // Cada foto como arquivo JPEG (até 1280 px), para o compartilhar do navegador.
    async function fotosComoArquivos(fotos) {
        const arquivos = [];
        for (let indice = 0; indice < fotos.length; indice += 1) {
            const imagem = await carregarImagem(fotos[indice]);
            if (!imagem) {
                continue;
            }
            const escala = Math.min(1, 1280 / Math.max(imagem.naturalWidth, imagem.naturalHeight));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(1, Math.round(imagem.naturalWidth * escala));
            canvas.height = Math.max(1, Math.round(imagem.naturalHeight * escala));
            desenharNoQuadro(canvas.getContext('2d'), imagem, 0, 0, canvas.width, canvas.height);
            const arquivo = await canvasParaArquivo(canvas, 'saida-' + (indice + 1) + '.jpg');
            if (arquivo) {
                arquivos.push(arquivo);
            }
        }
        return arquivos;
    }

    // As fotos juntas numa imagem só (a "mesclagem"): 1 foto inteira; 2 lado a lado; 3 = uma alta e duas empilhadas;
    // 4 ou mais = grade 2 x 2, com "+N" na última quando passam de 4.
    async function montarColagem(fotos) {
        const imagens = (await Promise.all(fotos.map(carregarImagem))).filter(Boolean);
        if (!imagens.length) {
            return null;
        }
        const LADO = 1080;
        const VAO = 8;
        const meio = (LADO - VAO) / 2;
        let altura = LADO;
        let quadros;
        if (imagens.length === 1) {
            quadros = [[0, 0, LADO, LADO]];
        } else if (imagens.length === 2) {
            altura = 720;
            quadros = [[0, 0, meio, altura], [meio + VAO, 0, meio, altura]];
        } else if (imagens.length === 3) {
            quadros = [[0, 0, meio, LADO], [meio + VAO, 0, meio, meio], [meio + VAO, meio + VAO, meio, meio]];
        } else {
            quadros = [[0, 0, meio, meio], [meio + VAO, 0, meio, meio], [0, meio + VAO, meio, meio], [meio + VAO, meio + VAO, meio, meio]];
        }
        const canvas = document.createElement('canvas');
        canvas.width = LADO;
        canvas.height = altura;
        const contexto = canvas.getContext('2d');
        contexto.fillStyle = '#e9edef';
        contexto.fillRect(0, 0, LADO, altura);
        quadros.forEach((quadro, indice) => desenharNoQuadro(contexto, imagens[indice], quadro[0], quadro[1], quadro[2], quadro[3]));
        if (imagens.length > 4) {
            const [x, y, w, h] = quadros[3];
            contexto.fillStyle = 'rgba(11, 20, 26, 0.55)';
            contexto.fillRect(x, y, w, h);
            contexto.fillStyle = '#ffffff';
            contexto.font = '700 150px system-ui, sans-serif';
            contexto.textAlign = 'center';
            contexto.textBaseline = 'middle';
            contexto.fillText('+' + (imagens.length - 4), x + w / 2, y + h / 2);
        }
        return canvas;
    }

    function arquivoDaColagem(canvas) {
        const carimbo = new Date();
        const dois = (numero) => String(numero).padStart(2, '0');
        const nome = 'saida-' + carimbo.getFullYear() + dois(carimbo.getMonth() + 1) + dois(carimbo.getDate()) + '-' +
            dois(carimbo.getHours()) + dois(carimbo.getMinutes()) + '.jpg';
        return canvas ? canvasParaArquivo(canvas, nome) : null;
    }

    // 02/12/2026 (print do usuário: emojis viraram "�" e o texto veio duas vezes): no computador o WhatsApp abre direto
    // pelo whatsapp://, sem a página do wa.me no meio (é ela que estraga os emojis de 4 bytes e, com o "Continuar para a
    // conversa", põe o texto de novo). No celular segue o wa.me. O texto também fica copiado, para colar se precisar.
    const NO_COMPUTADOR = !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '');

    function copiarTexto(texto) {
        try {
            if (window.isSecureContext && navigator.clipboard?.writeText) {
                navigator.clipboard.writeText(texto).catch(() => null);
                return;
            }
            const campo = document.createElement('textarea');
            campo.value = texto;
            campo.setAttribute('readonly', '');
            campo.style.cssText = 'position:fixed;top:-1000px;opacity:0;';
            document.body.appendChild(campo);
            campo.select();
            document.execCommand('copy');
            campo.remove();
        } catch (erro) {
            // sem cópia: o WhatsApp abre com o texto do mesmo jeito
        }
    }

    function abrirWhatsAppComTexto(texto) {
        const parametro = encodeURIComponent(texto);
        if (!NO_COMPUTADOR) {
            window.open('https://wa.me/?text=' + parametro, '_blank', 'noopener');
            return;
        }
        const link = document.createElement('a');
        link.href = 'whatsapp://send?text=' + parametro;
        link.rel = 'noopener';
        document.body.appendChild(link);
        link.click();
        link.remove();
    }

    function baixarArquivo(arquivo) {
        const endereco = URL.createObjectURL(arquivo);
        const link = document.createElement('a');
        link.href = endereco;
        link.download = arquivo.name;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(endereco), 60000);
    }

    // ---------- Cartão em imagem (02/12/2026) ----------
    // Pedido do usuário: "gerar uma imagem, tipo png ou jpeg e compartilhar ela para o whatsapp ... é gerar uma imagem e
    // não texto"; "coloca até 4 imagem; acima de 4 imagem deixa só o cartão". O GALINT desenha (POST /movimentos/cartao,
    // services/cartao_movimento.py, o mesmo do app) e vai só a imagem. Sem o cartão (servidor ainda sem a rota), segue o
    // texto com as fotos de antes (compartilharComTexto).
    const URL_CARTAO = ${tojson(url_for('movements.cartao_saida') if endpoint_exists('movements.cartao_saida') else '')|n};

    function dadosDoCartao(listaGrupos) {
        const grupos = (listaGrupos || []).filter((grupo) => Array.isArray(grupo.itens) && grupo.itens.length > 0).map((grupo) => ({
            pessoa: grupo.usuario || '',
            local: grupo.local || '',
            itens: grupo.itens.map((item) => ({
                codigo: String(item.codigo || ''),
                descricao: item.descricao || item.codigo || 'Item',
                quantidade: quantidadeParaMensagem(item),
                ferramenta: String(item.categoria || '').toLowerCase().indexOf('ferrament') >= 0,
            })),
        }));
        return { tipo: 'saida', grupos: grupos, quando: dataHoraAgora(), registrado_por: REGISTRADO_POR };
    }

    async function cartaoDaSaida(listaGrupos) {
        if (!URL_CARTAO) {
            return null;
        }
        try {
            const resposta = await fetch(URL_CARTAO, {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(dadosDoCartao(listaGrupos)),
            });
            if (!resposta.ok || !String(resposta.headers.get('Content-Type') || '').startsWith('image/')) {
                return null;
            }
            const agora = new Date();
            const dois = (numero) => String(numero).padStart(2, '0');
            const nome = 'saida-' + agora.getFullYear() + dois(agora.getMonth() + 1) + dois(agora.getDate()) + '-' + dois(agora.getHours()) + dois(agora.getMinutes()) + '.png';
            return new File([await resposta.blob()], nome, { type: 'image/png' });
        } catch (erro) {
            return null;
        }
    }

    // `cartaoPronto`: o cartão já pedido (janela "Saídas registradas"), para mandar na hora do clique.
    async function compartilharSaida(listaGrupos, cartaoPronto) {
        const cartao = cartaoPronto || await cartaoDaSaida(listaGrupos);
        if (!cartao) {
            return compartilharComTexto(listaGrupos);
        }
        if (window.isSecureContext && navigator.share && navigator.canShare && navigator.canShare({ files: [cartao] })) {
            try {
                await navigator.share({ files: [cartao] });
                return;
            } catch (erro) {
                if (erro && erro.name === 'AbortError') {
                    return; // fechou a janela de compartilhar
                }
            }
        }
        // Sem a janela de compartilhar: a imagem fica copiada (Ctrl+V na conversa) e baixada, e o WhatsApp abre.
        try {
            if (window.isSecureContext && navigator.clipboard && window.ClipboardItem) {
                await navigator.clipboard.write([new window.ClipboardItem({ 'image/png': cartao })]);
            }
        } catch (erro) {
            // sem cópia: fica o arquivo baixado
        }
        baixarArquivo(cartao);
        abrirWhatsAppComTexto('');
    }

    // `colagemPronta`: o canvas já montado (janela "Saídas registradas"), para não montar de novo.
    async function compartilharComTexto(listaGrupos, colagemPronta) {
        const texto = montarMensagemSaida(listaGrupos);
        const fotos = fotosDaSaida(listaGrupos);
        copiarTexto(texto);
        const entregaArquivos = Boolean(window.isSecureContext && navigator.share && navigator.canShare);
        if (!fotos.length || !entregaArquivos) {
            // O WhatsApp abre ainda dentro do clique (depois de esperar, o navegador bloquearia a janela).
            abrirWhatsAppComTexto(texto);
            if (fotos.length) {
                const colagem = arquivoDaColagem(colagemPronta || await montarColagem(fotos));
                if (colagem) {
                    baixarArquivo(colagem);
                }
            }
            return;
        }
        try {
            const arquivos = await fotosComoArquivos(fotos);
            if (arquivos.length && navigator.canShare({ files: arquivos, text: texto })) {
                await navigator.share({ files: arquivos, text: texto });
                return;
            }
        } catch (erro) {
            if (erro && erro.name === 'AbortError') {
                return; // fechou a janela de compartilhar
            }
        }
        abrirWhatsAppComTexto(texto);
    }

    document.getElementById('btn-compartilhar-saida')?.addEventListener('click', () => {
        if (items.length) {
            compartilharSaida(groups);
        }
    });

    // Saída registrada: janela com as fotos juntas, "Compartilhar no WhatsApp" e "OK"; ao fechar, a página recarrega
    // limpa (como antes do alerta "Saídas registradas com sucesso").
    function mostrarSaidaRegistrada(gruposRegistrados) {
        const modalElemento = document.getElementById('saidaRegistradaModal');
        const recarregar = () => window.location.reload();
        if (!modalElemento || !window.bootstrap || !window.bootstrap.Modal) {
            if (confirm('✓ Saídas registradas com sucesso.\n\nCompartilhar no WhatsApp?')) {
                compartilharSaida(gruposRegistrados);
            }
            recarregar();
            return;
        }
        const modal = window.bootstrap.Modal.getOrCreateInstance(modalElemento);
        const previa = document.getElementById('saida-registrada-colagem');
        // 02/12/2026: a prévia é o próprio cartão que vai para o WhatsApp.
        let cartao = null;
        const pedidoDoCartao = cartaoDaSaida(gruposRegistrados).then((arquivo) => {
            cartao = arquivo;
            if (arquivo && previa) {
                previa.src = URL.createObjectURL(arquivo);
                previa.classList.remove('d-none');
            }
            return arquivo;
        });
        const botaoWhatsApp = document.getElementById('btn-saida-registrada-whatsapp');
        botaoWhatsApp.onclick = () => {
            botaoWhatsApp.disabled = true;
            // A página recarrega ao fechar: espera o compartilhar (ou o download da imagem) começar antes.
            const enviar = cartao ? compartilharSaida(gruposRegistrados, cartao) : pedidoDoCartao.then((arquivo) => compartilharSaida(gruposRegistrados, arquivo));
            enviar.finally(() => setTimeout(() => modal.hide(), 1500));
        };
        document.getElementById('btn-saida-registrada-ok').onclick = () => modal.hide();
        modalElemento.addEventListener('hidden.bs.modal', recarregar, { once: true });
        modal.show();
    }

    // Estoque editado no modal: a linha (e a conta da saída) passa a usar o saldo novo.
    window.addEventListener('galint:estoque-contado', (event) => {
        const codigo = String(event?.detail?.codigo || '').trim();
        if (codigo && items.some((item) => String(item.codigo || '').trim() === codigo)) {
            refreshRestoredDraftAvailability(codigo);
        }
    });

    function buildQueuedItemStockFlag(item) {
        if (item && item.is_available === false) {
            const motivo = String(item.unavailable_reason || 'Item indisponível para retirada').trim();
            const resumoCustodia = String(item.custodia_resumo || '').trim();
            return resumoCustodia ? motivo + ' — ' + resumoCustodia : motivo;
        }

        const snapshot = buildRuntimeStockSnapshot(item);
        if (snapshot.baseTotal <= STOCK_TOLERANCE) {
            return 'Estoque zerado — confira antes de registrar';
        }
        if (snapshot.availableBeforeDraft <= STOCK_TOLERANCE) {
            return 'Estoque zera com esta saída';
        }
        return '';
    }

    function resolveQuantityAdjustmentMode(item) {
        if (item?.em_embalagens === true) {
            return 'package';
        }
        if (extractObservationUnitCode(item) === 'CM') {
            return 'cm';
        }
        return 'base';
    }

    function applyDisplayQuantityToQueuedItem(item, displayQuantity) {
        const quantity = Math.max(1, Number(displayQuantity) || 1);
        item.quantidade_input = quantity;
        item.quantidade_exibicao = quantity;

        if (extractObservationUnitCode(item) === 'CM') {
            item.quantidade = quantity / 100;
            item.unidade_fracionada = 'cm';
        } else {
            item.quantidade = quantity;
        }

        item.unidade_label = resolveMergedUnitLabel(item, quantity);
        item.observacao_unit = buildMergedObservationUnit(item, quantity);
    }

    window.adjustQueuedItemQuantity = function(id, delta) {
        const item = items.find(entry => entry.id === id);
        if (!item) {
            return;
        }

        const currentQuantity = getQueuedItemDisplayQuantity(item);
        const nextQuantity = Math.max(1, currentQuantity + Number(delta || 0));
        if (Math.abs(nextQuantity - currentQuantity) <= 0.000001) {
            return;
        }

        const draftItem = { ...item };
        applyDisplayQuantityToQueuedItem(draftItem, nextQuantity);
        const validation = validateDraftAgainstRuntimeStock(draftItem, {
            mode: resolveQuantityAdjustmentMode(draftItem),
            excludeItemId: item.id,
        });
        if (!validation.ok) {
            return;
        }

        applyDisplayQuantityToQueuedItem(item, nextQuantity);
        currentPreviewItem = { ...item };
        renderCurrentPreview(currentPreviewItem, 'queued');
        renderItems();
        // A tabela é redesenhada a cada ajuste; devolve o foco ao mesmo botão sem
        // arrastar a página, para o operador continuar clicando em + / - no lugar.
        restoreQuantityButtonFocus(id, delta);
    };

    function restoreQuantityButtonFocus(id, delta) {
        if (!itemsList) {
            return;
        }
        const seletor = '[data-item-action="qty"][data-item-id="' + id + '"][data-item-delta="'
            + (Number(delta) >= 0 ? '1' : '-1') + '"]';
        const botao = itemsList.querySelector(seletor);
        if (botao && !botao.disabled) {
            focusWithoutScroll(botao);
            return;
        }
        focusScannerField();
    }

    itemsList?.addEventListener('click', function(event) {
        const groupButton = event.target instanceof Element ? event.target.closest('[data-group-action="change-user"]') : null;
        if (groupButton && itemsList.contains(groupButton)) {
            event.preventDefault();
            openCollaboratorEditor(Number(groupButton.getAttribute('data-group-id')));
            return;
        }
        const botao = event.target instanceof Element ? event.target.closest('[data-item-action]') : null;
        if (!botao || !itemsList.contains(botao)) {
            return;
        }
        event.preventDefault();
        const id = Number(botao.getAttribute('data-item-id'));
        if (!Number.isFinite(id)) {
            return;
        }
        if (botao.getAttribute('data-item-action') === 'remove') {
            window.removeItem(id);
            return;
        }
        if (botao.getAttribute('data-item-action') === 'stock-edit') {
            const alvo = items.find((item) => item.id === id);
            if (alvo && PODE_EDITAR_ESTOQUE && typeof window.galintTryOpenStockCountModal === 'function') {
                window.galintTryOpenStockCountModal(alvo.codigo, { voltarParaBusca: false });
            }
            return;
        }
        window.adjustQueuedItemQuantity(id, Number(botao.getAttribute('data-item-delta')) || 0);
    });

    window.removeItem = function(id) {
        const index = items.findIndex(item => item.id === id);
        if (index > -1) {
            const [removedItem] = items.splice(index, 1);
            groups.forEach((group) => {
                const itemIndex = group.itens.findIndex(item => item.id === removedItem.id);
                if (itemIndex > -1) {
                    group.itens.splice(itemIndex, 1);
                }
            });
            for (let idx = groups.length - 1; idx >= 0; idx -= 1) {
                if (!groups[idx].itens.length) {
                    if (groups[idx].id === currentGroupId) {
                        currentGroupId = null;
                    }
                    groups.splice(idx, 1);
                }
            }
            currentPreviewItem = items.length ? { ...items[items.length - 1] } : null;
            renderCurrentPreview(currentPreviewItem, currentPreviewItem ? 'queued' : 'idle');
            renderItems();
        }
    };

    btnNovoFuncionario?.addEventListener('click', function() {
        if (items.length === 0 && !inputUsuario.value.trim() && !inputLocal.value.trim()) {
            inputUsuario.focus();
            return;
        }
        resetCurrentGroupForm();
    });
    
    btnRegistrar.addEventListener('click', async function() {
        if (items.length === 0) {
            alert('Adicione pelo menos um item');
            return;
        }
        
        const itemText = items.length === 1 ? 'item' : 'itens';
        if (!confirm('Confirmar registro de saída de ' + items.length + ' ' + itemText + '?')) {
            return;
        }
        
        btnRegistrar.disabled = true;
        btnRegistrar.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Registrando...';
        
        try {
            const failedItems = [];
            let successCount = 0;
            const completedBatchItems = items.map((entry) => ({ ...entry }));
            const completedSnapshot = completedBatchItems.length ? { ...completedBatchItems[completedBatchItems.length - 1] } : null;
            const completedCount = items.length;
            // Para o "Compartilhar no WhatsApp" da janela "Saídas registradas" (a lista é limpa logo abaixo).
            const gruposRegistrados = groups
                .filter((entry) => entry.itens.length > 0)
                .map((entry) => ({ usuario: entry.usuario, local: entry.local, itens: entry.itens.map((item) => ({ ...item })) }));

            for (const group of groups.filter(entry => entry.itens.length > 0)) {
                const payload = {
                    usuario: group.usuario,
                    local_servico: group.local,
                    itens: group.itens.map(item => ({
                        codigo: item.codigo,
                        quantidade: item.quantidade,
                        observacao: item.observacao_unit || null,
                        em_embalagens: item.em_embalagens,
                        unidade_fracionada: item.unidade_fracionada || null,
                        // Linha de grupo (saldo somado das NFs): o servidor reparte a baixa entre os lotes,
                        // do mais antigo primeiro (14/12/2026).
                        grupo_id: item.grupo_id || null
                    }))
                };

                const response = await window.galintFetchWithAuth('/movimentos/saida-multipla', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify(payload)
                }, 'Sua sessão expirou antes de concluir o registro da saída. Faça login novamente.');

                const result = await response.json();
                const resultados = Array.isArray(result && result.resultados) ? result.resultados : [];
                const falhas = resultados.filter(r => !r.success);

                if (response.ok && falhas.length === 0) {
                    successCount += group.itens.length;
                } else if (falhas.length > 0) {
                    const falhasPorCodigo = new Map();
                    falhas.forEach((falha) => {
                        const codigoFalha = String(falha.codigo || '');
                        falhasPorCodigo.set(codigoFalha, String(falha.message || 'Erro ao registrar saída'));
                    });

                    group.itens.forEach((item) => {
                        const detalhe = falhasPorCodigo.get(String(item.codigo));
                        if (detalhe) {
                            failedItems.push({
                                ...item,
                                usuario: group.usuario,
                                local: group.local,
                                error: detalhe
                            });
                        } else {
                            successCount += 1;
                        }
                    });
                } else {
                    const detalheGeral = (result && result.message) || 'Erro ao registrar saída';
                    group.itens.forEach((item) => {
                        failedItems.push({
                            ...item,
                            usuario: group.usuario,
                            local: group.local,
                            error: detalheGeral
                        });
                    }
                    );
                }
            }

            items.length = 0;
            groups.length = 0;

            failedItems.forEach((item) => {
                adicionarItemFinal(item);
            });
            renderItems();

            if (failedItems.length === 0) {
                if (completedSnapshot && successCount > 0) {
                    publishMirrorState(buildMirrorPayload('completed', completedSnapshot, {
                        itemCount: completedCount,
                        batchItems: completedBatchItems,
                        batchTotal: completedCount,
                        batchItemStatus: 'completed',
                    }));
                }
                draftPersistDisabled = true;
                stopDraftAutoSave();
                clearDraftState();
                mostrarSaidaRegistrada(gruposRegistrados);
            } else {
                const erros = failedItems.map(item => item.codigo + ': ' + item.error).join('\n');
                alert('⚠️ Parte das saídas não foi registrada. Os itens com falha permaneceram na lista.\n' + erros);
            }
        } catch (error) {
            if (error && error.isAuthRedirect) {
                return;
            }
            alert('❌ Erro ao registrar saída: ' + error.message);
        } finally {
            btnRegistrar.disabled = (items.length === 0);
            btnRegistrar.innerHTML = '<i class="bi bi-check-circle me-2"></i>Registrar Saída';
        }
    });
    
    // Implementação única em static/js/galint-core.js
    function escapeHtml(text) {
        return window.GalintCore.escapeHtml(text);
    }
    
    renderCurrentPreview(null, 'idle');

    btnDescartarRascunho?.addEventListener('click', function() {
        if (!confirm('Descartar a lista recuperada? Os itens em preparação serão apagados desta tela.')) {
            return;
        }
        discardDraftState();
    });

    // Garante que o que foi digitado sobreviva ao fechamento repentino da aba.
    window.addEventListener('beforeunload', function() {
        persistDraftState();
    });

    window.addEventListener('pagehide', function() {
        persistDraftState();
    });

    restoreDraftState();
    startDraftAutoSave();

    if (window.GalintExpressReturnModal) {
        window.GalintExpressReturnModal.init({
            openButtonId: 'btn-open-express-return',
            modalId: 'modalDevolucaoExpressa',
            authMessageLoad: 'Sua sessão expirou durante a carga da devolução expressa. Faça login novamente.',
            authMessageSubmit: 'Sua sessão expirou antes de concluir a devolução expressa. Faça login novamente.',
            getInitialCollaboratorIdentifier: function() {
                var rawIdentifier = String(inputUsuario.value || '').trim();
                if (!rawIdentifier) {
                    return '';
                }
                if (rawIdentifier.indexOf('—') > -1) {
                    return rawIdentifier.split('—').pop().trim();
                }
                return rawIdentifier;
            },
            buildCollaboratorsUrl: function() {
                return window.GalintExpressReturnModal.buildUrl('${url_for("movements.devolucao_expressa_collaborators_payload")}', {
                    scope: 'padrao'
                });
            },
            buildItemsUrl: function(collaborator) {
                return window.GalintExpressReturnModal.buildUrl('${url_for("movements.devolucao_expressa_payload")}', {
                    scope: 'padrao',
                    usuario: collaborator && collaborator.matricula ? collaborator.matricula : ''
                });
            },
            renderItemButtonContent: function(item) {
                var localTexto = String(item.local_servico || '').trim();
                var atividadeTexto = String(item.atividade_operacional || '').trim();
                return '' +
                    '<div class="express-return-item-title">' + escapeHtml(item.descricao || item.codigo || 'Item') + '</div>' +
                    '<div class="express-return-item-meta">' +
                        '<span class="express-return-item-code">Código: ' + escapeHtml(item.codigo || '') + '</span>' +
                        '<span>Retirado hoje: ' + escapeHtml(item.retirado_hoje_display || '-') + '</span>' +
                        '<span>Pendente: ' + escapeHtml(item.pendente_hoje_display || '-') + '</span>' +
                    '</div>' +
                    '<div class="express-return-item-meta">' +
                        '<span>Última saída: ' + escapeHtml(item.ultima_saida_label || 'N/D') + '</span>' +
                        (localTexto ? '<span>Local: ' + escapeHtml(localTexto) + '</span>' : '') +
                        (atividadeTexto ? '<span>Atividade: ' + escapeHtml(atividadeTexto) + '</span>' : '') +
                    '</div>';
            },
            renderDetail: function(context) {
                var item = context.item;
                var unitOptions = Array.isArray(item.devolucao_unidades_opcoes) ? item.devolucao_unidades_opcoes : [];
                var selectedUnitOption = unitOptions.find(function(option) {
                    return String(option && option.unit_code || '') === String(item.devolucao_unidade_codigo || '');
                }) || unitOptions[0] || {};
                var quantityStep = String(selectedUnitOption.input_step || '0.001');
                var quantityMin = String(selectedUnitOption.input_min || quantityStep);
                return '' +
                    '<div class="express-return-detail-title">' + escapeHtml(item.descricao || item.codigo || 'Item') + '</div>' +
                    '<div class="express-return-detail-subtitle">Código ' + escapeHtml(item.codigo || '') + (item.categoria ? ' • ' + escapeHtml(item.categoria) : '') + (item.marca ? ' • ' + escapeHtml(item.marca) : '') + '</div>' +
                    '<div class="express-return-kpis">' +
                        '<div class="express-return-kpi"><span class="express-return-kpi-label">Retirado hoje</span><span class="express-return-kpi-value">' + escapeHtml(item.retirado_hoje_display || '-') + '</span></div>' +
                        '<div class="express-return-kpi"><span class="express-return-kpi-label">Pendente agora</span><span class="express-return-kpi-value">' + escapeHtml(item.pendente_hoje_display || '-') + '</span></div>' +
                    '</div>' +
                    '<div class="row g-3">' +
                        '<div class="col-md-6">' +
                            '<label class="form-label" for="express-return-quantity">Quantidade a devolver</label>' +
                            '<input class="form-control" type="number" id="express-return-quantity" min="' + escapeHtml(quantityMin) + '" step="' + escapeHtml(quantityStep) + '" value="' + escapeHtml(String(item.pendente_hoje || '')) + '">' +
                        '</div>' +
                        '<div class="col-md-6">' +
                            '<label class="form-label" for="express-return-unit">Unidade</label>' +
                            '<input class="form-control" id="express-return-unit" readonly value="' + escapeHtml(item.devolucao_unidade_exibicao || item.devolucao_unidade_codigo || '') + '">' +
                        '</div>' +
                        '<div class="col-12">' +
                            '<label class="form-label" for="express-return-observation">Observação</label>' +
                            '<input class="form-control" id="express-return-observation" value="Devolução expressa via tela de saída" maxlength="200">' +
                            '<div class="express-return-hint">Se não alterar a quantidade, a devolução vai usar automaticamente todo o pendente mostrado acima.</div>' +
                        '</div>' +
                    '</div>';
            },
            buildSubmitRequest: function(context) {
                var quantityField = context.modalEl.querySelector('#express-return-quantity');
                var observationField = context.modalEl.querySelector('#express-return-observation');
                var quantidade = quantityField ? Number(quantityField.value || 0) : 0;
                var observacao = observationField ? String(observationField.value || '').trim() : '';
                if (!Number.isFinite(quantidade) || quantidade <= 0) {
                    throw new Error('Informe uma quantidade válida para registrar a devolução expressa.');
                }
                return {
                    url: '${url_for("movements.registrar_devolucao_expressa")}',
                    options: {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'Accept': 'application/json'
                        },
                        body: JSON.stringify({
                            usuario: context.collaborator && context.collaborator.matricula ? context.collaborator.matricula : '',
                            codigo: context.item && context.item.codigo ? context.item.codigo : '',
                            quantidade: quantidade,
                            from_unit: context.item && context.item.devolucao_unidade_codigo ? context.item.devolucao_unidade_codigo : '',
                            observacao: observacao || 'Devolução expressa via tela de saída'
                        })
                    }
                };
            },
            messages: {
                initialStatus: 'Abra o painel para carregar os colaboradores com devolução pendente.',
                loadingCollaborators: 'Carregando colaboradores com saídas pendentes...',
                loadingItems: 'Carregando itens do colaborador...',
                selectCollaborator: 'Escolha o colaborador para carregar os itens pendentes.',
                selectCollaboratorFirst: 'Selecione um colaborador acima.',
                selectItem: 'Escolha o item para concluir a devolução expressa.',
                readyToSubmit: 'Revise os dados e confirme a devolução.',
                noCollaborators: 'Nenhum colaborador com saída comum pendente foi encontrado hoje.',
                noItems: 'Nenhum item elegível foi encontrado para este colaborador.',
                emptyDetailTitle: 'Nenhum item selecionado.',
                emptyDetailHint: 'Escolha um item da lista abaixo para liberar a devolução.',
                submitButton: 'Fazer devolução',
                submitBusy: 'Devolvendo...',
                submitSuccess: 'Devolução expressa registrada com sucesso.',
                submitError: 'Falha ao registrar a devolução expressa.'
            }
        });
    }

    // Foco inicial
    inputUsuario.focus();
})();
</script>
</%block>
