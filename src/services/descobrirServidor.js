// Reencontrar o GALINT quando o endereço em uso para de responder (2.7.7).
// Pedidos do usuário em 01/12/2026:
//   "quando a porta do servidor mudar por algum motivo, já altere automático no APK";
//   "quando o APK perder rede (internet móvel), ele vai acessar o servidor via Wi-Fi, que está na mesma rede: um
//   mecanismo de troca automática assim que o serviço perder contato com o servidor (silenciosamente), em
//   10.0.0.245:5000, que é o endereço local do servidor".
//
// Endereços do mesmo GALINT, na ordem de tentativa:
//   1. a rede local: 10.0.0.245:5000 e o que o próprio GALINT informou por último (/api/mobile/servidor, guardado no
//      celular; muda se a porta ou o IP mudarem);
//   2. o publicado: https://galint-almoxarifado.com.br (pela Cloudflare, sem porta).
import axios from 'axios';
import AsyncStorage from '@react-native-async-storage/async-storage';

export const ENDERECO_PUBLICO = 'https://galint-almoxarifado.com.br';
export const ENDERECO_REDE = 'http://10.0.0.245:5000';
const CHAVE_REDE = 'galint_enderecos_rede';

export async function responde(base, espera = 4000) {
    if (!base) return false;
    try {
        const resposta = await axios.get(`${base}/api/mobile/health`, { timeout: espera });
        return resposta.status === 200;
    } catch (erro) {
        return false;
    }
}

async function enderecosDaRede() {
    let guardados = [];
    try {
        guardados = JSON.parse((await AsyncStorage.getItem(CHAVE_REDE)) || '[]');
    } catch (erro) {
        guardados = [];
    }
    return [...new Set([...(Array.isArray(guardados) ? guardados : []), ENDERECO_REDE])];
}

// Pergunta ao GALINT (pelo endereço que respondeu) onde ele está na rede local agora, e guarda.
export async function guardarEnderecosDaRede(base) {
    try {
        const resposta = await axios.get(`${base}/api/mobile/servidor`, { timeout: 5000 });
        const rede = Array.isArray(resposta.data?.rede) ? resposta.data.rede.filter((u) => /^https?:\/\//.test(String(u))) : [];
        if (rede.length) await AsyncStorage.setItem(CHAVE_REDE, JSON.stringify(rede));
    } catch (erro) {
        // GALINT sem a rota (antes de religar) ou sem resposta: fica o que já estava guardado
    }
}

export function eRedeLocal(base) {
    return /^http:\/\/(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(String(base || ''));
}

// O endereço do GALINT que responde agora, diferente de `atual` (o que falhou), ou null.
// `preferirRede`: no Wi-Fi, a rede local primeiro (mais rápida); sem ela, o publicado.
export async function reencontrarServidor(atual, { preferirRede = true } = {}) {
    const rede = await enderecosDaRede();
    const ordem = preferirRede ? [...rede, ENDERECO_PUBLICO] : [ENDERECO_PUBLICO, ...rede];
    for (const base of ordem) {
        if (!base || base === atual) continue;
        if (await responde(base, eRedeLocal(base) ? 2500 : 6000)) {
            guardarEnderecosDaRede(base);
            return base;
        }
    }
    return null;
}
