/* Retirada assistida: painel ao vivo do site (22/12/2026). Regras em services/retirada_assistida.py.
 *
 * Pedido do usuário: "quando começarmos a realizar a retirada ou devolução a tela do web escurecer abrir um modal quase
 * que sem bordas mostrando o que estou retirando o nome do colaborador e tudo, como é via web, os valores dos materiais
 * ... coloque os valores de cada material retirado nas imagens". Carregado em toda página (base.mako e base.html), só na
 * janela de cima (os quadros da tela de saídas não abrem outro painel). Pergunta ao servidor a cada segundo se a versão
 * mudou; com a aba escondida, para de perguntar e volta ao reaparecer.
 *
 * O site mexe na lista (− / + / tirar) e registra (só administrador, a rota /movimentos/saida-multipla é dele). Quem
 * registra primeiro trava o outro lado; o que não saiu fica na lista com o motivo. O X fecha o painel até o app mudar
 * algo de novo.
 */
(function () {
    'use strict';

    if (window.top !== window.self) return;
    const cfg = window.galintAssistidaConfig;
    if (!cfg || !window.fetch) return;

    const AUTOR = 'site-' + Math.random().toString(36).slice(2, 10);
    const INTERVALO = 1000;
    const TAMANHOS = [250, 225, 200, 180, 160, 142, 126, 112, 100, 88, 78, 68];
    const PLURAIS = {
        unidade: 'unidades', un: 'un', und: 'und', metro: 'metros', m: 'm', litro: 'litros', l: 'l', rolo: 'rolos',
        pacote: 'pacotes', caixa: 'caixas', saco: 'sacos', balde: 'baldes', lata: 'latas', 'galão': 'galões',
        galao: 'galoes', kg: 'kg', quilo: 'quilos', 'peça': 'peças', peca: 'pecas', par: 'pares', bombona: 'bombonas',
        frasco: 'frascos', tubo: 'tubos', barra: 'barras', folha: 'folhas', cm: 'cm', jogo: 'jogos', kit: 'kits',
    };

    let versao = 0;
    let dados = null;
    let timer = null;
    let parado = false;
    let fechadoNaVersao = -1;
    let enviando = false;
    let pendente = null;
    let registrando = false;
    let avisoTimer = null;
    let el = null;

    // ---------- números e textos ----------
    const moeda = (valor) => (Number(valor) || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
    const numero = (valor) => (Number(valor) || 0).toLocaleString('pt-BR', { maximumFractionDigits: 3 });
    const chaveLocal = (texto) => String(texto || '').trim().split(/\s+/).join(' ').toUpperCase();
    function rotulo(unidade, quantidade) {
        const texto = String(unidade || 'unidade').trim().toLowerCase() || 'unidade';
        if (Math.abs(Number(quantidade)) === 1) return texto.toUpperCase();
        return (PLURAIS[texto] || (/[aeiou]$/.test(texto) ? texto + 's' : texto + 'es')).toUpperCase();
    }
    function iniciais(nome) {
        return String(nome || '?').trim().split(/\s+/).slice(0, 2).map((parte) => parte.charAt(0)).join('').toUpperCase();
    }
    const emEmbalagem = (linha) => linha.modo === 'embalagem' && Number(linha.fator) > 0;
    function base(linha) {
        if (linha.quantidade_base != null && linha.quantidade_base !== '') return Number(linha.quantidade_base) || 0;
        const quantidade = Number(linha.quantidade) || 0;
        return emEmbalagem(linha) ? quantidade * Number(linha.fator) : quantidade;
    }
    function quantidadeTexto(linha) {
        const quantidade = Number(linha.quantidade) || 0;
        if (emEmbalagem(linha)) return numero(quantidade) + ' ' + rotulo(linha.embalagem, quantidade);
        const total = base(linha);
        return numero(total) + ' ' + rotulo(linha.unidade, total);
    }
    function infoDo(codigo) {
        return (dados && dados.itens && dados.itens[String(codigo || '').trim()]) || {};
    }
    function valorDa(linha) {
        const info = infoDo(linha.codigo);
        return info.preco ? base(linha) * Number(info.preco) : 0;
    }

    // ---------- servidor ----------
    // `limiteMs` só na consulta: uma resposta presa (PC sem memória, 22/12/2026) parava a consulta e o painel ficava
    // congelado. Gravar e registrar não têm limite: cortar no meio não desfaz o que o servidor já gravou.
    async function pedir(url, corpo, limiteMs) {
        const opcoes = {
            method: corpo === undefined ? 'GET' : 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
        };
        if (corpo !== undefined) {
            opcoes.headers['Content-Type'] = 'application/json';
            opcoes.body = JSON.stringify(corpo);
        }
        let corte = null;
        if (limiteMs && window.AbortController) {
            const controle = new AbortController();
            opcoes.signal = controle.signal;
            corte = setTimeout(function () { controle.abort(); }, limiteMs);
        }
        let resposta;
        try {
            resposta = await fetch(url, opcoes);
        } finally {
            clearTimeout(corte);
        }
        let json = null;
        try {
            json = await resposta.json();
        } catch (erro) {
            json = null;
        }
        return { status: resposta.status, ok: resposta.ok, json: json };
    }

    function agendar(ms) {
        clearTimeout(timer);
        if (!parado && !document.hidden) timer = setTimeout(consultar, ms);
    }

    async function consultar() {
        let espera = INTERVALO;
        try {
            const resposta = await pedir(cfg.estado + '?desde=' + versao, undefined, 12000);
            if (resposta.status === 401 || resposta.status === 403) {
                parado = true;  // sessão terminou: a página mostra a entrada por conta própria
                return;
            }
            if (!resposta.ok || !resposta.json) {
                espera = 5000;
            } else if (resposta.json.mudou !== false) {
                receber(resposta.json);
            }
        } catch (erro) {
            espera = 3000;
        }
        agendar(espera);
    }

    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) agendar(50);
    });

    function receber(novo) {
        if (!novo || typeof novo.versao !== 'number') return;
        const antes = dados;
        versao = novo.versao;
        dados = novo;
        if (!novo.ativa) {
            if (antes && antes.ativa) {
                const doApp = novo.motivo === 'registrada' && novo.origem === 'app';
                const devolucao = Boolean(antes.estado && antes.estado.tipo === 'devolucao');
                encerrar(doApp ? (devolucao ? 'DEVOLUÇÃO REGISTRADA NO APP' : 'SAÍDA REGISTRADA NO APP') : '');
            }
            return;
        }
        if (novo.autor !== AUTOR && novo.origem === 'app' && novo.versao > fechadoNaVersao) fechadoNaVersao = -1;
        if (fechadoNaVersao >= 0) return;
        desenhar();
    }

    // ---------- painel ----------
    function montar() {
        if (el) return el;
        const fundo = document.createElement('div');
        fundo.className = 'ra-fundo';
        fundo.hidden = true;
        fundo.setAttribute('role', 'dialog');
        fundo.setAttribute('aria-modal', 'true');
        fundo.setAttribute('aria-label', 'Retirada assistida');
        fundo.innerHTML =
            '<div class="ra-painel">' +
            '  <header class="ra-topo">' +
            '    <div class="ra-avatar"></div>' +
            '    <div class="ra-quem"><div class="ra-nome"></div>' +
            '      <div class="ra-linha2"><span class="ra-setor"></span><span class="ra-local"></span></div></div>' +
            '    <span class="ra-vivo"><span class="ra-ponto"></span>AO VIVO · APP</span>' +
            '    <span class="ra-tipo">RETIRADA</span>' +
            '    <button class="ra-fechar" type="button" aria-label="Fechar">✕</button>' +
            '  </header>' +
            '  <section class="ra-corpo"></section>' +
            '  <footer class="ra-rodape">' +
            '    <span class="ra-contagem"></span><span class="ra-ferr" hidden></span><span class="ra-espaco"></span>' +
            '    <span class="ra-rotulo">TOTAL EM MATERIAIS</span><span class="ra-soma"></span>' +
            '    <button class="ra-registrar" type="button">REGISTRAR SAÍDA</button>' +
            '  </footer>' +
            '  <div class="ra-aviso" hidden><span></span></div>' +
            '</div>';
        document.body.appendChild(fundo);
        el = {
            fundo: fundo,
            painel: fundo.querySelector('.ra-painel'),
            avatar: fundo.querySelector('.ra-avatar'),
            nome: fundo.querySelector('.ra-nome'),
            setor: fundo.querySelector('.ra-setor'),
            local: fundo.querySelector('.ra-local'),
            tipo: fundo.querySelector('.ra-tipo'),
            corpo: fundo.querySelector('.ra-corpo'),
            contagem: fundo.querySelector('.ra-contagem'),
            ferr: fundo.querySelector('.ra-ferr'),
            rotulo: fundo.querySelector('.ra-rotulo'),
            soma: fundo.querySelector('.ra-soma'),
            registrar: fundo.querySelector('.ra-registrar'),
            aviso: fundo.querySelector('.ra-aviso'),
        };
        fundo.querySelector('.ra-fechar').addEventListener('click', fechar);
        el.registrar.addEventListener('click', registrar);
        el.corpo.addEventListener('click', aoClicarNoCorpo);
        document.addEventListener('keydown', function (evento) {
            if (evento.key === 'Escape' && !el.fundo.hidden) fechar();
        });
        window.addEventListener('resize', function () {
            if (!el.fundo.hidden) ajustar();
        });
        return el;
    }

    function fechar() {
        fechadoNaVersao = versao;
        if (el) el.fundo.hidden = true;
        document.documentElement.style.removeProperty('overflow');
    }

    function rosto(alvo, pessoa, nome) {
        const url = pessoa && pessoa.rosto_url;
        alvo.style.backgroundImage = url ? 'url("' + url.replace(/"/g, '%22') + '")' : '';
        alvo.textContent = url ? '' : iniciais(nome);
    }

    function pessoaDe(matricula) {
        return (dados && dados.pessoas && dados.pessoas[String(matricula || '').trim()]) || null;
    }

    function hojeNo(local, extra) {
        const chave = chaveLocal(local);
        const jaRegistrado = Number((dados && dados.hoje && dados.hoje[chave]) || 0);
        return jaRegistrado + (extra || 0);
    }

    // As seções da lista: uma por colaborador + local (igual à fila do app). O item que o app está digitando entra na
    // seção de quem retira agora (ou numa seção nova).
    function secoes() {
        const estado = dados.estado || {};
        const atual = estado.atual || {};
        const retirante = atual.retirante || {};
        const lista = (estado.grupos || []).map((grupo) => ({
            id: String(grupo.id || (grupo.matricula + '::' + chaveLocal(grupo.local))),
            matricula: grupo.matricula,
            nome: grupo.nome,
            local: grupo.local,
            linhas: (grupo.itens || []).map((linha, indice) => ({ linha: linha, indice: indice, grupoId: grupo.id })),
        }));
        const digitando = estado.digitando;
        if (digitando && digitando.codigo) {
            const id = String(retirante.matricula || '') + '::' + chaveLocal(atual.local);
            let secao = lista.find((item) => item.id === id);
            if (!secao) {
                secao = { id: id, matricula: retirante.matricula, nome: retirante.nome, local: atual.local, linhas: [] };
                lista.push(secao);
            }
            secao.linhas.push({ linha: digitando, digitando: true });
        }
        // 22/12/2026 ("quando mudo de colaborador o outro sai. era para entrar os 2 colaboradores"): quem retira agora
        // e ainda não tem item ganha a própria seção. Sem ela, o nome do novo ia para o alto e os itens do anterior
        // ficavam embaixo sem faixa, como se fossem do novo.
        const matricula = String(retirante.matricula || '').trim();
        if (matricula && !lista.some((secao) => String(secao.matricula || '').trim() === matricula)) {
            lista.push({ id: matricula + '::' + chaveLocal(atual.local), matricula: retirante.matricula, nome: retirante.nome, local: atual.local, linhas: [] });
        }
        return lista;
    }

    function cartao(entrada, podeMexer) {
        const linha = entrada.linha;
        const info = infoDo(linha.codigo);
        const ferramenta = Boolean(info.ferramenta);
        const card = document.createElement('article');
        card.className = 'ra-card' + (entrada.digitando ? ' ra-digitando' : '') + (ferramenta ? ' ra-ferramenta' : '') +
            (linha.erro ? ' ra-com-erro' : '');
        const tag = entrada.digitando ? '<span class="ra-tag ra-tag-digitando">DIGITANDO</span>'
            : (ferramenta ? '<span class="ra-tag ra-tag-ferramenta">FERRAMENTA</span>' : '');
        const foto = info.foto_url || '';
        const total = base(linha);
        let conta = '';
        if (emEmbalagem(linha)) conta = '= ' + numero(total) + ' ' + rotulo(linha.unidade, total);
        else if (info.preco) conta = numero(total) + ' × ' + moeda(info.preco);
        card.innerHTML = tag +
            '<div class="ra-foto' + (foto ? '' : ' ra-sem-foto') + '">' + (foto ? '' : '▦') +
            (info.preco ? '<div class="ra-valor"><span class="ra-total"></span><span class="ra-conta"></span></div>' : '') +
            '</div>' +
            '<div class="ra-info"><span class="ra-desc"></span><span class="ra-qtd"></span></div>' +
            (linha.erro ? '<div class="ra-erro"></div>' : '');
        if (foto) card.querySelector('.ra-foto').style.backgroundImage = 'url("' + foto.replace(/"/g, '%22') + '")';
        if (info.preco) {
            card.querySelector('.ra-total').textContent = moeda(valorDa(linha));
            card.querySelector('.ra-conta').textContent = conta;
        }
        card.querySelector('.ra-desc').textContent = String(info.descricao || linha.descricao || linha.codigo || '').toUpperCase();
        card.querySelector('.ra-qtd').textContent = quantidadeTexto(linha);
        if (linha.erro) card.querySelector('.ra-erro').textContent = String(linha.erro).toUpperCase();
        if (podeMexer && !entrada.digitando) {
            const acoes = document.createElement('div');
            acoes.className = 'ra-acoes';
            acoes.innerHTML =
                '<button type="button" data-acao="menos" aria-label="Menos">−</button>' +
                '<button type="button" data-acao="mais" aria-label="Mais">+</button>' +
                '<button type="button" class="ra-tirar" data-acao="tirar" aria-label="Tirar da lista">✕</button>';
            acoes.dataset.grupo = String(entrada.grupoId);
            acoes.dataset.indice = String(entrada.indice);
            card.appendChild(acoes);
        }
        return card;
    }

    function desenhar() {
        const partes = montar();
        const estado = dados.estado || {};
        const devolucao = estado.tipo === 'devolucao';
        const lista = secoes();
        const atual = estado.atual || {};
        const retirante = atual.retirante || {};
        const principal = lista.find((secao) => String(secao.matricula || '') === String(retirante.matricula || '')) || lista[0] || {};
        const matricula = retirante.matricula || principal.matricula;
        const pessoa = pessoaDe(matricula);
        const nome = (pessoa && pessoa.nome) || retirante.nome || principal.nome || '';
        const localAtual = atual.local || principal.local || '';
        const trava = dados.trava;
        const podeMexer = !devolucao && !trava && !registrando;

        // Gasto de cada local: o que já foi registrado hoje + o que está nesta lista (o que vai ser).
        const materiaisPorLocal = {};
        let totalMateriais = 0;
        let totalFerramentas = 0;
        let quantasFerramentas = 0;
        let quantos = 0;
        lista.forEach((secao) => secao.linhas.forEach((entrada) => {
            quantos += 1;
            const valor = valorDa(entrada.linha);
            if (infoDo(entrada.linha.codigo).ferramenta) {
                totalFerramentas += valor;
                quantasFerramentas += 1;
            } else {
                totalMateriais += valor;
                const chave = chaveLocal(secao.local);
                materiaisPorLocal[chave] = (materiaisPorLocal[chave] || 0) + valor;
            }
        }));

        rosto(partes.avatar, pessoa, nome);
        partes.nome.textContent = String(nome || '—').toUpperCase();
        partes.setor.textContent = (pessoa && pessoa.setor) || '';
        if (localAtual) {
            partes.local.hidden = false;
            partes.local.innerHTML = '📍 <span></span>' + (devolucao ? '' : ' · HOJE <b></b>');
            partes.local.querySelector('span').textContent = chaveLocal(localAtual);
            if (!devolucao) partes.local.querySelector('b').textContent = moeda(hojeNo(localAtual, materiaisPorLocal[chaveLocal(localAtual)]));
        } else {
            partes.local.hidden = true;
        }
        partes.tipo.textContent = devolucao ? 'DEVOLUÇÃO' : 'RETIRADA';
        partes.tipo.classList.toggle('ra-devolucao', devolucao);

        partes.corpo.innerHTML = '';
        const comFaixas = lista.length > 1;
        lista.forEach((secao) => {
            const bloco = document.createElement('div');
            bloco.className = 'ra-secao';
            if (comFaixas) {
                const pessoaSecao = pessoaDe(secao.matricula);
                const nomeSecao = (pessoaSecao && pessoaSecao.nome) || secao.nome || '';
                const subtotal = secao.linhas.reduce((soma, entrada) => soma + valorDa(entrada.linha), 0);
                const faixa = document.createElement('div');
                faixa.className = 'ra-faixa';
                faixa.innerHTML = '<div class="ra-mini"></div><div><div class="ra-fnome"></div><div class="ra-fsetor"></div></div>' +
                    '<span class="ra-local">📍 <span></span>' + (devolucao ? '' : ' · HOJE <b></b>') + '</span><span class="ra-fsub"></span>';
                rosto(faixa.querySelector('.ra-mini'), pessoaSecao, nomeSecao);
                faixa.querySelector('.ra-fnome').textContent = String(nomeSecao).toUpperCase();
                faixa.querySelector('.ra-fsetor').textContent = (pessoaSecao && pessoaSecao.setor) || '';
                faixa.querySelector('.ra-local span').textContent = chaveLocal(secao.local);
                if (!devolucao) faixa.querySelector('.ra-local b').textContent = moeda(hojeNo(secao.local, materiaisPorLocal[chaveLocal(secao.local)]));
                faixa.querySelector('.ra-fsub').textContent = moeda(subtotal);
                bloco.appendChild(faixa);
            }
            const grade = document.createElement('div');
            grade.className = 'ra-grade';
            secao.linhas.forEach((entrada) => grade.appendChild(cartao(entrada, podeMexer)));
            if (!secao.linhas.length && comFaixas) {
                const espera = document.createElement('div');
                espera.className = 'ra-card ra-espera';
                grade.appendChild(espera);
            }
            bloco.appendChild(grade);
            partes.corpo.appendChild(bloco);
        });

        partes.contagem.textContent = quantos + (quantos === 1 ? ' ITEM' : ' ITENS');
        partes.ferr.hidden = !quantasFerramentas;
        partes.ferr.textContent = quantasFerramentas + (quantasFerramentas === 1 ? ' FERRAMENTA · ' : ' FERRAMENTAS · ') + moeda(totalFerramentas);
        partes.rotulo.textContent = devolucao ? 'TOTAL' : 'TOTAL EM MATERIAIS';
        partes.soma.textContent = moeda(devolucao ? totalMateriais + totalFerramentas : totalMateriais);
        const temLinhas = (estado.grupos || []).some((grupo) => (grupo.itens || []).length);
        partes.registrar.hidden = devolucao || !cfg.podeRegistrar;
        partes.registrar.disabled = !temLinhas || Boolean(trava) || registrando;

        if (trava === 'app') mostrarAviso('REGISTRANDO NO APP…', 'espera');
        else if (trava === 'site' && !registrando) mostrarAviso('REGISTRANDO NO COMPUTADOR…', 'espera');
        else if (!registrando && !avisoTimer) esconderAviso();

        partes.fundo.hidden = false;
        document.documentElement.style.overflow = 'hidden';
        ajustar();
    }

    // Sem rolagem interna (regra do usuário): as fotos diminuem até a lista caber inteira.
    function ajustar() {
        if (!el) return;
        const corpo = el.corpo;
        for (let i = 0; i < TAMANHOS.length; i += 1) {
            el.painel.style.setProperty('--ra-foto', TAMANHOS[i] + 'px');
            el.painel.classList.toggle('ra-compacto', TAMANHOS[i] < 130);
            if (corpo.scrollHeight <= corpo.clientHeight + 1) break;
        }
    }

    function mostrarAviso(texto, jeito, fecharEm) {
        if (!el) return;
        clearTimeout(avisoTimer);
        avisoTimer = null;
        el.aviso.className = 'ra-aviso' + (jeito ? ' ra-aviso-' + jeito : '');
        el.aviso.querySelector('span').textContent = texto;
        el.aviso.hidden = false;
        if (fecharEm) {
            avisoTimer = setTimeout(function () {
                avisoTimer = null;
                esconderAviso();
            }, fecharEm);
        }
    }

    function esconderAviso() {
        if (el) el.aviso.hidden = true;
    }

    function encerrar(mensagem) {
        if (!el || el.fundo.hidden) return;
        if (!mensagem) {
            fechar();
            fechadoNaVersao = -1;
            return;
        }
        mostrarAviso(mensagem, '', 0);
        setTimeout(function () {
            if (dados && dados.ativa) return;  // começou outra enquanto o aviso estava na tela
            esconderAviso();
            fechar();
            fechadoNaVersao = -1;
        }, 2600);
    }

    // ---------- o site mexe na lista ----------
    function copiaDoEstado() {
        const estado = JSON.parse(JSON.stringify(dados.estado || {}));
        return { tipo: estado.tipo, grupos: estado.grupos || [], atual: estado.atual || {} };
    }

    function aoClicarNoCorpo(evento) {
        const botao = evento.target.closest('button[data-acao]');
        if (!botao || !dados || dados.trava || registrando) return;
        const acoes = botao.closest('.ra-acoes');
        const estado = copiaDoEstado();
        const grupo = estado.grupos.find((item) => String(item.id) === acoes.dataset.grupo);
        const indice = Number(acoes.dataset.indice);
        if (!grupo || !grupo.itens[indice]) return;
        const linha = grupo.itens[indice];
        const acao = botao.dataset.acao;
        if (acao === 'tirar') {
            grupo.itens.splice(indice, 1);
        } else {
            const nova = (Number(linha.quantidade) || 0) + (acao === 'mais' ? 1 : -1);
            if (nova <= 0) return;
            linha.quantidade = nova;
            linha.quantidade_base = emEmbalagem(linha) ? nova * Number(linha.fator) : nova;
            delete linha.erro;
        }
        estado.grupos = estado.grupos.filter((item) => (item.itens || []).length);
        dados.estado = Object.assign({}, dados.estado, { grupos: estado.grupos });
        desenhar();
        enviar(estado);
    }

    async function enviar(estado, motivo) {
        pendente = { estado: estado, motivo: motivo };
        if (enviando) return;
        enviando = true;
        try {
            while (pendente) {
                const pedido = pendente;
                pendente = null;
                let resposta;
                try {
                    resposta = await pedir(cfg.gravar, { autor: AUTOR, base: versao, estado: pedido.estado, motivo: pedido.motivo });
                } catch (erro) {
                    mostrarAviso('SEM CONEXÃO COM O GALINT.', 'erro', 2500);
                    break;
                }
                const registro = resposta.ok ? resposta.json : (resposta.json && resposta.json.registro);
                if (!resposta.ok && resposta.json && resposta.json.message) mostrarAviso(String(resposta.json.message), 'erro', 2500);
                if (registro && typeof registro.versao === 'number') {
                    versao = registro.versao;
                    dados = registro;
                    if (registro.ativa && fechadoNaVersao < 0) desenhar();
                }
            }
        } finally {
            enviando = false;
        }
    }

    // ---------- o site registra ----------
    async function registrar() {
        if (registrando || !dados || !dados.ativa || dados.trava) return;
        const estado = copiaDoEstado();
        const grupos = estado.grupos.filter((grupo) => (grupo.itens || []).length);
        if (!grupos.length) return;
        registrando = true;
        mostrarAviso('REGISTRANDO…', 'espera');
        try {
            const travada = await pedir(cfg.travar, { autor: AUTOR });
            if (!travada.ok) {
                mostrarAviso(String((travada.json && travada.json.message) || 'NÃO FOI POSSÍVEL REGISTRAR.'), 'erro', 3000);
                return;
            }
            versao = travada.json.versao;
            const restantes = [];
            let saiu = 0;
            for (const grupo of grupos) {
                const payload = {
                    usuario: grupo.matricula,
                    local_servico: grupo.local,
                    itens: grupo.itens.map((linha) => ({
                        codigo: linha.codigo,
                        quantidade: base(linha),
                        em_embalagens: false,
                        unidade_fracionada: linha.unidade_fracionada || null,
                        tipo_custodia: linha.tipo_custodia || null,
                    })),
                };
                let resposta;
                try {
                    resposta = await pedir(cfg.saidaMultipla, payload);
                } catch (erro) {
                    resposta = { ok: false, json: null };
                }
                const porIndice = new Map(((resposta.json && resposta.json.resultados) || []).map((r) => [Number(r.index), r]));
                const ficam = [];
                grupo.itens.forEach((linha, indice) => {
                    const resultado = porIndice.get(indice + 1);
                    if (resultado && resultado.success) {
                        saiu += 1;
                    } else {
                        const motivo = (resultado && resultado.message) || (resposta.json && (resposta.json.message || resposta.json.error)) || 'NÃO SAIU';
                        ficam.push(Object.assign({}, linha, { erro: String(motivo).toUpperCase() }));
                    }
                });
                if (ficam.length) restantes.push(Object.assign({}, grupo, { itens: ficam }));
            }
            if (!saiu) {
                await pedir(cfg.soltar, { autor: AUTOR });
                mostrarAviso(String((restantes[0] && restantes[0].itens[0].erro) || 'NÃO SAIU.'), 'erro', 3500);
                return;
            }
            const final = {
                tipo: estado.tipo,
                grupos: restantes,
                atual: restantes.length ? estado.atual : { retirante: null, local: '' },
            };
            const resposta = await pedir(cfg.gravar, { autor: AUTOR, estado: final, motivo: 'registrada' });
            if (resposta.ok && resposta.json) {
                versao = resposta.json.versao;
                dados = resposta.json;
            }
            if (restantes.length) {
                mostrarAviso('PARTE SAIU', '', 2200);
                if (dados && dados.ativa) desenhar();
            } else {
                mostrarAviso('SAÍDA REGISTRADA', '', 0);
                setTimeout(function () {
                    esconderAviso();
                    fechar();
                    fechadoNaVersao = -1;
                }, 2200);
            }
        } finally {
            registrando = false;
            if (dados && dados.ativa && el && !el.fundo.hidden && !avisoTimer) desenhar();
        }
    }

    agendar(300);
})();
