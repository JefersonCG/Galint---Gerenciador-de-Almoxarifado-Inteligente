/* Aba "Zerados" dos Documentos Fiscais (17/12/2026, pedido do usuário: os botões Projeção, Zerados e
   Pré-cadastrados saíram dos Itens cadastrados e viraram abas aqui).

   Era um modal dentro da página de Itens (templates/inventory/list.html, 10 mil linhas). Virou página: a lista
   carrega sozinha ao abrir, e o nome do item leva para a edição dele (antes abria o modal de item, que mora
   na outra página). Tudo o mais é o mesmo de 08/12/2026: uma lista só, com as opções do que fazer. */
(() => {
    const pagina = document.getElementById('zeroItemsPage');
    const listEl = document.getElementById('zeroItemsList');
    const statusEl = document.getElementById('zeroItemsStatus');
    const searchEl = document.getElementById('zeroItemsSearch');
    const fixAllEl = document.getElementById('zeroEmbFixAll');
    const badgeEl = document.getElementById('zeroItemsBadge');
    if (!pagina || !listEl) return;

    const CARRINHO = pagina.dataset.carrinho || '/itens/projecao-compras/carrinho/adicionar';
    const EDITAR = pagina.dataset.editar || '/itens/__CODIGO__/editar';

    const escapeHtml = (valor) => String(valor ?? '').replace(/[&<>"']/g, (c) => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
    // 18/12/2026: a foto da linha chamava buildStableStaticPhotoUrl, que ficou em templates/inventory/list.html
    // quando esta lista virou página. O primeiro item com foto derrubava o desenho inteiro: a lista não aparecia
    // e clicar nas opções do topo (CORRIGIR, SALDO A CONFERIR, EDITAR, ZERADOS) parecia não fazer nada. Mora aqui.
    const fotoDoItem = (caminho, versao = '') => {
        const normalizado = String(caminho || '').trim().replace(/^\/+/, '').replace(/^static\//i, '');
        if (!normalizado) return '';
        const marca = String(versao || '').trim();
        return `/static/${normalizado}${marca ? `?v=${encodeURIComponent(marca)}` : ''}`;
    };
    const readJsonResponse = async (resposta) => {
        try { return await resposta.json(); } catch (_) { return {}; }
    };
    // Busca sem acento e sem pontuação, como na página de Itens (de onde esta lista veio).
    const normalize = (valor) => String(valor ?? '')
        .toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
        .replace(/[^a-z0-9\s\-]/g, '').trim();
    const matchesQuery = (item, procurado) => normalize(item.descricao).includes(procurado)
        || normalize(item.codigo).includes(procurado)
        || normalize(item.marca).includes(procurado);
    // 08/12/2026, pedido do usuário: "fazer tudo que está nas abas em um único modal, sem tanta aba pra navegar...
    // só escolhemos as opções do que vamos fazer e fazemos e corrigimos". Uma lista só: cada item aparece uma vez,
    // com todos os problemas (zerado, saída em dobro, embalagem, saldo a conferir) e os botões do que dá para
    // fazer. No topo, as opções (CORRIGIR, SALDO A CONFERIR, EDITAR, ZERADOS) ligam e desligam juntas ("saldo a
    // conferir sumiu": a opção se chamava CONTAR; voltou o nome conhecido). O que foi feito fica
    // na linha com "✓" (antes o CORRIGIR da embalagem recarregava a lista e o item sumia sem dizer o que houve).
    const opcoes = Array.from(pagina.querySelectorAll('[data-zero-opcao]'));
    const state = { data: null, loading: null, contagem: null, caixa: null, sujo: false, ligadas: new Set(opcoes.map((b) => b.dataset.zeroOpcao)), feitos: new Map(), ordem: new Map() };
    const updateBadge = (total) => {
        if (!badgeEl) return;
        badgeEl.textContent = total > 999 ? '999+' : String(total);
        badgeEl.classList.toggle('d-none', !total);
    };

    const fmtDate = (iso) => {
        const parts = String(iso || '').slice(0, 10).split('-');
        return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0].slice(2)}` : '';
    };
    const fmtNum = (value) => Number(value || 0).toLocaleString('pt-BR', { maximumFractionDigits: 3 });

    const load = async () => {
        if (state.data) return state.data;
        if (state.loading) return state.loading;
        statusEl.textContent = 'CARREGANDO...';
        state.loading = (async () => {
            try {
                const response = await fetch('/itens/api/zerados', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
                const payload = await readJsonResponse(response);
                if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Falha ao carregar.');
                state.data = payload;
            } catch (error) {
                state.data = { zerados: [], dobradas: [], pode_corrigir: false, pode_projetar: false, offline: true };
            }
            // Embalagem (07/12/2026): unidade do estoque em desacordo com o cadastro. Sem a rota, fica de fora.
            try {
                const response = await fetch('/itens/api/embalagens-conferir', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
                const payload = await readJsonResponse(response);
                state.data.embalagens = response.ok && payload?.success ? (payload.itens || []) : [];
                state.data.pode_corrigir_unidade = Boolean(payload?.pode_corrigir);
            } catch (error) {
                state.data.embalagens = [];
            }
            // Entrada em caixa (18/12/2026): nota que veio em caixa e entrou como unidade. Sem a rota, fica de fora.
            try {
                const response = await fetch('/itens/api/entrada-em-caixa', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
                const payload = await readJsonResponse(response);
                state.data.caixas = response.ok && payload?.success ? (payload.itens || []) : [];
                state.data.pode_corrigir_caixa = Boolean(payload?.pode_corrigir);
            } catch (error) {
                state.data.caixas = [];
            }
            await loadConferir(state.data);
            statusEl.textContent = '';
            state.loading = null;
            return state.data;
        })();
        return state.loading;
    };

    // Saldo a conferir (08/12/2026): a conta roda no servidor em segundo plano; enquanto não fica pronta
    // ("pronto": false), o CONTAR mostra "..." e pergunta de novo em 4 s. Sem a rota, fica de fora.
    const loadConferir = async (data) => {
        try {
            const response = await fetch('/itens/api/saldo-a-conferir', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
            const payload = await readJsonResponse(response);
            const ok = response.ok && payload?.success;
            data.conferir = ok ? (payload.itens || []) : [];
            data.conferir_calculando = Boolean(ok && payload.pronto === false);
            data.pode_contar = Boolean(payload?.pode_contar);
        } catch (error) {
            data.conferir = [];
            data.conferir_calculando = false;
        }
        if (data.conferir_calculando) {
            setTimeout(async () => {
                if (state.data !== data) return;
                await loadConferir(data);
                render();
            }, 4000);
        }
    };

    // Um registro por item, com os problemas que ainda faltam e o que já foi feito nesta janela.
    const juntar = () => {
        const data = state.data || {};
        const mapa = new Map();
        const pegar = (e) => {
            const codigo = String(e.codigo);
            if (!mapa.has(codigo)) {
                mapa.set(codigo, { codigo, descricao: e.descricao, categoria: e.categoria, marca: e.marca, foto_path: e.foto_path, ultima_edicao_em: e.ultima_edicao_em, zerado: null, dobro: null, embalagem: null, conferir: null, caixas: [] });
            }
            const m = mapa.get(codigo);
            m.foto_path = m.foto_path || e.foto_path;
            m.ultima_edicao_em = m.ultima_edicao_em || e.ultima_edicao_em;
            return m;
        };
        state.feitos.forEach((feito) => { pegar(feito.item); });
        (data.zerados || []).forEach((e) => { const m = pegar(e); m.zerado = e; if (e.dobro) m.dobro = e; });
        (data.dobradas || []).forEach((e) => { const m = pegar(e); if (!m.dobro) m.dobro = e; });
        (data.embalagens || []).forEach((e) => { pegar(e).embalagem = e; });
        (data.caixas || []).forEach((e) => { pegar(e).caixas.push(e); });
        (data.conferir || []).forEach((e, i) => { const m = pegar(e); m.conferir = e; m.ordemConferir = i; });
        mapa.forEach((m) => {
            if (!state.ordem.has(m.codigo)) {
                // embalagem e saída em dobro primeiro (correção rápida), depois a ordem do saldo a conferir, zerados no fim
                const faixa = m.embalagem ? 0 : (m.dobro ? 1 : (m.conferir ? 2 : 3));
                state.ordem.set(m.codigo, faixa * 100000 + (m.conferir ? m.ordemConferir : 99999));
            }
        });
        return Array.from(mapa.values()).sort((a, b) => (state.ordem.get(a.codigo) - state.ordem.get(b.codigo))
            || String(a.descricao || '').localeCompare(String(b.descricao || ''), 'pt-BR'));
    };

    const acoesDo = (m) => {
        const acoes = new Set();
        if (m.dobro || m.embalagem?.acao === 'corrigir' || m.caixas?.length) acoes.add('corrigir');
        if (m.embalagem?.acao === 'editar') acoes.add('editar');
        if (m.conferir || m.embalagem?.acao === 'contar') acoes.add('contar');
        if (m.zerado) acoes.add('zerados');
        return acoes;
    };

    const feito = (m, texto) => {
        const registro = state.feitos.get(m.codigo) || { item: { codigo: m.codigo, descricao: m.descricao, categoria: m.categoria, foto_path: m.foto_path, ultima_edicao_em: m.ultima_edicao_em }, textos: [] };
        registro.textos.push(texto);
        state.feitos.set(m.codigo, registro);
        state.sujo = true;
    };
    const tirar = (chave, codigo) => {
        if (Array.isArray(state.data?.[chave])) state.data[chave] = state.data[chave].filter((e) => String(e.codigo) !== String(codigo));
    };
    const acharItem = (codigo) => juntar().find((m) => m.codigo === String(codigo));

    // CONTAR na própria linha (08/12/2026, pedido do usuário: "abrir no mesmo modal, junto ao item, a opção de
    // colocar os valores contados e aplicar ali mesmo sem fechar o modal"). Mesmas rotas do modal Contagem física
    // (static/js/stock-count-modal.js): lê o item (embalagem e unidade) e grava a contagem.
    const buscaTopo = document.getElementById('topbar-item-search');
    const contagemLookupUrl = buscaTopo?.dataset.stockCountLookupUrl || '/itens/api/conferencia-estoque/item';
    const contagemAjusteUrl = buscaTopo?.dataset.stockCountAdjustUrlTemplate || '/itens/api/conferencia-estoque/item/__CODIGO__/ajuste';
    const contagemAberta = (m) => Boolean(state.contagem) && String(state.contagem.codigo) === String(m.codigo);

    const contagemHtml = (m) => {
        if (!contagemAberta(m)) return '';
        const c = state.contagem;
        if (c.carregando) return '<div class="zero-count"><span class="zero-count-label">CARREGANDO...</span></div>';
        const erro = c.erro ? `<div class="zero-count-erro">${escapeHtml(String(c.erro).toUpperCase())}</div>` : '';
        const item = c.item;
        if (!item) return `<div class="zero-count">${erro}</div>`;
        if (item.pre_cadastro_pendente || item.pode_ajustar === false) {
            const aviso = item.pre_cadastro_pendente ? 'PRÉ-CADASTRO PENDENTE' : 'SEM PERMISSÃO PARA ALTERAR O ESTOQUE';
            return `<div class="zero-count"><span class="zero-count-label">${aviso}</span></div>`;
        }
        const input = item.input || {};
        const passo = input.internal_allow_decimal ? 'any' : '1';
        const unidade = String(input.internal_unit_display || item.unidade || 'un').toUpperCase();
        const campo = (nome, passoCampo) =>
            `<input class="form-control form-control-sm" type="number" min="0" step="${passoCampo}" inputmode="decimal" data-count-field="${nome}" value="${escapeHtml(c[nome] ?? '')}">`;
        const campos = input.supports_packaging
            ? `${campo('pacotes', '1')}<span class="zero-count-label">${escapeHtml(String(input.package_plural || 'embalagens').toUpperCase())} +</span>`
                + `${campo('soltas', passo)}<span class="zero-count-label">${escapeHtml(unidade)}</span>`
                + (input.package_content_display ? `<span class="zero-chip">${escapeHtml(String(input.package_content_display).toUpperCase())}</span>` : '')
            : `${campo('quantidade', passo)}<span class="zero-count-label">${escapeHtml(unidade)}</span>`;
        return `
            <div class="zero-count">
                ${campos}
                <button type="button" class="btn btn-sm btn-primary" data-count-apply${c.salvando ? ' disabled' : ''}>${c.salvando ? 'SALVANDO...' : 'APLICAR'}</button>
                <button type="button" class="btn btn-sm btn-outline-secondary" data-count-cancel>CANCELAR</button>
                ${erro}
            </div>`;
    };

    const abrirContagem = async (codigo) => {
        if (state.contagem && String(state.contagem.codigo) === String(codigo)) {
            state.contagem = null;
            render();
            return;
        }
        const contagem = { codigo: String(codigo), carregando: true };
        state.contagem = contagem;
        state.caixa = null;
        render();
        try {
            const url = new URL(contagemLookupUrl, window.location.origin);
            url.searchParams.set('codigo', codigo);
            const response = await fetch(url.toString(), { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
            const payload = await readJsonResponse(response);
            if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Item não encontrado.');
            contagem.item = payload.item || {};
            contagem.focar = true;
        } catch (error) {
            contagem.erro = error?.message || String(error);
        }
        contagem.carregando = false;
        if (state.contagem === contagem) render();
    };

    const aplicarContagem = async () => {
        const c = state.contagem;
        if (!c?.item || c.salvando || c.item.pre_cadastro_pendente || c.item.pode_ajustar === false) return;
        const input = c.item.input || {};
        const unidade = String(input.internal_unit_display || c.item.unidade || 'un').toUpperCase();
        const texto = (valor) => String(valor ?? '').trim().replace(',', '.');
        const valido = (valor) => valor !== '' && Number.isFinite(Number(valor)) && Number(valor) >= 0;
        let dados;
        let contado;
        if (input.supports_packaging) {
            const pacotes = texto(c.pacotes);
            const soltas = texto(c.soltas);
            if (pacotes === '' && soltas === '') { c.erro = 'Informe a contagem.'; render(); return; }
            const p = pacotes === '' ? '0' : pacotes;
            const u = soltas === '' ? '0' : soltas;
            if (!valido(p) || !valido(u)) { c.erro = 'Quantidade inválida.'; render(); return; }
            dados = { mode: 'packages_plus_internal', package_quantity: p, internal_quantity: u };
            contado = `${fmtNum(p)} ${String(input.package_plural || 'embalagens').toUpperCase()} + ${fmtNum(u)} ${unidade}`;
        } else {
            const q = texto(c.quantidade);
            if (!valido(q)) { c.erro = q === '' ? 'Informe a contagem.' : 'Quantidade inválida.'; render(); return; }
            dados = { mode: 'direct', quantity: q };
            contado = `${fmtNum(q)} ${unidade}`;
        }
        const nome = String(c.item.descricao || c.codigo).toUpperCase();
        if (!confirm(`${nome}\n\nCONTAGEM: ${contado}. APLICAR?`)) return;
        c.salvando = true;
        c.erro = '';
        render();
        try {
            const response = await fetch(contagemAjusteUrl.replace('__CODIGO__', encodeURIComponent(c.item.codigo || c.codigo)), {
                method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                body: JSON.stringify(dados),
            });
            const payload = await readJsonResponse(response);
            if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Não foi possível salvar a contagem.');
            const m = acharItem(c.codigo);
            const antes = String(c.item.saldo_display || '').toUpperCase();
            if (m) feito(m, payload.changed ? `CONTADO: ${antes} → ${contado}` : `CONTADO: JÁ ESTAVA CERTO (${contado})`);
            tirar('conferir', c.codigo);
            if (state.data?.embalagens) state.data.embalagens = state.data.embalagens.filter((e) => !(String(e.codigo) === c.codigo && e.acao === 'contar'));
            state.contagem = null;
            render();
        } catch (error) {
            c.salvando = false;
            c.erro = error?.message || String(error);
            if (state.contagem === c) render();
        }
    };

    // CORRIGIR ENTRADA na própria linha (18/12/2026): diz quantas unidades vêm na caixa e aplica ali, do mesmo
    // jeito que o CONTAR. O número já vem preenchido com o que a conta do preço indicou, e dá para trocar.
    const caixaAberta = (c) => Boolean(state.caixa) && String(state.caixa.linha_id) === String(c.linha_id);

    const caixaHtml = (m) => {
        const achado = (m.caixas || []).find((c) => caixaAberta(c));
        if (!achado) return '';
        const estado = state.caixa;
        const total = (Number(String(estado.por_caixa ?? '').replace(',', '.')) || 0) * Number(achado.quantidade_lancada || 0);
        const erro = estado.erro ? `<div class="zero-count-erro">${escapeHtml(String(estado.erro).toUpperCase())}</div>` : '';
        return `
            <div class="zero-count">
                <input class="form-control form-control-sm" type="number" min="2" step="1" inputmode="numeric" data-caixa-field value="${escapeHtml(estado.por_caixa ?? '')}">
                <span class="zero-count-label" data-caixa-total>POR CAIXA = ${escapeHtml(fmtNum(total))}</span>
                <button type="button" class="btn btn-sm btn-primary" data-caixa-apply${estado.salvando ? ' disabled' : ''}>${estado.salvando ? 'SALVANDO...' : 'APLICAR'}</button>
                <button type="button" class="btn btn-sm btn-outline-secondary" data-caixa-cancel>CANCELAR</button>
                ${erro}
            </div>`;
    };

    const aplicarCaixa = async () => {
        const estado = state.caixa;
        if (!estado || estado.salvando) return;
        const achado = (state.data?.caixas || []).find((c) => String(c.linha_id) === String(estado.linha_id));
        const porCaixa = Number(String(estado.por_caixa ?? '').replace(',', '.'));
        if (!achado || !Number.isFinite(porCaixa) || porCaixa < 2) {
            estado.erro = 'Diga quantas unidades vêm na caixa (2 ou mais).';
            render();
            return;
        }
        const total = porCaixa * Number(achado.quantidade_lancada || 0);
        const nome = String(achado.descricao || achado.codigo).toUpperCase();
        if (!confirm(`${nome}\n\nNF ${achado.documento}: ${fmtNum(achado.quantidade_lancada)} × ${porCaixa} = ${fmtNum(total)}. APLICAR?`)) return;
        estado.salvando = true;
        estado.erro = '';
        render();
        try {
            const response = await fetch(`/itens/api/entrada-em-caixa/${encodeURIComponent(estado.linha_id)}/corrigir`, {
                method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                body: JSON.stringify({ por_caixa: porCaixa }),
            });
            const payload = await readJsonResponse(response);
            if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Não foi possível corrigir a entrada.');
            const m = acharItem(achado.codigo);
            if (m) feito(m, `ENTRADA CORRIGIDA: SALDO ${fmtNum(payload.saldo_antes)} → ${fmtNum(payload.saldo_depois)}`);
            if (state.data?.caixas) state.data.caixas = state.data.caixas.filter((c) => String(c.linha_id) !== String(estado.linha_id));
            state.caixa = null;
            render();
        } catch (error) {
            estado.salvando = false;
            estado.erro = error?.message || String(error);
            render();
        }
    };

    const rowHtml = (m) => {
        const photo = fotoDoItem(m.foto_path, m.ultima_edicao_em || '');
        const chips = [];
        const botoes = [];
        const dados = state.data || {};
        if (m.zerado) {
            const saldoZ = Number(m.zerado.saldo || 0);
            chips.push(`<span class="zero-chip${saldoZ < -1e-9 ? ' zero-chip--dobro' : ''}">${saldoZ < -1e-9 ? 'NEGATIVO' : 'ZERADO'}</span>`);
            (m.zerado.entradas || []).forEach((e) => chips.push(
                `<span class="zero-chip">${escapeHtml(e.nf)}${e.data ? ` · ${escapeHtml(fmtDate(e.data))}` : ''}${e.quantidade ? ` · ${escapeHtml(fmtNum(e.quantidade))}${e.unidade ? ` ${escapeHtml(e.unidade)}` : ''}` : ''}</span>`));
            if (!(m.zerado.entradas || []).length && !dados.offline) chips.push('<span class="zero-chip">SEM ENTRADA</span>');
        }
        if (m.dobro?.dobro) {
            const d = m.dobro.dobro;
            chips.push(`<span class="zero-chip zero-chip--dobro">SAÍDA EM DOBRO · ${escapeHtml(fmtNum(m.dobro.saldo))} → ${escapeHtml(fmtNum(d.saldo_corrigido))} ${escapeHtml(String(d.unidade || '').toUpperCase())}</span>`);
            if (dados.pode_corrigir) botoes.push(`<button type="button" class="btn btn-sm btn-danger" data-zero-fix="${escapeHtml(m.codigo)}">CORRIGIR SAÍDA</button>`);
        }
        if (m.embalagem) {
            const e = m.embalagem;
            const fator = Number(e.fator || 0);
            if (e.embalagem) chips.push(`<span class="zero-chip">${escapeHtml(e.embalagem)}${fator > 0 ? ` ${escapeHtml(fmtNum(fator))}` : ''}</span>`);
            (e.motivos || []).forEach((motivo) => chips.push(`<span class="zero-chip zero-chip--dobro">${escapeHtml(motivo.texto)}</span>`));
            if (e.acao === 'corrigir' && dados.pode_corrigir_unidade) {
                botoes.push(`<button type="button" class="btn btn-sm btn-danger" data-emb-fix="${escapeHtml(m.codigo)}">CORRIGIR UNIDADE</button>`);
            } else if (e.acao === 'editar') {
                botoes.push(`<a class="btn btn-sm btn-outline-primary" href="/itens/${encodeURIComponent(m.codigo)}/editar">EDITAR</a>`);
            }
        }
        // 18/12/2026: nota que veio em caixa e entrou como unidade (o BOCAL mostrava 2 com 32 na prateleira).
        // O chip traz a prova — o preço por unidade daquela nota contra o das outras — para conferir com a NF.
        (m.caixas || []).forEach((c) => {
            const tipo = String(c.tipo_documento || 'nf').toLowerCase() === 'nf' ? 'NF' : String(c.tipo_documento || '').toUpperCase();
            chips.push(`<span class="zero-chip zero-chip--dobro">ENTRADA EM CAIXA · ${escapeHtml(tipo)} ${escapeHtml(String(c.documento || ''))} · `
                + `${escapeHtml(fmtNum(c.quantidade_lancada))} × ${escapeHtml(String(c.por_caixa))} = ${escapeHtml(fmtNum(c.quantidade_corrigida))}</span>`);
            chips.push(`<span class="zero-chip">R$ ${escapeHtml(fmtNum(c.preco_por_unidade))} POR UNIDADE · `
                + `${escapeHtml(String(c.referencia_veio_de || '').toUpperCase())} R$ ${escapeHtml(fmtNum(c.preco_de_referencia))}</span>`);
            if (dados.pode_corrigir_caixa) {
                botoes.push(`<button type="button" class="btn btn-sm btn-danger${caixaAberta(c) ? ' active' : ''}" data-caixa-fix="${escapeHtml(String(c.linha_id))}">CORRIGIR ENTRADA</button>`);
            }
        });
        if (m.conferir) {
            const c = m.conferir;
            chips.push(`<span class="zero-chip zero-chip--dobro">${escapeHtml(c.motivo_texto || '')}</span>`);
            if (c.provavel_texto) chips.push(`<span class="zero-chip">PROVÁVEL ${escapeHtml(String(c.provavel_texto).toUpperCase())}</span>`);
            if (c.ultima_contagem) chips.push(`<span class="zero-chip">CONTADO ${escapeHtml(fmtDate(c.ultima_contagem))}</span>`);
        }
        if ((m.conferir && dados.pode_contar) || m.embalagem?.acao === 'contar') {
            botoes.push(`<button type="button" class="btn btn-sm btn-outline-danger${contagemAberta(m) ? ' active' : ''}" data-conf-count="${escapeHtml(m.codigo)}">CONTAR</button>`);
        }
        if (m.zerado && dados.pode_projetar) {
            botoes.push(m.zerado.na_projecao
                ? '<button type="button" class="btn btn-sm btn-success" disabled>NA PROJEÇÃO ✓</button>'
                : `<button type="button" class="btn btn-sm btn-outline-success" data-zero-cart="${escapeHtml(m.codigo)}">+ PROJEÇÃO</button>`);
        }
        (state.feitos.get(m.codigo)?.textos || []).forEach((texto) => chips.push(`<span class="zero-chip zero-chip--feito">✓ ${escapeHtml(texto)}</span>`));

        let saldoTexto = '';
        let negativo = false;
        if (m.conferir) {
            saldoTexto = String(m.conferir.tela_texto || fmtNum(m.conferir.tela)).toUpperCase();
            negativo = Number(m.conferir.tela || 0) < -1e-9;
        } else if (m.embalagem) {
            const e = m.embalagem;
            const fator = Number(e.fator || 0);
            const saldoE = Number(e.saldo || 0);
            saldoTexto = `${fmtNum(saldoE)} ${e.unidade || ''}${fator > 0 && e.embalagem ? ` = ${fmtNum(saldoE / fator)} ${e.embalagem}` : ''}`;
            negativo = saldoE < -1e-9;
        } else if (m.zerado || m.dobro) {
            const e = m.zerado || m.dobro;
            const saldoZ = Number(e.saldo || 0);
            saldoTexto = saldoZ < -1e-9 || !m.zerado ? fmtNum(saldoZ) : (e.saldo_display || '0');
            negativo = saldoZ < -1e-9;
        }
        const resolvido = !acoesDo(m).size;
        return `
            <div class="zero-row${resolvido ? ' zero-row--feito' : ''}" data-zero-code="${escapeHtml(m.codigo)}">
                ${photo ? `<img class="zero-thumb" src="${escapeHtml(photo)}" alt="" loading="lazy">` : '<div class="zero-thumb zero-thumb--empty"><i class="bi bi-box"></i></div>'}
                <div class="min-w-0">
                    <button type="button" class="zero-name" data-zero-open="${escapeHtml(m.codigo)}">${escapeHtml(String(m.descricao || '').toUpperCase())}</button>
                    <div class="zero-meta">${escapeHtml(m.codigo)} · ${escapeHtml(String(m.categoria || '').toUpperCase())}</div>
                    <div>${chips.join('')}</div>
                </div>
                <div class="zero-actions">
                    ${saldoTexto ? `<span class="zero-saldo${negativo ? ' zero-saldo--neg' : ''}">${escapeHtml(saldoTexto)}</span>` : ''}
                    ${botoes.join('')}
                </div>
                ${contagemHtml(m)}
                ${caixaHtml(m)}
            </div>`;
    };

    // Por que a lista está vazia: a busca não achou nada, as opções do topo estão desligadas, ou não há mais
    // nada a resolver. Sem isso, clicar nas opções com a busca sem resultado parecia não fazer nada.
    const vazioHtml = (total, termo) => {
        if (termo) {
            return `<div class="text-muted small py-3">NENHUM ITEM COM "${escapeHtml(String(searchEl?.value || '').trim().toUpperCase())}"`
                + `${total ? ` ENTRE OS ${total} DESTA LISTA` : ''}. `
                + '<button type="button" class="btn btn-sm btn-link p-0 align-baseline" data-zero-limpar>LIMPAR BUSCA</button></div>';
        }
        if (total && state.ligadas.size < opcoes.length) {
            return `<div class="text-muted small py-3">NENHUM DOS ${total} ITENS ESTÁ NAS OPÇÕES LIGADAS.</div>`;
        }
        return '<div class="text-muted small py-3">NENHUM ITEM.</div>';
    };

    const render = () => {
        const data = state.data || {};
        const todos = juntar();
        const contagem = { corrigir: 0, contar: 0, editar: 0, zerados: 0 };
        todos.forEach((m) => acoesDo(m).forEach((a) => { contagem[a] += 1; }));
        opcoes.forEach((botao) => {
            const chave = botao.dataset.zeroOpcao;
            botao.classList.toggle('active', state.ligadas.has(chave));
            const count = botao.querySelector('[data-zero-count]');
            if (count) count.textContent = chave === 'contar' && data.conferir_calculando ? `${contagem.contar} ...` : contagem[chave];
        });
        updateBadge((data.zerados || []).length);
        if (fixAllEl) {
            const corrigiveis = state.ligadas.has('corrigir') && data.pode_corrigir_unidade ? (data.embalagens || []).filter((e) => e.acao === 'corrigir').length : 0;
            fixAllEl.classList.toggle('d-none', corrigiveis < 2);
            fixAllEl.querySelector('span').textContent = corrigiveis;
        }
        const term = normalize(searchEl?.value || '');
        const rows = todos.filter((m) => {
            if (term && !matchesQuery(m, term)) return false;
            const acoes = acoesDo(m);
            if (!acoes.size) return state.feitos.has(m.codigo);
            return Array.from(acoes).some((a) => state.ligadas.has(a));
        });
        // 17/12/2026, print do usuário (busca "ÔNIBUS", que não é item nenhum do sistema): a lista ficava vazia
        // e clicar nas opções do topo "não fazia nada" — o aviso era um "NENHUM ITEM." mudo. Agora ele diz o
        // motivo e a linha de cima mostra quantos itens estão na tela, então todo clique tem resposta.
        listEl.innerHTML = rows.length ? rows.map(rowHtml).join('') : vazioHtml(todos.length, term);
        if (!data.conferir_calculando) {
            statusEl.textContent = todos.length ? `${rows.length} DE ${todos.length}` : '';
        }
        listEl.querySelectorAll('img.zero-thumb').forEach((img) => img.addEventListener('error', () => {
            img.replaceWith(Object.assign(document.createElement('div'), { className: 'zero-thumb zero-thumb--empty', innerHTML: '<i class="bi bi-box"></i>' }));
        }));
        if (state.contagem?.focar) {
            const linha = Array.from(listEl.querySelectorAll('[data-zero-code]')).find((el) => el.dataset.zeroCode === state.contagem.codigo);
            const primeiro = linha?.querySelector('[data-count-field]');
            if (primeiro) {
                state.contagem.focar = false;
                primeiro.focus();
            }
        }
        if (state.caixa?.focar) {
            const campo = listEl.querySelector('[data-caixa-field]');
            if (campo) {
                state.caixa.focar = false;
                campo.focus();
                campo.select();
            }
        }
    };

    // CORRIGIR UNIDADES (era o CORRIGIR TODOS da aba EMBALAGEM, 07/12/2026: "corrija todos").
    fixAllEl?.addEventListener('click', async () => {
        const lista = (state.data?.embalagens || []).filter((e) => e.acao === 'corrigir');
        if (!lista.length || !confirm(`${lista.map((e) => `${e.descricao}: ${fmtNum(e.saldo)} ${e.unidade}`).join('\n')}\n\nCORRIGIR A UNIDADE DE ${lista.length} ITENS? O SALDO NÃO MUDA.`)) return;
        fixAllEl.disabled = true;
        try {
            const response = await fetch('/itens/api/embalagens-conferir/corrigir-todos', {
                method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' },
            });
            const payload = await readJsonResponse(response);
            if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Falha ao corrigir.');
            (payload.corrigidos || []).forEach((corrigido) => {
                const m = acharItem(corrigido.codigo);
                const antes = (state.data?.embalagens || []).find((e) => String(e.codigo) === String(corrigido.codigo));
                if (m) feito(m, `ESTOQUE EM ${String(corrigido.unidade || '').toUpperCase()}${antes ? ` (${fmtNum(antes.saldo)} ${String(corrigido.unidade || '').toUpperCase()})` : ''}`);
                tirar('embalagens', corrigido.codigo);
            });
            statusEl.textContent = '';
            render();
        } catch (error) {
            statusEl.textContent = String(error?.message || error).toUpperCase();
        } finally {
            fixAllEl.disabled = false;
        }
    });

    listEl.addEventListener('click', async (event) => {
        const limpar = event.target.closest('[data-zero-limpar]');
        if (limpar) {
            if (searchEl) searchEl.value = '';
            render();
            searchEl?.focus();
            return;
        }
        const open = event.target.closest('[data-zero-open]');
        if (open) {
            window.location.href = EDITAR.replace('__CODIGO__', encodeURIComponent(String(open.dataset.zeroOpen)));
            return;
        }
        const cart = event.target.closest('[data-zero-cart]');
        if (cart) {
            cart.disabled = true;
            try {
                const response = await fetch(CARRINHO, {
                    method: 'POST', credentials: 'same-origin', cache: 'no-store',
                    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                    body: JSON.stringify({ codigo: cart.dataset.zeroCart }),
                });
                const payload = await readJsonResponse(response);
                if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Falha ao enviar para a projeção.');
                (state.data?.zerados || []).filter((e) => String(e.codigo) === String(cart.dataset.zeroCart)).forEach((e) => { e.na_projecao = true; });
                render();
            } catch (error) {
                cart.disabled = false;
                statusEl.textContent = String(error?.message || error).toUpperCase();
            }
            return;
        }
        const contar = event.target.closest('[data-conf-count]');
        if (contar) {
            abrirContagem(contar.dataset.confCount);
            return;
        }
        if (event.target.closest('[data-count-apply]')) {
            aplicarContagem();
            return;
        }
        if (event.target.closest('[data-count-cancel]')) {
            state.contagem = null;
            render();
            return;
        }
        const caixaFix = event.target.closest('[data-caixa-fix]');
        if (caixaFix) {
            const linhaId = caixaFix.dataset.caixaFix;
            if (state.caixa && String(state.caixa.linha_id) === String(linhaId)) {
                state.caixa = null;
            } else {
                const achado = (state.data?.caixas || []).find((c) => String(c.linha_id) === String(linhaId));
                state.caixa = { linha_id: linhaId, por_caixa: achado?.por_caixa ?? '', focar: true };
                state.contagem = null;
            }
            render();
            return;
        }
        if (event.target.closest('[data-caixa-cancel]')) {
            state.caixa = null;
            render();
            return;
        }
        if (event.target.closest('[data-caixa-apply]')) {
            aplicarCaixa();
            return;
        }
        const embFix = event.target.closest('[data-emb-fix]');
        if (embFix) {
            const entry = (state.data?.embalagens || []).find((e) => String(e.codigo) === String(embFix.dataset.embFix));
            if (!entry || !confirm(`${entry.descricao}\n\n${fmtNum(entry.saldo)} UNIDADE → ${fmtNum(entry.saldo)} ${entry.unidade}. O SALDO NÃO MUDA. CORRIGIR?`)) return;
            embFix.disabled = true;
            try {
                const response = await fetch(`/itens/api/${encodeURIComponent(embFix.dataset.embFix)}/corrigir-unidade-base`, {
                    method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' },
                });
                const payload = await readJsonResponse(response);
                if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Falha ao corrigir.');
                const m = acharItem(entry.codigo);
                const unidade = String(payload.unidade || entry.unidade || '').toUpperCase();
                if (m) feito(m, `ESTOQUE EM ${unidade} (${fmtNum(entry.saldo)} ${unidade})`);
                tirar('embalagens', entry.codigo);
                render();
            } catch (error) {
                embFix.disabled = false;
                statusEl.textContent = String(error?.message || error).toUpperCase();
            }
            return;
        }
        const fix = event.target.closest('[data-zero-fix]');
        if (fix) {
            const m = acharItem(fix.dataset.zeroFix);
            const entry = m?.dobro;
            if (!entry?.dobro) return;
            const quando = (entry.dobro.saidas || []).map((s) => `${fmtDate(s.data)}: ${fmtNum(s.quantidade)}${s.local ? ` (${s.local})` : ''}`).join('\n');
            if (!confirm(`${entry.descricao}\n\nSaídas contadas duas vezes:\n${quando}\n\nSaldo ${fmtNum(entry.saldo)} → ${fmtNum(entry.dobro.saldo_corrigido)}. Corrigir?`)) return;
            fix.disabled = true;
            try {
                const response = await fetch(`/itens/api/${encodeURIComponent(fix.dataset.zeroFix)}/corrigir-saida-dobrada`, {
                    method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' },
                });
                const payload = await readJsonResponse(response);
                if (!response.ok || !payload?.success) throw new Error(payload?.message || 'Falha ao corrigir.');
                feito(m, `SAÍDA CORRIGIDA: SALDO ${fmtNum(payload.saldo_antes)} → ${fmtNum(payload.saldo_depois)}`);
                tirar('dobradas', m.codigo);
                (state.data?.zerados || []).forEach((e) => {
                    if (String(e.codigo) !== m.codigo) return;
                    e.dobro = null;
                    e.saldo = Number(payload.saldo_depois || 0);
                    e.saldo_display = fmtNum(e.saldo);
                });
                if (Number(payload.saldo_depois || 0) > 1e-9) tirar('zerados', m.codigo);
                render();
            } catch (error) {
                fix.disabled = false;
                statusEl.textContent = String(error?.message || error).toUpperCase();
            }
        }
    });

    listEl.addEventListener('input', (event) => {
        const campo = event.target.closest('[data-count-field]');
        if (campo && state.contagem) state.contagem[campo.dataset.countField] = campo.value;
        const campoCaixa = event.target.closest('[data-caixa-field]');
        if (campoCaixa && state.caixa) {
            // o total ao lado muda enquanto se digita; desenhar a lista de novo tiraria o foco do campo
            state.caixa.por_caixa = campoCaixa.value;
            const achado = (state.data?.caixas || []).find((c) => String(c.linha_id) === String(state.caixa.linha_id));
            const rotulo = campoCaixa.parentElement?.querySelector('[data-caixa-total]');
            if (rotulo && achado) {
                const total = (Number(String(campoCaixa.value).replace(',', '.')) || 0) * Number(achado.quantidade_lancada || 0);
                rotulo.textContent = `POR CAIXA = ${fmtNum(total)}`;
            }
        }
    });
    listEl.addEventListener('keydown', (event) => {
        if (event.target.closest('[data-caixa-field]')) {
            if (event.key === 'Enter') {
                event.preventDefault();
                aplicarCaixa();
            } else if (event.key === 'Escape') {
                event.preventDefault();
                event.stopPropagation();
                state.caixa = null;
                render();
            }
            return;
        }
        if (!event.target.closest('[data-count-field]')) return;
        if (event.key === 'Enter') {
            event.preventDefault();
            aplicarContagem();
        } else if (event.key === 'Escape') {
            // Esc fecha só a contagem da linha, não o modal
            event.preventDefault();
            event.stopPropagation();
            state.contagem = null;
            render();
        }
    });

    // Opções do que fazer: liga e desliga; sem nenhuma ligada, voltam todas.
    opcoes.forEach((botao) => botao.addEventListener('click', () => {
        const chave = botao.dataset.zeroOpcao;
        if (state.ligadas.has(chave)) state.ligadas.delete(chave); else state.ligadas.add(chave);
        if (!state.ligadas.size) opcoes.forEach((b) => state.ligadas.add(b.dataset.zeroOpcao));
        state.contagem = null;
        state.caixa = null;
        render();
    }));
    searchEl?.addEventListener('input', render);
    // A página carrega sozinha (antes era abrir o modal que disparava a carga).
    (async () => {
        const busca = new URLSearchParams(window.location.search).get('busca') || '';
        if (busca && searchEl) searchEl.value = busca;
        await load();
        render();
    })();

    // Contagem feita pelo modal de contagem física: a lista volta do servidor.
    window.addEventListener('galint:estoque-contado', async () => {
        state.data = null;
        state.feitos.clear();
        state.ordem.clear();
        await load();
        render();
    });
})();
