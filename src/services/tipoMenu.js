// Tipo de menu do app (2.9.5, 03/12/2026): semicírculo (MenuRadial) ou três traços (☰ da tela inicial).
// Pedido do usuário: "no APK quero que coloque nos menus a opção de escolher o semicírculo e o três traços, no caso é um
// toggle". Um ou outro aparece; a escolha fica guardada no celular e vale na hora para as duas telas (MenuRadial e
// EstoqueScreen), que ouvem a mudança. Sem escolha guardada, vale o semicírculo.
import { useEffect, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';

const CHAVE = 'galint_tipo_menu_v1';
export const SEMICIRCULO = 'semicirculo';
export const TRACOS = 'tracos';

let atual = SEMICIRCULO;
let carregado = false;
const ouvintes = new Set();

const avisar = () => ouvintes.forEach((ouvinte) => ouvinte(atual));

export async function carregarTipoMenu() {
    if (carregado) return atual;
    try {
        const salvo = await AsyncStorage.getItem(CHAVE);
        atual = salvo === TRACOS ? TRACOS : SEMICIRCULO;
    } catch (erro) {
        atual = SEMICIRCULO;
    }
    carregado = true;
    avisar();
    return atual;
}

export async function definirTipoMenu(tipo) {
    atual = tipo === TRACOS ? TRACOS : SEMICIRCULO;
    carregado = true;
    avisar();
    try {
        await AsyncStorage.setItem(CHAVE, atual);
    } catch (erro) {
        // sem armazenamento: vale até fechar o app
    }
}

export function useTipoMenu() {
    const [tipo, setTipo] = useState(atual);
    useEffect(() => {
        ouvintes.add(setTipo);
        carregarTipoMenu().then(setTipo);
        return () => {
            ouvintes.delete(setTipo);
        };
    }, []);
    return tipo;
}
