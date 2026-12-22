// Devolução ao vivo no painel do site (2.11.5, 22/12/2026). Pedido do usuário: "quando começas a realizarmos a
// retirada ou devolução a tela do web escurecer abrir um modal ... mostrando o que estou retirado o nome do colaborador
// e tudo". Na devolução o site só mostra (não mexe nem registra), então aqui só há envio: sem consulta e sem trava.
// O estado é o mesmo da Retirada (services/retirada_assistida.py do GALINT), com tipo "devolucao".
import { useCallback, useEffect, useRef } from 'react';

import ApiService from './api';

const VAZIO = { tipo: 'devolucao', grupos: [], atual: { retirante: null, local: '' }, digitando: null };

function enviar(estado, corpo, motivo = null) {
    estado.fila = estado.fila.then(async () => {
        if (ApiService.assistidaDesligada) return;
        const texto = JSON.stringify(corpo);
        if (!motivo && texto === estado.enviado) return;
        // Sem `base`: o site não mexe na devolução, então não há o que conferir.
        const r = await ApiService.assistidaGravar({ autor: estado.autor, estado: corpo, motivo });
        if (r && typeof r.versao === 'number' && r.success !== false) estado.enviado = texto;
    }).catch(() => {});
    return estado.fila;
}

// Uma linha da devolução no formato do painel: `quantidade` já na unidade do servidor (litro, metro, unidade).
export function linhaDevolucao({ id, codigo, descricao, categoria, unidade, quantidade, foto_url }) {
    const numero = Number(quantidade) || 0;
    return {
        id: String(id || codigo || ''),
        codigo: String(codigo || '').trim(),
        descricao: String(descricao || 'Item'),
        categoria: categoria || '',
        unidade: unidade || '',
        embalagem: '',
        fator: 0,
        modo: 'base',
        quantidade: numero,
        quantidade_base: numero,
        unidade_fracionada: null,
        tipo_custodia: null,
        foto_url: foto_url || null,
    };
}

// grupos: [{ matricula, nome, itens: [linhaDevolucao] }]; `atual`: quem devolve agora (aparece no alto do painel).
export function estadoDevolucao(grupos, atual = null) {
    const cheios = (grupos || []).filter((grupo) => grupo?.matricula && grupo.itens?.length);
    if (!cheios.length) return null;
    const quem = atual?.matricula ? atual : cheios[0];
    return {
        tipo: 'devolucao',
        grupos: cheios.map((grupo) => ({
            id: `${grupo.matricula}::`, matricula: grupo.matricula, nome: grupo.nome || '', cargo: grupo.cargo || null, local: '', itens: grupo.itens,
        })),
        atual: { retirante: { matricula: quem.matricula, nome: quem.nome || '', cargo: quem.cargo || null }, local: '' },
        digitando: null,
    };
}

// `corpo`: o estado para o painel (null = nada a mostrar). Devolve `registrada()`, para chamar depois de registrar:
// o painel mostra "DEVOLUÇÃO REGISTRADA NO APP" e fecha. Saindo da tela sem registrar, o painel fecha.
export function useAssistidaDevolucao(corpo) {
    const ref = useRef(null);
    if (!ref.current) {
        ref.current = {
            autor: `app-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
            enviado: JSON.stringify(VAZIO), // abrir a tela não mexe no painel (nem numa retirada que esteja nele)
            fila: Promise.resolve(),
            mexeu: false,
        };
    }
    const texto = JSON.stringify(corpo || VAZIO);
    useEffect(() => {
        if (ApiService.assistidaDesligada || texto === ref.current.enviado) return undefined;
        const timer = setTimeout(() => {
            ref.current.mexeu = true;
            enviar(ref.current, JSON.parse(texto));
        }, 300);
        return () => clearTimeout(timer);
    }, [texto]);
    useEffect(() => () => {
        if (ref.current.mexeu) enviar(ref.current, VAZIO);
    }, []);
    return useCallback(() => {
        if (!ref.current.mexeu) return Promise.resolve(); // o painel nem chegou a abrir
        ref.current.mexeu = false;
        return enviar(ref.current, VAZIO, 'registrada');
    }, []);
}
