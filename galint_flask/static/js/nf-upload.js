/* Upload NF (09/12/2026).
 *
 * 1º pedido: "quando clicar em enviar carregará uma modal mostrando os arquivos subindo com uma barra de progressão
 * com a nossa tartaruginha do apk". A tartaruga 🐢 anda em cima da barra geral até a % enviada de todos os PDFs.
 *
 * 2º pedido (mesmo dia, print de um programa de download com a barra em blocos): "em uploads NF quero que abra um
 * modal, bem estiloso com barras de progressão no estilo desse print. com a fila de NF subindo com contagem, contagem
 * de minutos, tamanho do arquivo, velocidade de upload.... e ao finalizar o último ele manda a mensagem de
 * agradecimento e abre o dashboard, com um modal de tela de boas vindas". Daí:
 * - a fila em tabela: ARQUIVO · TAMANHO · ENVIADO · VELOCIDADE · PROGRESSO, cada PDF com a sua barra em blocos;
 * - a barra geral com um bloco por PDF (do tamanho dele), NF x DE y, o tempo corrido e o que falta;
 * - no fim, "OBRIGADO, <NOME>!" e aoTerminar(resumo). O Upload NF da tela inicial guarda guardarBoasVindas() e abre o
 *   painel, que chama boasVindas() (uma vez só, pelo sessionStorage).
 *
 * Um PDF por requisição (POST arquivo=<pdf>), para a barra andar arquivo a arquivo e uma NF repetida não barrar as
 * outras. O que chega ao servidor fica: a leitura continua lá mesmo que a pessoa feche a página. Fechar no meio do
 * envio pergunta antes (o navegador não continua um envio com a aba fechada).
 *
 * Uso: GalintNfUpload.enviar(arquivos, { url, nome, aoTerminar(resumo) }).
 */
(function () {
    'use strict';

    const LIMITE = 25 * 1024 * 1024; // o mesmo do servidor (nf_leitura_service.MAX_FILE_BYTES)
    const CHAVE_BOAS_VINDAS = 'galint.nfup.boasVindas';
    const CSS = `
.nfup-fundo { position: fixed; inset: 0; z-index: 2000; overflow-y: auto; display: flex; justify-content: center; align-items: flex-start;
  padding: max(12px, 7vh) 12px 12px; background: rgba(2, 8, 23, 0.76); backdrop-filter: blur(3px); }
.nfup-caixa { width: min(54rem, 100%); display: grid; gap: 0.85rem; padding: 1rem 1.1rem 1.1rem; border-radius: 1rem;
  background: linear-gradient(180deg, #0f1f35 0%, #0a1424 100%); color: #e2e8f0; border: 1px solid rgba(103, 232, 249, 0.3);
  box-shadow: 0 28px 64px rgba(2, 8, 23, 0.6), inset 0 1px 0 rgba(255, 255, 255, 0.06); animation: nfup-entra 0.25s ease-out; }
@keyframes nfup-entra { from { transform: translateY(14px) scale(0.98); opacity: 0; } to { transform: none; opacity: 1; } }
.nfup-topo { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
.nfup-titulo { margin-right: auto; display: flex; align-items: center; gap: 0.5rem; font-weight: 900; letter-spacing: 0.08em; font-size: 0.95rem; }
.nfup-titulo i { color: #22d3ee; font-size: 1.15rem; }
.nfup-fundo.is-pronto .nfup-titulo i { color: #4ade80; }
.nfup-chip { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.22rem 0.65rem; border-radius: 999px; white-space: nowrap;
  font-weight: 800; font-size: 0.78rem; letter-spacing: 0.04em; font-variant-numeric: tabular-nums;
  background: rgba(148, 163, 184, 0.12); border: 1px solid rgba(148, 163, 184, 0.24); }
.nfup-chip b { color: #67e8f9; }
.nfup-geral { display: grid; grid-template-columns: minmax(0, 1fr) auto; column-gap: 0.8rem; align-items: end; }
.nfup-trilha { grid-column: 1; position: relative; height: 30px; margin: 0 14px; }
.nfup-tartaruga { position: absolute; bottom: 1px; left: 0; transform: translateX(-50%); transition: left 0.25s linear; font-size: 26px; line-height: 1; }
.nfup-tartaruga span { display: inline-block; transform: scaleX(-1); animation: nfup-passo 0.45s ease-in-out infinite alternate; }
.nfup-fundo.is-pronto .nfup-tartaruga span { animation: none; }
@keyframes nfup-passo { from { transform: scaleX(-1) translateY(0) rotate(-5deg); } to { transform: scaleX(-1) translateY(-4px) rotate(5deg); } }
.nfup-pct { grid-column: 2; grid-row: 1 / span 2; align-self: center; min-width: 4.2rem; text-align: right; font-weight: 900; font-size: 1.6rem;
  color: #4ade80; font-variant-numeric: tabular-nums; text-shadow: 0 0 14px rgba(74, 222, 128, 0.35); }
.nfup-barra { position: relative; display: flex; height: 14px; border-radius: 3px; overflow: hidden; background: #2b3039;
  border: 1px solid #04070c; box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.7); }
.nfup-barra::after { content: ''; position: absolute; inset: 0; z-index: 1; pointer-events: none;
  background: repeating-linear-gradient(90deg, transparent 0 11px, rgba(0, 0, 0, 0.3) 11px 12px); }
.nfup-barra-geral { grid-column: 1; height: 20px; }
.nfup-barra-topo { position: absolute; left: 0; top: 0; z-index: 2; height: 3px; width: 0; transition: width 0.25s linear;
  background: linear-gradient(90deg, #15803d, #4ade80); box-shadow: 0 0 6px rgba(74, 222, 128, 0.8); }
.nfup-seg { position: relative; flex: 1 1 0; min-width: 3px; border-right: 1px solid #04070c; }
.nfup-seg:last-child { border-right: 0; }
.nfup-enche { height: 100%; width: 0; transition: width 0.2s linear;
  background: linear-gradient(180deg, #7fe0ff 0%, #22b0e6 45%, #1386bb 100%); }
.is-subindo > .nfup-enche { background-image:
  repeating-linear-gradient(45deg, rgba(255, 255, 255, 0.22) 0 6px, transparent 6px 12px),
  linear-gradient(180deg, #7fe0ff 0%, #22b0e6 45%, #1386bb 100%);
  background-size: 17px 17px, 100% 100%; animation: nfup-listras 0.7s linear infinite; }
@keyframes nfup-listras { to { background-position: 17px 0, 0 0; } }
.is-processando > .nfup-enche { animation: nfup-pisca 0.9s ease-in-out infinite alternate; }
@keyframes nfup-pisca { to { filter: brightness(1.45); } }
.is-ja > .nfup-enche { background: linear-gradient(180deg, #fde68a 0%, #f59e0b 50%, #b45309 100%); }
.is-erro > .nfup-enche { background: linear-gradient(180deg, #fca5a5 0%, #ef4444 50%, #991b1b 100%); }
.nfup-numeros { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.5rem; }
.nfup-num { display: grid; gap: 0.1rem; padding: 0.4rem 0.6rem; border-radius: 0.55rem; background: rgba(148, 163, 184, 0.08);
  border: 1px solid rgba(148, 163, 184, 0.16); }
.nfup-num small { font-size: 0.64rem; font-weight: 800; letter-spacing: 0.08em; color: #94a3b8; }
.nfup-num strong { font-size: 0.92rem; font-weight: 900; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nfup-tabela { border: 1px solid rgba(148, 163, 184, 0.2); border-radius: 0.6rem; overflow: hidden; font-size: 0.8rem; }
.nfup-linha { display: grid; grid-template-columns: minmax(0, 1fr) 4.9rem 4.9rem 5.6rem minmax(7rem, 12rem) 5.8rem; gap: 0.6rem;
  align-items: center; padding: 0.38rem 0.7rem; border-top: 1px solid rgba(148, 163, 184, 0.1); font-variant-numeric: tabular-nums;
  transition: background 0.2s; }
.nfup-cabeca { border-top: 0; background: rgba(148, 163, 184, 0.1); font-size: 0.66rem; font-weight: 800; letter-spacing: 0.07em; color: #94a3b8; }
.nfup-linha.is-ativa { background: linear-gradient(90deg, rgba(34, 211, 238, 0.18), rgba(34, 211, 238, 0.04)); box-shadow: inset 3px 0 0 #22d3ee; }
.nfup-n { text-align: right; white-space: nowrap; }
.nfup-arquivo { display: flex; align-items: center; gap: 0.45rem; min-width: 0; }
.nfup-pdf { flex-shrink: 0; padding: 0.06rem 0.26rem; border-radius: 0.2rem; background: #dc2626; color: #fff; font-size: 0.58rem; font-weight: 900; letter-spacing: 0.03em; }
.nfup-nome { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nfup-estado { text-align: right; white-space: nowrap; font-weight: 800; font-size: 0.74rem; }
.nfup-msg { grid-column: 1 / -1; margin-top: -0.15rem; font-size: 0.72rem; color: #fbbf24; }
.nfup-ok { color: #4ade80; } .nfup-ja { color: #fbbf24; } .nfup-erro { color: #f87171; } .nfup-subindo { color: #67e8f9; } .nfup-fila { color: #64748b; }
.nfup-fim { display: none; justify-items: center; gap: 0.35rem; padding-top: 0.2rem; }
.nfup-fundo.is-pronto .nfup-fim { display: grid; animation: nfup-entra 0.3s ease-out; }
.nfup-obrigado { font-size: 1.3rem; font-weight: 900; letter-spacing: 0.05em; color: #4ade80; text-align: center; }
.nfup-resumo { font-size: 0.8rem; font-weight: 800; color: #cbd5e1; text-align: center; }
.nfup-fim .btn { margin-top: 0.3rem; min-width: 9rem; }
.nfup-baixar { display: inline-flex; align-items: center; gap: 0.45rem; margin-top: 0.1rem; padding: 0.42rem 0.95rem; border-radius: 0.55rem;
  text-decoration: none; font-weight: 800; font-size: 0.82rem; letter-spacing: 0.03em; color: #67e8f9;
  border: 1px solid rgba(103, 232, 249, 0.42); background: rgba(103, 232, 249, 0.08); }
.nfup-baixar:hover { background: rgba(103, 232, 249, 0.18); color: #a5f3fc; }
@media (max-width: 640px) {
  .nfup-linha { grid-template-columns: minmax(0, 1fr) 4.3rem minmax(4.5rem, 7rem) 4.4rem; }
  .nfup-linha > .nfup-col-enviado, .nfup-linha > .nfup-col-vel { display: none; }
  .nfup-pct { font-size: 1.25rem; min-width: 3.4rem; }
}
.nfbv-fundo { position: fixed; inset: 0; z-index: 2000; display: grid; place-items: center; padding: 12px; background: rgba(2, 8, 23, 0.72); backdrop-filter: blur(4px); }
.nfbv-caixa { width: min(25rem, 100%); display: grid; justify-items: center; gap: 0.7rem; padding: 1.7rem 1.4rem 1.35rem; text-align: center;
  border-radius: 1.1rem; color: #e2e8f0; background: radial-gradient(120% 90% at 50% 0%, #15385a 0%, #0b1626 62%);
  border: 1px solid rgba(103, 232, 249, 0.34); box-shadow: 0 28px 64px rgba(2, 8, 23, 0.6); animation: nfup-entra 0.3s ease-out; }
.nfbv-onda { font-size: 3.2rem; line-height: 1; transform-origin: 70% 80%; animation: nfbv-acena 1.3s ease-in-out 2; }
@keyframes nfbv-acena { 0%, 100% { transform: rotate(0); } 20% { transform: rotate(16deg); } 40% { transform: rotate(-8deg); }
  60% { transform: rotate(14deg); } 80% { transform: rotate(-4deg); } }
.nfbv-titulo { font-size: 1.35rem; font-weight: 900; letter-spacing: 0.05em; line-height: 1.25; }
.nfbv-titulo span { display: block; color: #fbbf24; }
.nfbv-linha { font-size: 0.86rem; font-weight: 800; color: #4ade80; }
.nfbv-chip { padding: 0.22rem 0.7rem; border-radius: 999px; font-size: 0.74rem; font-weight: 800; letter-spacing: 0.05em; color: #fbbf24;
  background: rgba(251, 191, 36, 0.1); border: 1px solid rgba(251, 191, 36, 0.35); }
.nfbv-caixa .btn { min-width: 10rem; margin-top: 0.2rem; }
`;

    function css() {
        if (document.getElementById('nfup-css')) return;
        const estilo = document.createElement('style');
        estilo.id = 'nfup-css';
        estilo.textContent = CSS;
        document.head.appendChild(estilo);
    }

    function el(tag, classe, texto) {
        const no = document.createElement(tag);
        if (classe) no.className = classe;
        if (texto !== undefined) no.textContent = texto;
        return no;
    }

    function ehPdf(arquivo) {
        return /\.pdf$/i.test(arquivo.name || '') || arquivo.type === 'application/pdf';
    }

    function numero(valor, casas) {
        return valor.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
    }

    function tamanho(bytes) {
        if (!(bytes >= 0)) return '-';
        if (bytes < 1024) return Math.round(bytes) + ' B';
        if (bytes < 1024 * 1024) return numero(bytes / 1024, bytes < 10 * 1024 ? 1 : 0) + ' kB';
        return numero(bytes / (1024 * 1024), 1) + ' MB';
    }

    function velocidade(bytesPorSegundo) {
        return bytesPorSegundo > 0 && Number.isFinite(bytesPorSegundo) ? tamanho(bytesPorSegundo) + '/s' : '-';
    }

    function relogio(ms) {
        const s = Math.max(0, Math.round(ms / 1000));
        const m = Math.floor(s / 60);
        const h = Math.floor(m / 60);
        const mm = h ? h + ':' + String(m % 60).padStart(2, '0') : String(m).padStart(2, '0');
        return mm + ':' + String(s % 60).padStart(2, '0');
    }

    function subir(url, arquivo, aoAndar, aoChegar) {
        return new Promise((resolve) => {
            const xhr = new XMLHttpRequest();
            xhr.open('POST', url);
            xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
            xhr.setRequestHeader('Accept', 'application/json');
            xhr.upload.onprogress = (evento) => { if (evento.lengthComputable && evento.total) aoAndar(evento.loaded / evento.total); };
            xhr.upload.onload = () => aoChegar();
            xhr.onload = () => {
                let dados = {};
                try { dados = JSON.parse(xhr.responseText || '{}'); } catch (erro) { dados = {}; }
                resolve({ status: xhr.status, dados });
            };
            xhr.onerror = () => resolve({ status: 0, dados: { mensagem: 'SEM CONEXÃO.' } });
            const corpo = new FormData();
            corpo.append('arquivo', arquivo);
            xhr.send(corpo);
        });
    }

    function barra(classe) {
        const caixa = el('div', 'nfup-barra' + (classe ? ' ' + classe : ''));
        const topo = el('div', 'nfup-barra-topo');
        caixa.appendChild(topo);
        return { caixa, topo };
    }

    async function enviar(lista, opcoes) {
        opcoes = opcoes || {};
        css();
        const arquivos = Array.from(lista || []);
        const url = opcoes.url;
        const quantos = arquivos.length;
        const total = arquivos.reduce((soma, a) => soma + (a.size || 1), 0) || 1;
        const nome = String(opcoes.nome || '').trim().toUpperCase();

        const fundo = el('div', 'nfup-fundo');
        fundo.setAttribute('role', 'dialog');
        fundo.setAttribute('aria-modal', 'true');
        fundo.setAttribute('aria-label', 'Enviando NFs');
        const caixa = el('div', 'nfup-caixa');

        const topo = el('div', 'nfup-topo');
        const titulo = el('div', 'nfup-titulo');
        const icone = el('i', 'bi bi-cloud-arrow-up-fill');
        const tituloTexto = el('span', '', `ENVIANDO ${quantos} ${quantos === 1 ? 'NF' : 'NFs'}`);
        titulo.append(icone, tituloTexto);
        const chipFila = el('span', 'nfup-chip');
        const chipTempo = el('span', 'nfup-chip');
        topo.append(titulo, chipFila, chipTempo);

        const geral = el('div', 'nfup-geral');
        const trilha = el('div', 'nfup-trilha');
        const tartaruga = el('div', 'nfup-tartaruga');
        tartaruga.appendChild(el('span', '', '🐢'));
        trilha.appendChild(tartaruga);
        const barraGeral = barra('nfup-barra-geral');
        const pct = el('div', 'nfup-pct', '0%');
        pct.setAttribute('role', 'status');
        geral.append(trilha, pct, barraGeral.caixa);

        const numeros = el('div', 'nfup-numeros');
        const num = (rotulo) => {
            const bloco = el('div', 'nfup-num');
            const valor = el('strong', '', '-');
            bloco.append(el('small', '', rotulo), valor);
            numeros.appendChild(bloco);
            return valor;
        };
        const numEnviado = num('ENVIADO');
        const numVelocidade = num('VELOCIDADE');
        const numFalta = num('FALTA');

        const tabela = el('div', 'nfup-tabela');
        const cabeca = el('div', 'nfup-linha nfup-cabeca');
        cabeca.append(el('span', '', 'ARQUIVO'), el('span', 'nfup-n', 'TAMANHO'), el('span', 'nfup-n nfup-col-enviado', 'ENVIADO'),
            el('span', 'nfup-n nfup-col-vel', 'VELOCIDADE'), el('span', '', 'PROGRESSO'), el('span', 'nfup-estado', ''));
        tabela.appendChild(cabeca);
        const linhas = arquivos.map((arquivo) => {
            const tam = arquivo.size || 1;
            const seg = el('div', 'nfup-seg');
            seg.style.flexGrow = String(tam);
            const segEnche = el('div', 'nfup-enche');
            seg.appendChild(segEnche);
            barraGeral.caixa.appendChild(seg);

            const li = el('div', 'nfup-linha');
            const nomeArquivo = el('span', 'nfup-arquivo');
            nomeArquivo.append(el('span', 'nfup-pdf', 'PDF'), el('span', 'nfup-nome', arquivo.name));
            nomeArquivo.title = arquivo.name;
            const enviado = el('span', 'nfup-n nfup-col-enviado', '-');
            const vel = el('span', 'nfup-n nfup-col-vel', '-');
            const barraLinha = barra('');
            const enche = el('div', 'nfup-enche');
            barraLinha.caixa.appendChild(enche);
            const estado = el('span', 'nfup-estado nfup-fila', 'NA FILA');
            li.append(nomeArquivo, el('span', 'nfup-n', tamanho(arquivo.size)), enviado, vel, barraLinha.caixa, estado);
            tabela.appendChild(li);
            return { li, seg, segEnche, enviado, vel, barra: barraLinha, enche, estado, tamanho: tam };
        });

        const fim = el('div', 'nfup-fim');
        const obrigado = el('div', 'nfup-obrigado', nome ? `OBRIGADO, ${nome}!` : 'PRONTO!');
        const resumoTexto = el('div', 'nfup-resumo');
        const continuar = el('button', 'btn btn-primary btn-sm', 'CONTINUAR');
        continuar.type = 'button';
        fim.append(obrigado, resumoTexto);
        // 09/12/2026: link para baixar o "Gerenciador de Uploads NF" (o atalho do Upload NF no computador).
        if (opcoes.gerenciadorUrl) {
            const baixar = el('a', 'nfup-baixar', '⬇ INSTALAR O ATALHO NO COMPUTADOR');
            baixar.href = opcoes.gerenciadorUrl;
            baixar.setAttribute('download', '');
            fim.appendChild(baixar);
        }
        fim.appendChild(continuar);

        caixa.append(topo, geral, numeros, tabela, fim);
        fundo.appendChild(caixa);
        document.body.appendChild(fundo);

        let enviando = true;
        const segurar = (evento) => { if (enviando) { evento.preventDefault(); evento.returnValue = ''; } };
        window.addEventListener('beforeunload', segurar);

        const inicio = performance.now();
        let feito = 0;        // bytes dos PDFs já resolvidos
        let atual = 0;        // bytes do PDF que está subindo
        let velAtual = 0;     // velocidade do PDF que está subindo (média móvel)
        let subidos = 0;      // bytes que de fato subiram
        let tempoSubindo = 0; // ms com bytes subindo (para a velocidade média)
        let posicao = 0;

        function pintarGeral() {
            const agora = performance.now();
            const feitos = Math.min(total, feito + atual);
            const fracao = Math.max(0, Math.min(1, feitos / total));
            barraGeral.topo.style.width = (fracao * 100) + '%';
            tartaruga.style.left = (fracao * 100) + '%';
            pct.textContent = Math.floor(fracao * 100) + '%';
            chipFila.replaceChildren('NF ', el('b', '', String(Math.min(posicao + 1, quantos))), ` DE ${quantos}`);
            chipTempo.replaceChildren(el('i', 'bi bi-stopwatch'), ' ' + relogio(agora - inicio));
            numEnviado.textContent = `${tamanho(feitos)} DE ${tamanho(total)}`;
            if (enviando) {
                numVelocidade.textContent = velocidade(velAtual || (tempoSubindo ? subidos / (tempoSubindo / 1000) : 0));
                const corrido = agora - inicio;
                numFalta.textContent = feitos > 0 && corrido > 800 ? '~' + relogio((corrido / feitos) * (total - feitos)) : '--:--';
            }
        }

        function marcar(linha, classe, texto, mensagem) {
            linha.estado.className = 'nfup-estado ' + classe;
            linha.estado.textContent = texto;
            if (mensagem) linha.li.appendChild(el('span', 'nfup-msg', mensagem));
        }

        function situacao(linha, nomeDaSituacao) {
            ['is-subindo', 'is-processando', 'is-ok', 'is-ja', 'is-erro'].forEach((c) => {
                linha.seg.classList.toggle(c, c === nomeDaSituacao);
                linha.barra.caixa.classList.toggle(c, c === nomeDaSituacao);
            });
        }

        function encher(linha, fracao) {
            const largura = (Math.max(0, Math.min(1, fracao)) * 100) + '%';
            linha.enche.style.width = largura;
            linha.segEnche.style.width = largura;
            linha.barra.topo.style.width = largura;
        }

        pintarGeral();
        const relogioTimer = setInterval(pintarGeral, 500);

        const resumo = { total: quantos, enviadas: 0, repetidas: 0, erros: 0 };
        for (let i = 0; i < quantos; i += 1) {
            posicao = i;
            const arquivo = arquivos[i];
            const linha = linhas[i];
            linhas.forEach((outra) => outra.li.classList.toggle('is-ativa', outra === linha));
            if (!ehPdf(arquivo)) {
                encher(linha, 1); situacao(linha, 'is-erro'); marcar(linha, 'nfup-erro', '✗', 'SÓ PDF.');
                resumo.erros += 1;
            } else if (arquivo.size > LIMITE) {
                encher(linha, 1); situacao(linha, 'is-erro'); marcar(linha, 'nfup-erro', '✗', 'MAIOR QUE 25 MB.');
                resumo.erros += 1;
            } else {
                linha.li.scrollIntoView({ block: 'nearest' });
                situacao(linha, 'is-subindo');
                marcar(linha, 'nfup-subindo', '0%');
                const t0 = performance.now();
                let ultimo = { t: t0, b: 0 };
                let chegou = 0;
                velAtual = 0;
                const resposta = await subir(url, arquivo, (fracao) => {
                    if (chegou) return;
                    const agora = performance.now();
                    const bytes = fracao * linha.tamanho;
                    const dt = agora - ultimo.t;
                    if (dt >= 120) {
                        const instante = (bytes - ultimo.b) / (dt / 1000);
                        velAtual = velAtual ? velAtual * 0.6 + instante * 0.4 : instante;
                        ultimo = { t: agora, b: bytes };
                    }
                    atual = bytes;
                    encher(linha, fracao);
                    linha.enviado.textContent = tamanho(bytes);
                    linha.vel.textContent = velocidade(velAtual);
                    if (fracao < 1) marcar(linha, 'nfup-subindo', Math.floor(fracao * 100) + '%');
                    pintarGeral();
                }, () => {
                    chegou = performance.now();
                    const gasto = Math.max(1, chegou - t0);
                    subidos += linha.tamanho;
                    tempoSubindo += gasto;
                    atual = linha.tamanho;
                    velAtual = 0;
                    encher(linha, 1);
                    linha.enviado.textContent = tamanho(linha.tamanho);
                    linha.vel.textContent = velocidade(linha.tamanho / (gasto / 1000));
                    situacao(linha, 'is-processando');
                    marcar(linha, 'nfup-subindo', 'LENDO…');
                    pintarGeral();
                });
                atual = 0;
                encher(linha, 1);
                const dados = resposta.dados || {};
                if (resposta.status === 200 && dados.ok) {
                    situacao(linha, 'is-ok');
                    marcar(linha, 'nfup-ok', '✓ ENVIADA', (dados.avisos || []).join(' '));
                    resumo.enviadas += 1;
                } else if (dados.repetida) {
                    situacao(linha, 'is-ja');
                    marcar(linha, 'nfup-ja', 'JÁ TEMOS', dados.mensagem);
                    resumo.repetidas += 1;
                } else {
                    situacao(linha, 'is-erro');
                    marcar(linha, 'nfup-erro', '✗', dados.mensagem || dados.message || 'NÃO SUBIU.');
                    resumo.erros += 1;
                    if (resposta.status === 401) { // visita encerrada: o resto também não sobe
                        for (let j = i + 1; j < quantos; j += 1) {
                            encher(linhas[j], 1); situacao(linhas[j], 'is-erro'); marcar(linhas[j], 'nfup-erro', '✗');
                            resumo.erros += 1;
                        }
                        break;
                    }
                }
            }
            feito += linha.tamanho;
            pintarGeral();
        }
        enviando = false;
        clearInterval(relogioTimer);
        window.removeEventListener('beforeunload', segurar);
        feito = total;
        atual = 0;
        posicao = quantos - 1;
        linhas.forEach((linha) => linha.li.classList.remove('is-ativa'));
        pintarGeral();
        numVelocidade.textContent = velocidade(tempoSubindo ? subidos / (tempoSubindo / 1000) : 0);
        numFalta.textContent = '00:00';
        fundo.classList.add('is-pronto');
        icone.className = 'bi bi-check-circle-fill';

        const partes = [];
        if (resumo.enviadas) partes.push(`${resumo.enviadas} ${resumo.enviadas > 1 ? 'NFs ENVIADAS' : 'NF ENVIADA'}`);
        if (resumo.repetidas) partes.push(`${resumo.repetidas} JÁ TÍNHAMOS`);
        if (resumo.erros) partes.push(`${resumo.erros} COM ERRO`);
        tituloTexto.textContent = 'PRONTO';
        resumoTexto.textContent = partes.join(' · ') || 'NADA ENVIADO';
        if (!resumo.enviadas) obrigado.textContent = nome ? `${nome}, NENHUMA NF NOVA` : 'NENHUMA NF NOVA';
        fim.scrollIntoView({ block: 'nearest' });

        let terminou = false;
        const terminar = () => {
            if (terminou) return;
            terminou = true;
            if (typeof opcoes.aoTerminar === 'function') opcoes.aoTerminar(resumo);
        };
        continuar.addEventListener('click', terminar);
        continuar.focus();
        if (!resumo.repetidas && !resumo.erros) setTimeout(terminar, 3200);
        return resumo;
    }

    // Tela de boas-vindas do painel, depois do Upload NF da tela inicial (uma vez só, até 10 min depois do envio).
    function guardarBoasVindas(dados) {
        try {
            sessionStorage.setItem(CHAVE_BOAS_VINDAS, JSON.stringify(Object.assign({ em: Date.now() }, dados || {})));
        } catch (erro) { /* navegador sem sessionStorage: segue sem a tela */ }
    }

    function mostrarBoasVindas() {
        let dados = null;
        try {
            dados = JSON.parse(sessionStorage.getItem(CHAVE_BOAS_VINDAS) || 'null');
            sessionStorage.removeItem(CHAVE_BOAS_VINDAS);
        } catch (erro) { dados = null; }
        if (!dados || !dados.em || Date.now() - dados.em > 10 * 60 * 1000) return;
        css();
        const resumo = dados.resumo || {};
        const nome = String(dados.nome || '').trim().toUpperCase();

        const fundo = el('div', 'nfbv-fundo');
        fundo.setAttribute('role', 'dialog');
        fundo.setAttribute('aria-modal', 'true');
        fundo.setAttribute('aria-label', 'Boas-vindas');
        const caixa = el('div', 'nfbv-caixa');
        const titulo = el('div', 'nfbv-titulo', 'BOAS-VINDAS');
        if (nome) titulo.appendChild(el('span', '', nome));
        caixa.append(el('div', 'nfbv-onda', '👋'), titulo);
        const enviadas = Number(resumo.enviadas || 0);
        if (enviadas) {
            caixa.appendChild(el('div', 'nfbv-linha', `${enviadas} ${enviadas > 1 ? 'NFs ENVIADAS' : 'NF ENVIADA'} PARA CONFERÊNCIA`));
        }
        const ate = new Date(Number(dados.ate) || NaN);
        if (!Number.isNaN(ate.getTime())) {
            const hora = String(ate.getHours()).padStart(2, '0') + ':' + String(ate.getMinutes()).padStart(2, '0');
            caixa.appendChild(el('div', 'nfbv-chip', `SÓ PARA VER · ATÉ ${hora}`));
        }
        const entrar = el('button', 'btn btn-primary', 'ENTRAR');
        entrar.type = 'button';
        caixa.appendChild(entrar);
        fundo.appendChild(caixa);
        document.body.appendChild(fundo);

        const teclado = (evento) => { if (evento.key === 'Escape') fechar(); };
        function fechar() {
            fundo.remove();
            document.removeEventListener('keydown', teclado);
        }
        entrar.addEventListener('click', fechar);
        fundo.addEventListener('click', (evento) => { if (evento.target === fundo) fechar(); });
        document.addEventListener('keydown', teclado);
        entrar.focus();
    }

    function boasVindas() {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', mostrarBoasVindas, { once: true });
        } else {
            mostrarBoasVindas();
        }
    }

    window.GalintNfUpload = { enviar, guardarBoasVindas, boasVindas };
})();
