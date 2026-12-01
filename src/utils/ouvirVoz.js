// Janela de voz do Google (módulo nativo GalintVoz.ouvir), usada pelo 🎤 das telas e da câmera.
// 2.7.2: a escuta própria da 2.7.1 (janela "Ouvindo…" do app) foi desfeita. Pedido do usuário em 27/11/2026: "esse
// modal do microfone está horrível, muito grande, exagerado, não está ouvindo com facilidade, tem atraso no ouvir,
// está um modal muito baixo; deixe o que era pelo Google".
//
// 2.7.4: continuar a fala. Pedido do usuário em 01/12/2026: "o tempo do microfone do Google é muito curto, fico 2
// segundos sem falar e ele já transcreve o texto; tem como aumentar para 3 ou 4 segundos sem mudar como daquela última
// vez?". A janela do Google não deixa o app escolher a pausa (o pedido de 3,5 s da 2.7.2 é ignorado). Escolha dele:
// quando a retirada chega sem o local ("Retirada PU40 Branco"), a MESMA janela do Google abre de novo para ele
// continuar ("Lorran bloco 3 1003") e o app junta as partes. Até 2 vezes; tocar fora da janela encerra com o que já
// foi dito.
import { Alert, NativeModules } from 'react-native';

import { interpretarComando } from './buscaFalada';
import { pessoasParaVoz } from '../services/pessoasVoz';

const MAIS_VEZES = 2;

async function abrirJanela(voz, aviso) {
    const frases = await voz.ouvir(aviso);
    return Array.isArray(frases) ? String(frases[0] || '').trim() : '';
}

// Retirada com material e sem o local: falta continuar. A 1ª conta (sem a lista de pessoas) evita buscar a lista
// quando a frase nem é uma retirada.
async function faltaOLocal(frase, acaoPadrao) {
    const rapido = interpretarComando(frase, { acaoPadrao });
    if (rapido.acao !== 'retirada' || !rapido.material) return false;
    const pedido = interpretarComando(frase, { pessoas: await pessoasParaVoz().catch(() => []), acaoPadrao });
    return pedido.acao === 'retirada' && Boolean(pedido.material) && !pedido.local;
}

// A frase mais provável, ou '' (cancelou, não entendeu ou o celular não tem o reconhecimento de voz).
// `continuar: false` desliga a janela de continuação (a câmera e a Retirada com o local já preenchido);
// `acaoPadrao: 'retirada'` (tela de Retirada) vale para a frase sem a palavra "retirada".
export async function ouvirVoz({ continuar = true, acaoPadrao = null } = {}) {
    const voz = NativeModules?.GalintVoz;
    if (!voz?.ouvir) {
        Alert.alert('Voz', 'Atualize o app para falar o material.');
        return '';
    }
    let frase = '';
    try {
        frase = await abrirJanela(voz, 'Fale o material ou o código');
    } catch (erro) {
        if (erro?.code === 'sem_voz') Alert.alert('Voz', erro.message || 'Este celular não tem o reconhecimento de voz.');
        return '';
    }
    if (!continuar) return frase;
    for (let vez = 0; vez < MAIS_VEZES && frase; vez += 1) {
        if (!(await faltaOLocal(frase, acaoPadrao).catch(() => false))) break;
        let resto = '';
        try {
            resto = await abrirJanela(voz, 'Continue');
        } catch (erro) {
            resto = '';
        }
        if (!resto) break; // tocou fora, não falou ou não entendeu: segue com o que já foi dito
        frase = `${frase} ${resto}`;
    }
    return frase;
}
