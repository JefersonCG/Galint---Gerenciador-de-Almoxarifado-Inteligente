/* Aba "Pré-cadastrados" dos Documentos Fiscais (17/12/2026, pedido do usuário: os botões Projeção, Zerados e
   Pré-cadastrados saíram dos Itens cadastrados e viraram abas aqui).

   Era um modal dentro da página de Itens (templates/inventory/list.html, 10 mil linhas). Virou página: o que
   abria ao clicar no botão agora carrega sozinho, e os textos de instrução saíram (verbosidade zero).
   Dados: /itens/api/pre-cadastrados. Finalizar leva à edição do item; "Salvar direto" grava sem abrir nada. */
(function () {
    const pagina = document.getElementById('pre-cadastrados');
    if (!pagina) return;

    const API = pagina.dataset.api || '/itens/api/pre-cadastrados';
    const numeroEl = document.getElementById('pre-registered-nf-number');
    const buscarEl = document.getElementById('pre-registered-search-btn');
    const statusEl = document.getElementById('pre-registered-status');
    const resultadosEl = document.getElementById('pre-registered-results');
    const resumoEl = document.getElementById('pre-registered-doc-summary');
    const finalizarEl = document.getElementById('pre-registered-finish-btn');
    const salvarEl = document.getElementById('pre-registered-save-direct-btn');
    const contadorEl = document.getElementById('pre-registered-count');

    let escolhido = null;

    const escapeHtml = (valor) => String(valor ?? '').replace(/[&<>"']/g, (c) => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));

    const brl = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
    const formatBrl = (valor) => {
        const num = Number(valor);
        return (!Number.isFinite(num) || num <= 0) ? '—' : brl.format(num);
    };

    const lerJson = async (resposta) => {
        try { return await resposta.json(); } catch (_) { return {}; }
    };

    const setStatus = (mensagem, tom = 'muted') => {
        if (!statusEl) return;
        const classe = tom === 'danger' ? 'text-danger' : tom === 'success' ? 'text-success' : 'text-muted';
        statusEl.className = `form-text mt-3 ${classe}`;
        statusEl.textContent = mensagem || '';
    };

    const limparEscolha = () => {
        escolhido = null;
        if (finalizarEl) finalizarEl.disabled = true;
        if (salvarEl) salvarEl.disabled = true;
    };

    const atualizarContador = (documentos, itens = 0) => {
        if (!contadorEl) return;
        const docs = Number(documentos || 0);
        contadorEl.textContent = String(docs);
        contadorEl.classList.toggle('d-none', docs <= 0);
        contadorEl.title = Number(itens) > 0 ? `${itens} ITEM(NS) EM ${docs} DOCUMENTO(S)` : '';
    };

    const documentosDe = (payload) => {
        if (Array.isArray(payload?.documents)) return payload.documents;
        if (payload?.found && Array.isArray(payload?.items)) return [payload];
        return [];
    };

    const desenharResumo = (payload) => {
        if (!resumoEl) return;
        const documentos = documentosDe(payload);
        if (!payload || !documentos.length) {
            resumoEl.classList.add('d-none');
            resumoEl.innerHTML = '';
            return;
        }
        const totalDocs = Number(payload?.total_documents || documentos.length || 0);
        const totalItens = Number(payload?.total_items
            || documentos.reduce((soma, doc) => soma + ((doc.items || []).length), 0));
        resumoEl.innerHTML = `<div class="fw-semibold">${totalDocs} DOCUMENTO(S) · ${totalItens} ITEM(NS)</div>`;
        resumoEl.classList.remove('d-none');
    };

    const desenhar = (payload, opcoes = {}) => {
        if (!resultadosEl) return;
        limparEscolha();
        resultadosEl.innerHTML = '';
        const documentos = documentosDe(payload);
        if (!documentos.length) {
            setStatus(opcoes.filtro ? 'NENHUM DOCUMENTO COM ESSE NÚMERO.' : 'NADA PENDENTE.',
                      opcoes.filtro ? 'danger' : 'muted');
            desenharResumo(null);
            if (!opcoes.filtro) atualizarContador(0, 0);
            return;
        }
        desenharResumo(payload);
        const totalItens = documentos.reduce((soma, doc) => soma + ((doc.items || []).length), 0);
        if (!opcoes.filtro) {
            atualizarContador(payload?.total_documents || documentos.length, payload?.total_items || totalItens);
        }
        if (!totalItens) {
            setStatus('ESTE DOCUMENTO JÁ ESTÁ TODO FINALIZADO.', 'muted');
            return;
        }
        setStatus('', 'muted');

        documentos.forEach((doc, indice) => {
            const secao = document.createElement('section');
            secao.className = 'pre-registered-document';
            const fornecedor = doc.fornecedor_nome ? escapeHtml(doc.fornecedor_nome) : 'SEM FORNECEDOR';
            const tipo = escapeHtml(doc.tipo_documento_label || doc.tipo_documento || 'DOCUMENTO');
            const emissao = doc.data_emissao ? new Date(`${doc.data_emissao}T00:00:00`).toLocaleDateString('pt-BR') : '—';
            const recebimento = doc.data_recebimento ? new Date(`${doc.data_recebimento}T00:00:00`).toLocaleDateString('pt-BR') : '—';
            const idItens = `pre-registered-document-items-${indice}`;
            const aberto = documentos.length === 1 || Boolean(opcoes.filtro);
            secao.innerHTML = `
                <button type="button" class="pre-registered-document-toggle" aria-expanded="${aberto}" aria-controls="${idItens}">
                    <div class="pre-registered-document-head">
                        <div class="pre-registered-document-head-main">
                            <div class="fw-semibold">${tipo} ${escapeHtml(doc.numero_documento || 'SEM NÚMERO')}</div>
                            <div class="small text-muted">${fornecedor}</div>
                            <div class="small text-muted">${emissao} · ${recebimento}</div>
                        </div>
                        <div class="pre-registered-document-head-side">
                            <span class="pre-registered-document-count">${escapeHtml(String(doc.items_count || (doc.items || []).length || 0))}</span>
                            <i class="bi bi-chevron-down pre-registered-document-chevron" aria-hidden="true"></i>
                        </div>
                    </div>
                </button>
                <div class="pre-registered-document-body" id="${idItens}" ${aberto ? '' : 'hidden'}>
                    <div class="pre-registered-document-items"></div>
                </div>
            `;
            secao.classList.toggle('is-expanded', aberto);
            const gatilho = secao.querySelector('.pre-registered-document-toggle');
            const corpo = secao.querySelector('.pre-registered-document-body');
            const caixaItens = secao.querySelector('.pre-registered-document-items');
            gatilho?.addEventListener('click', () => {
                const estavaAberto = gatilho.getAttribute('aria-expanded') === 'true';
                gatilho.setAttribute('aria-expanded', estavaAberto ? 'false' : 'true');
                secao.classList.toggle('is-expanded', !estavaAberto);
                if (corpo) corpo.hidden = estavaAberto;
            });

            (doc.items || []).forEach((entrada) => {
                const cartao = document.createElement('button');
                cartao.type = 'button';
                cartao.className = 'pre-registered-card text-start';
                cartao.innerHTML = `
                    <div class="pre-registered-card-head">
                        <div>
                            <div class="pre-registered-card-title">${escapeHtml(entrada.descricao || 'ITEM SEM DESCRIÇÃO')}</div>
                            <div class="small text-muted">${escapeHtml(entrada.codigo || '—')} · ${escapeHtml(entrada.categoria || 'SEM CATEGORIA')}${entrada.marca ? ` · ${escapeHtml(entrada.marca)}` : ''}</div>
                        </div>
                        <span class="badge text-bg-warning">PENDENTE</span>
                    </div>
                    <div class="pre-registered-card-meta">
                        <div class="pre-registered-meta-box">
                            <span class="pre-registered-meta-label">EM ESTOQUE</span>
                            <span class="pre-registered-meta-value pre-registered-meta-value--stock">${escapeHtml(entrada.saldo_display || String(entrada.saldo ?? '0'))}</span>
                        </div>
                        <div class="pre-registered-meta-box">
                            <span class="pre-registered-meta-label">VAI ENTRAR</span>
                            <span class="pre-registered-meta-value pre-registered-meta-value--incoming">${escapeHtml(entrada.quantidade_documento_display || String(entrada.quantidade_documento ?? '0'))}</span>
                            ${entrada.conversao_display ? `<div class="small text-muted mt-1">${escapeHtml(entrada.conversao_display)}</div>` : ''}
                        </div>
                        <div class="pre-registered-meta-box">
                            <span class="pre-registered-meta-label">UNITÁRIO</span>
                            <span class="pre-registered-meta-value">${escapeHtml(formatBrl(entrada.valor_unitario))}</span>
                        </div>
                        <div class="pre-registered-meta-box">
                            <span class="pre-registered-meta-label">TOTAL</span>
                            <span class="pre-registered-meta-value">${escapeHtml(formatBrl(entrada.valor_total))}</span>
                        </div>
                    </div>
                `;
                cartao.addEventListener('click', () => {
                    document.querySelectorAll('.pre-registered-card').forEach((el) => el.classList.remove('is-selected'));
                    cartao.classList.add('is-selected');
                    escolhido = entrada;
                    if (finalizarEl) finalizarEl.disabled = !entrada.edit_url;
                    if (salvarEl) salvarEl.disabled = !entrada.codigo;
                });
                caixaItens.appendChild(cartao);
            });

            resultadosEl.appendChild(secao);
        });
    };

    const buscar = async () => {
        const numero = String(numeroEl?.value || '').trim();
        if (buscarEl) {
            buscarEl.disabled = true;
            buscarEl.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>';
        }
        try {
            const endereco = numero ? `${API}?numero=${encodeURIComponent(numero)}` : API;
            const resposta = await fetch(endereco, {
                headers: { 'Accept': 'application/json' },
                credentials: 'same-origin',
                cache: 'no-store',
            });
            const payload = await lerJson(resposta);
            if (!resposta.ok || payload.success === false) {
                throw new Error(payload.message || `Erro ${resposta.status}`);
            }
            desenhar(payload, { filtro: numero });
        } catch (erro) {
            desenharResumo(null);
            limparEscolha();
            if (resultadosEl) resultadosEl.innerHTML = '';
            setStatus(String(erro?.message || erro || 'NÃO FOI POSSÍVEL CONSULTAR AGORA.'), 'danger');
        } finally {
            if (buscarEl) {
                buscarEl.disabled = false;
                buscarEl.innerHTML = '<i class="bi bi-arrow-clockwise"></i>';
            }
        }
    };

    buscarEl?.addEventListener('click', buscar);
    numeroEl?.addEventListener('keydown', (evento) => {
        if (evento.key !== 'Enter') return;
        evento.preventDefault();
        buscar();
    });

    salvarEl?.addEventListener('click', async () => {
        const codigo = String(escolhido?.codigo || '').trim();
        if (!codigo) return;
        const antes = salvarEl.innerHTML;
        salvarEl.disabled = true;
        if (finalizarEl) finalizarEl.disabled = true;
        salvarEl.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>SALVANDO';
        try {
            const resposta = await fetch(`${API}/${encodeURIComponent(codigo)}/finalizar`, {
                method: 'POST',
                headers: { 'Accept': 'application/json' },
                credentials: 'same-origin',
                cache: 'no-store',
            });
            const payload = await lerJson(resposta);
            if (!resposta.ok || !payload?.success) {
                throw new Error(payload?.message || 'FALHA AO SALVAR.');
            }
            const contadores = payload?.counters || {};
            atualizarContador(contadores.documents || 0, contadores.items || 0);
            setStatus(payload.message || 'CADASTRO SALVO.', payload.errors ? 'danger' : 'success');
            await buscar();
        } catch (erro) {
            setStatus(String(erro?.message || erro || 'FALHA AO SALVAR.'), 'danger');
            salvarEl.disabled = false;
            if (finalizarEl) finalizarEl.disabled = !escolhido?.edit_url;
        } finally {
            salvarEl.innerHTML = antes;
        }
    });

    finalizarEl?.addEventListener('click', () => {
        if (!escolhido?.edit_url) return;
        window.location.href = escolhido.edit_url;
    });

    buscar();
}());
