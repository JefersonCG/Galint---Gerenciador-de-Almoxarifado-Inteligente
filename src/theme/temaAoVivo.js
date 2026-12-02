// A cor do app acompanha a Aparência do site sem precisar fechar o app (2.8.0). Pedido do usuário em 01/12/2026:
// "mudei a aparência do GALINT direto no sistema, e o app mudar também junto, a cor. Tem como?"
//
// Cada tela monta seus estilos uma vez, ao ser carregada (StyleSheet.create no topo do arquivo), então trocar a
// cor com o app aberto exige recarregá-lo. Aqui:
// - quando o app volta para a frente e a cada minuto com ele aberto, pergunta /api/mobile/tema;
// - se as cores mudaram, guarda o tema novo (vale já na recarga) e recarrega o app (expo-updates);
// - só recarrega numa tela segura (início, entrada, menu): no meio de uma retirada ou devolução espera a pessoa
//   voltar ao início, para não perder o que estava sendo preenchido.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { AppState } from 'react-native';
import * as Updates from 'expo-updates';

import ApiService from '../services/api';
import { currentThemeSignature, saveServerTheme, themeSignature } from './heroTheme';

const TELAS_SEGURAS = new Set(['Estoque', 'Login', 'Menu']);
const INTERVALO_MS = 60 * 1000;
// Tema para o qual o app já recarregou: se depois da recarga a cor ainda não pegou (tema não gravado no
// celular), não recarrega de novo para o mesmo tema; ele vale na próxima abertura. Evita recarregar sem fim.
const ULTIMA_RECARGA = 'galint_tema_ultima_recarga';

export function startLiveTheme(navigationRef) {
    let pendente = null; // assinatura do tema novo esperando uma tela segura
    let conferindo = false;
    let recarregando = false;

    const telaAtual = () => (navigationRef.isReady() ? navigationRef.getCurrentRoute()?.name : null);
    const naTelaSegura = () => {
        const rota = telaAtual();
        return !rota || TELAS_SEGURAS.has(rota);
    };

    async function recarregar() {
        if (recarregando || !pendente) return;
        recarregando = true;
        try {
            await AsyncStorage.setItem(ULTIMA_RECARGA, pendente);
            await Updates.reloadAsync();
        } catch (error) {
            // Sem expo-updates ativo (modo de desenvolvimento): o tema novo vale na próxima abertura.
            recarregando = false;
        }
    }

    async function conferir() {
        if (conferindo || recarregando) return;
        conferindo = true;
        try {
            const config = await ApiService.loadSavedConfig();
            if (!config) return;
            const resposta = await ApiService.getTema();
            if (!resposta?.success) return;
            const alvo = themeSignature(resposta.tema);
            if (alvo === currentThemeSignature()) {
                pendente = null;
                return;
            }
            await saveServerTheme(resposta.tema);
            if ((await AsyncStorage.getItem(ULTIMA_RECARGA)) === alvo) return;
            pendente = alvo;
            if (naTelaSegura()) await recarregar();
        } catch (error) {
            // sem servidor agora: confere de novo no próximo ciclo
        } finally {
            conferindo = false;
        }
    }

    const assinaturaApp = AppState.addEventListener('change', (estado) => {
        if (estado === 'active') conferir();
    });
    const relogio = setInterval(() => {
        if (AppState.currentState === 'active') conferir();
    }, INTERVALO_MS);
    // Tema novo esperando: recarrega assim que a pessoa voltar a uma tela segura.
    const pararNavegacao = navigationRef.addListener
        ? navigationRef.addListener('state', () => {
            if (pendente && naTelaSegura()) recarregar();
        })
        : null;

    return () => {
        assinaturaApp.remove();
        clearInterval(relogio);
        if (typeof pararNavegacao === 'function') pararNavegacao();
    };
}
