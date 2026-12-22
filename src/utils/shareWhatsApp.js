// Compartilhar uma saída ou devolução no WhatsApp (2.2.1, pedido do usuário em 21/11/2026: "todas
// as saídas com a opção de compartilhar para o WhatsApp"). Desde a 2.2.2 vai a FOTO do item com o
// texto como legenda, pelo módulo nativo GalintShare (android/.../GalintShareModule.kt); sem o
// módulo, sem foto ou sem WhatsApp, cai no texto pelo link do WhatsApp ou no compartilhar do Android.
//
// 2.7.4, formato do texto. Pedido do usuário em 01/12/2026: "quero que a formatação das informações das saídas seja mais
// organizada; as informações mais importantes, como Colaborador, Local e Material/Ferramenta, fiquem em negrito; ao ler
// no WhatsApp, não pode ser cansativo, e sim agradável de se ler". Formato escolhido por ele ("com rótulos"):
//   📤 *SAÍDA DE MATERIAL*
//
//   👤 Colaborador: *LORRAN*
//   📍 Local: *BLOCO 3 - 1003*
//
//   📦 *MASSA CORRIDA 25KG*
//         1 lata = 25 quilos
//
//   🗓️ 01/12/2026 às 08:57
//   ✍️ Registrado por: JEFERSON
// O site monta o mesmo texto (galint_flask/templates_mako/movements/saida.mako, montarMensagemSaida).
import { Linking, NativeModules, Share } from 'react-native';

const RECUO = '      '; // a quantidade fica embaixo do nome do material

// ---------- Cartão em imagem (2.9.1, 02/12/2026) ----------
// Pedido do usuário: "gerar uma imagem, tipo png ou jpeg e compartilhar ela para o whatsapp ... é gerar uma imagem e
// não texto"; "coloca até 4 imagem; acima de 4 imagem deixa só o cartão". Cada mensagem montada aqui guarda os dados
// do cartão (pela própria mensagem); o shareOnWhatsApp pede ao GALINT a imagem (/api/mobile/cartao, desenho em
// galint_flask/services/cartao_movimento.py) e manda só ela. Sem a imagem (servidor sem a rota, sem rede), vai o
// texto com as fotos, como antes.
const CARTOES = new Map();

function comCartao(texto, dados) {
    CARTOES.delete(texto);
    CARTOES.set(texto, dados);
    if (CARTOES.size > 30) CARTOES.delete(CARTOES.keys().next().value);
    return texto;
}

const itemDoCartao = (entry) => ({
    codigo: String(entry?.codigo || '').trim(),
    descricao: entry?.descricao || 'Item',
    quantidade: String(entry?.quantidade ?? '').trim(),
    // 22/12/2026: a quantidade na unidade do preço, para o cartão da saída escrever o valor (sem ela, o GALINT lê do texto).
    quantidade_base: Number.isFinite(Number(entry?.quantidade_base)) && entry?.quantidade_base !== null && entry?.quantidade_base !== '' ? Number(entry.quantidade_base) : null,
    ferramenta: Boolean(entry?.ferramenta),
    custodia: entry?.custodia || null,
});

async function urlDoCartao(dados) {
    try {
        const ApiService = require('../services/api').default; // tardio: evita importação circular
        const resposta = await ApiService.cartaoEmImagem(dados);
        return resposta?.success && resposta.url ? resposta.url : null;
    } catch (erro) {
        return null;
    }
}

function nowLabel() {
    const agora = new Date();
    const dois = (numero) => String(numero).padStart(2, '0');
    return `${dois(agora.getDate())}/${dois(agora.getMonth() + 1)}/${agora.getFullYear()} às ${dois(agora.getHours())}:${dois(agora.getMinutes())}`;
}

// *texto* do WhatsApp: sem sinais de formatação dentro e sem espaço nas pontas (senão o negrito não pega).
export function negrito(texto) {
    const limpo = String(texto ?? '').replace(/[*_~`]/g, '').replace(/\s+/g, ' ').trim();
    return limpo ? `*${limpo}*` : '';
}

export function unitLabel(quantity, unit) {
    const base = String(unit || 'unidade').trim().toLowerCase() || 'unidade';
    if (Number(quantity) === 1) return base;
    if (base === 'unidade') return 'unidades';
    return base;
}

function linhasDoItem(entry) {
    const detalhe = [String(entry?.quantidade ?? '').trim(), entry?.custodia ? `custódia ${entry.custodia}` : '']
        .filter(Boolean).join(' · ');
    const linhas = [`${entry?.ferramenta ? '🔧' : '📦'} ${negrito(entry?.descricao || 'Item')}`];
    if (detalhe) linhas.push(`${RECUO}${detalhe}`);
    return linhas;
}

// quando (2.8.0): data e hora do movimento ("01/12/2026 às 08:57"), ao compartilhar de novo pelos Avisos;
// sem ela, vale a hora de agora (compartilhar na hora de registrar).
function rodape(linhas, registradoPor, quando = null) {
    linhas.push('', `🗓️ ${String(quando || '').trim() || nowLabel()}`);
    const quem = String(registradoPor || '').trim();
    if (quem) linhas.push(`✍️ Registrado por: ${quem}`);
}

// Uma mensagem para a saída inteira: um bloco por colaborador + local, a data e quem registrou uma vez só no fim.
// grupos: [{ retiradoPor, local, items: [{ descricao, quantidade (texto pronto), ferramenta, custodia }] }]
export function saidaMessage({ grupos, registradoPor, quando = null }) {
    const lista = (Array.isArray(grupos) ? grupos : []).filter((grupo) => Array.isArray(grupo?.items) && grupo.items.length);
    const todos = lista.flatMap((grupo) => grupo.items);
    const soFerramentas = todos.length > 0 && todos.every((entry) => entry?.ferramenta);
    const linhas = [soFerramentas ? `🔧 *RETIRADA DE ${todos.length === 1 ? 'FERRAMENTA' : 'FERRAMENTAS'}*` : '📤 *SAÍDA DE MATERIAL*'];
    lista.forEach((grupo) => {
        linhas.push('');
        if (grupo.retiradoPor) linhas.push(`👤 Colaborador: ${negrito(grupo.retiradoPor)}`);
        if (grupo.local) linhas.push(`📍 Local: ${negrito(grupo.local)}`);
        if (grupo.retiradoPor || grupo.local) linhas.push('');
        grupo.items.forEach((entry) => linhas.push(...linhasDoItem(entry)));
    });
    rodape(linhas, registradoPor, quando);
    return comCartao(linhas.join('\n'), {
        tipo: 'saida',
        grupos: lista.map((grupo) => ({ pessoa: grupo.retiradoPor || '', local: grupo.local || '', itens: grupo.items.map(itemDoCartao) })),
        quando,
        registrado_por: registradoPor || '',
    });
}

// Retirada de um colaborador (tela antiga de Retirada). `custodia` vale para as ferramentas.
export function withdrawalMessage({ items, retiradoPor, local, custodia, registradoPor }) {
    const lista = (Array.isArray(items) ? items : []).map((entry) => ({
        ...entry,
        custodia: entry?.custodia ?? (entry?.ferramenta ? custodia : null),
    }));
    return saidaMessage({ grupos: [{ retiradoPor, local, items: lista }], registradoPor });
}

export function returnMessage({ codigo, descricao, quantidade, devolvidoPor, ferramenta, registradoPor, quando = null }) {
    const linhas = [ferramenta ? '🔧 *DEVOLUÇÃO DE FERRAMENTA*' : '📥 *DEVOLUÇÃO DE MATERIAL*', ''];
    if (devolvidoPor) linhas.push(`👤 Colaborador: ${negrito(devolvidoPor)}`, '');
    linhas.push(...linhasDoItem({ descricao, quantidade, ferramenta }));
    rodape(linhas, registradoPor, quando);
    return comCartao(linhas.join('\n'), {
        tipo: 'devolucao',
        grupos: [{ pessoa: devolvidoPor || '', local: '', itens: [itemDoCartao({ codigo, descricao, quantidade, ferramenta })] }],
        quando,
        registrado_por: registradoPor || '',
    });
}

// 2.8.2: devolução de vários itens de uma vez, um bloco por colaborador (como a saída).
// grupos: [{ devolvidoPor, items: [{ descricao, quantidade (texto pronto), ferramenta }] }]
export function returnManyMessage({ grupos, registradoPor, quando = null }) {
    const lista = (Array.isArray(grupos) ? grupos : []).filter((grupo) => Array.isArray(grupo?.items) && grupo.items.length);
    const todos = lista.flatMap((grupo) => grupo.items);
    const soFerramentas = todos.length > 0 && todos.every((entry) => entry?.ferramenta);
    const linhas = [soFerramentas ? `🔧 *DEVOLUÇÃO DE ${todos.length === 1 ? 'FERRAMENTA' : 'FERRAMENTAS'}*` : '📥 *DEVOLUÇÃO DE MATERIAL*'];
    lista.forEach((grupo) => {
        linhas.push('');
        if (grupo.devolvidoPor) linhas.push(`👤 Colaborador: ${negrito(grupo.devolvidoPor)}`, '');
        grupo.items.forEach((entry) => linhas.push(...linhasDoItem(entry)));
    });
    rodape(linhas, registradoPor, quando);
    return comCartao(linhas.join('\n'), {
        tipo: 'devolucao',
        grupos: lista.map((grupo) => ({ pessoa: grupo.devolvidoPor || '', local: '', itens: grupo.items.map(itemDoCartao) })),
        quando,
        registrado_por: registradoPor || '',
    });
}

// 2.8.0: texto do compartilhamento de um aviso, a partir do que /notifications/inbox/<id>/compartilhar devolve.
export function avisoMessage(conteudo) {
    if (conteudo?.tipo === 'devolucao') {
        return returnMessage({ ...(conteudo.devolucao || {}), quando: conteudo.quando });
    }
    // devolução de várias ferramentas de uma vez (card de Custódia Diária): uma imagem só, um bloco por colaborador.
    if (conteudo?.tipo === 'devolucao_lote') {
        return returnManyMessage({ grupos: conteudo?.grupos, quando: conteudo?.quando });
    }
    return saidaMessage({ grupos: conteudo?.grupos, quando: conteudo?.quando });
}

// photoUrl: endereço completo da foto do item (http://servidor/static/...), ou vazio.
// photoUrls (2.5.0): várias fotos numa mensagem só (saída de vários itens), com o texto junto.
export async function shareOnWhatsApp(text, photoUrl = null, photoUrls = null) {
    const message = String(text || '');
    const nativeShare = NativeModules?.GalintShare;
    // 2.9.1: saída, retirada e devolução vão como o cartão em imagem, só a imagem.
    const cartao = CARTOES.get(message);
    if (cartao && nativeShare?.shareToWhatsApp) {
        const url = await urlDoCartao(cartao);
        if (url) {
            try {
                await nativeShare.shareToWhatsApp('', url);
                return true;
            } catch (error) {
                // segue para o texto com as fotos
            }
        }
    }
    const fotos = Array.isArray(photoUrls) ? photoUrls.filter(Boolean) : [];
    if (fotos.length > 1 && nativeShare?.shareManyToWhatsApp) {
        try {
            await nativeShare.shareManyToWhatsApp(message, fotos);
            return true;
        } catch (error) {
            // segue para uma foto só
        }
    }
    if (nativeShare?.shareToWhatsApp) {
        try {
            await nativeShare.shareToWhatsApp(message, photoUrl || null);
            return true;
        } catch (error) {
            // segue para o texto puro
        }
    }
    try {
        await Linking.openURL(`whatsapp://send?text=${encodeURIComponent(message)}`);
        return true;
    } catch (error) {
        try {
            await Share.share({ message });
            return true;
        } catch (shareError) {
            return false;
        }
    }
}
