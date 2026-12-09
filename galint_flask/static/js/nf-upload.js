/* Upload NF com a tartaruga (09/12/2026).
 *
 * Pedido do usuário: "quando clicar em enviar carregará uma modal mostrando os arquivos subindo com uma barra de
 * progressão com a nossa tartaruginha do apk". No app (SeraQueTemosScreen) a tartaruga 🐢 anda numa trilha com o rastro
 * crescendo atrás dela e o passo balançando; aqui ela anda até a % enviada de todos os PDFs juntos.
 *
 * Um PDF por requisição (POST arquivo=<pdf>), para a barra andar arquivo a arquivo e uma NF repetida não barrar as
 * outras. O que chega ao servidor fica: a leitura continua lá mesmo que a pessoa feche a página. Fechar no meio do
 * envio pergunta antes (o navegador não continua um envio com a aba fechada).
 *
 * Uso: GalintNfUpload.enviar(arquivos, { url, aoTerminar(resumo) }).
 */
(function () {
    'use strict';

    const LIMITE = 25 * 1024 * 1024; // o mesmo do servidor (nf_leitura_service.MAX_FILE_BYTES)
    const CSS = `
.nfup-fundo { position: fixed; inset: 0; z-index: 2000; display: grid; place-items: center; background: rgba(2, 8, 23, 0.72); }
.nfup-caixa { width: min(30rem, calc(100vw - 24px)); max-height: calc(100vh - 24px); display: grid; gap: 0.7rem;
  grid-template-rows: auto auto auto minmax(0, 1fr) auto; padding: 1.1rem 1.2rem; border-radius: 0.9rem;
  background: #0b1626; color: #e2e8f0; border: 1px solid rgba(103, 232, 249, 0.28); box-shadow: 0 24px 56px rgba(2, 8, 23, 0.55); }
.nfup-titulo { font-weight: 900; letter-spacing: 0.06em; font-size: 0.95rem; }
.nfup-trilha { position: relative; height: 46px; margin: 0 18px; }
.nfup-trilha::before { content: ''; position: absolute; left: 0; right: 0; bottom: 8px; height: 4px; border-radius: 2px; background: rgba(148, 163, 184, 0.25); }
.nfup-rastro { position: absolute; left: 0; bottom: 8px; height: 4px; width: 0; border-radius: 2px; background: linear-gradient(90deg, #22d3ee, #4ade80); transition: width 0.25s linear; }
.nfup-tartaruga { position: absolute; bottom: 6px; left: 0; transform: translateX(-50%); transition: left 0.25s linear; font-size: 30px; line-height: 1; }
.nfup-tartaruga span { display: inline-block; transform: scaleX(-1); animation: nfup-passo 0.45s ease-in-out infinite alternate; }
.nfup-fundo.is-pronto .nfup-tartaruga span { animation: none; }
@keyframes nfup-passo { from { transform: scaleX(-1) translateY(0) rotate(-5deg); } to { transform: scaleX(-1) translateY(-4px) rotate(5deg); } }
.nfup-pct { text-align: center; font-weight: 900; font-size: 1.4rem; color: #4ade80; }
.nfup-lista { list-style: none; margin: 0; padding: 0; overflow-y: auto; display: grid; gap: 0.3rem; font-size: 0.8rem; }
.nfup-lista li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0.5rem; align-items: center; }
.nfup-nome { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nfup-estado { font-weight: 800; white-space: nowrap; }
.nfup-msg { grid-column: 1 / -1; font-size: 0.74rem; color: #fbbf24; }
.nfup-ok { color: #4ade80; } .nfup-ja { color: #fbbf24; } .nfup-erro { color: #f87171; } .nfup-subindo { color: #67e8f9; }
.nfup-fechar { justify-self: end; }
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

    function subir(url, arquivo, aoAndar) {
        return new Promise((resolve) => {
            const xhr = new XMLHttpRequest();
            xhr.open('POST', url);
            xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
            xhr.setRequestHeader('Accept', 'application/json');
            xhr.upload.onprogress = (evento) => { if (evento.lengthComputable) aoAndar(evento.loaded / evento.total); };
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

    async function enviar(lista, opcoes) {
        css();
        const arquivos = Array.from(lista || []);
        const url = opcoes.url;
        const total = arquivos.reduce((soma, a) => soma + (a.size || 1), 0) || 1;

        const fundo = el('div', 'nfup-fundo');
        fundo.setAttribute('role', 'dialog');
        fundo.setAttribute('aria-modal', 'true');
        fundo.setAttribute('aria-label', 'Enviando NFs');
        const caixa = el('div', 'nfup-caixa');
        const titulo = el('div', 'nfup-titulo', `ENVIANDO ${arquivos.length} ${arquivos.length === 1 ? 'NF' : 'NFs'}`);
        const trilha = el('div', 'nfup-trilha');
        const rastro = el('div', 'nfup-rastro');
        const tartaruga = el('div', 'nfup-tartaruga');
        tartaruga.appendChild(el('span', '', '🐢'));
        trilha.append(rastro, tartaruga);
        const pct = el('div', 'nfup-pct', '0%');
        pct.setAttribute('role', 'status');
        const ul = el('ul', 'nfup-lista');
        const linhas = arquivos.map((arquivo) => {
            const li = el('li');
            const estado = el('span', 'nfup-estado', '⏳');
            li.append(el('span', 'nfup-nome', arquivo.name), estado);
            ul.appendChild(li);
            return { li, estado };
        });
        const fechar = el('button', 'btn btn-primary btn-sm nfup-fechar', 'OK');
        fechar.type = 'button';
        fechar.hidden = true;
        caixa.append(titulo, trilha, pct, ul, fechar);
        fundo.appendChild(caixa);
        document.body.appendChild(fundo);

        let enviando = true;
        const segurar = (evento) => { if (enviando) { evento.preventDefault(); evento.returnValue = ''; } };
        window.addEventListener('beforeunload', segurar);

        function andar(fracao) {
            const p = Math.max(0, Math.min(1, fracao));
            rastro.style.width = (p * 100) + '%';
            tartaruga.style.left = (p * 100) + '%';
            pct.textContent = Math.round(p * 100) + '%';
        }

        function marcar(linha, classe, texto, mensagem) {
            linha.estado.className = 'nfup-estado ' + classe;
            linha.estado.textContent = texto;
            if (mensagem) linha.li.appendChild(el('span', 'nfup-msg', mensagem));
        }

        const resumo = { enviadas: 0, repetidas: 0, erros: 0 };
        let feito = 0;
        for (let i = 0; i < arquivos.length; i += 1) {
            const arquivo = arquivos[i];
            const linha = linhas[i];
            const tamanho = arquivo.size || 1;
            if (!ehPdf(arquivo)) {
                marcar(linha, 'nfup-erro', '✗', 'SÓ PDF.');
                resumo.erros += 1;
            } else if (arquivo.size > LIMITE) {
                marcar(linha, 'nfup-erro', '✗', 'MAIOR QUE 25 MB.');
                resumo.erros += 1;
            } else {
                linha.li.scrollIntoView({ block: 'nearest' });
                const resposta = await subir(url, arquivo, (fracao) => {
                    marcar(linha, 'nfup-subindo', Math.round(fracao * 100) + '%');
                    andar((feito + fracao * tamanho) / total);
                });
                const dados = resposta.dados || {};
                if (resposta.status === 200 && dados.ok) {
                    marcar(linha, 'nfup-ok', '✓', (dados.avisos || []).join(' '));
                    resumo.enviadas += 1;
                } else if (dados.repetida) {
                    marcar(linha, 'nfup-ja', 'JÁ TEMOS', dados.mensagem);
                    resumo.repetidas += 1;
                } else {
                    marcar(linha, 'nfup-erro', '✗', dados.mensagem || dados.message || 'NÃO SUBIU.');
                    resumo.erros += 1;
                    if (resposta.status === 401) break; // visita encerrada: o resto também não sobe
                }
            }
            feito += tamanho;
            andar(feito / total);
        }
        enviando = false;
        window.removeEventListener('beforeunload', segurar);
        andar(1);
        fundo.classList.add('is-pronto');
        const partes = [];
        if (resumo.enviadas) partes.push(`${resumo.enviadas} ENVIADA${resumo.enviadas > 1 ? 'S' : ''}`);
        if (resumo.repetidas) partes.push(`${resumo.repetidas} JÁ TÍNHAMOS`);
        if (resumo.erros) partes.push(`${resumo.erros} COM ERRO`);
        titulo.textContent = 'PRONTO · ' + (partes.join(' · ') || 'NADA ENVIADO');

        const terminar = () => {
            if (typeof opcoes.aoTerminar === 'function') opcoes.aoTerminar(resumo);
        };
        if (!resumo.repetidas && !resumo.erros) {
            setTimeout(terminar, 1400);
        } else {
            fechar.hidden = false;
            fechar.addEventListener('click', terminar);
            fechar.focus();
        }
        return resumo;
    }

    window.GalintNfUpload = { enviar };
})();
