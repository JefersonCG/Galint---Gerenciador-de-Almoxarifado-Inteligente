// Movimento de material. Pedido do usuário em 21/11/2026: no menu ☰, um item só para as
// movimentações. Na 2.2.0 eram as quatro abas do site; na 2.2.1 ficaram duas (segundo pedido do
// mesmo dia): Retirada, com materiais e ferramentas juntos (a tela de retirada reconhece a
// ferramenta pela categoria e pede a custódia), e Devolução. Fracionados saíram do app e ficam só
// no site. A custódia do dia, que ficava em "Consultar estoque" (removido), mora na aba Devolução
// e só é carregada quando ela está aberta (o servidor leva alguns segundos).
// 2.4.0 (25/11/2026): "Vários itens" virou "Fila de saída" (FilaSaidaScreen), a fila do site por
// colaborador, guardada no celular; o cartão mostra quantos itens esperam a saída.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Keyboard, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useFocusEffect } from '@react-navigation/native';

import TextInput from '../components/UpperTextInput';
import BotaoVoz from '../components/BotaoVoz';
import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import DailyCustodyPanel from '../components/DailyCustodyPanel';
import DoneModal from '../components/DoneModal';
import { returnManyMessage } from '../utils/shareWhatsApp';
import { contarFila } from '../services/filaSaida';
import { listarTodosItens } from '../services/localDb';
import { pessoasParaVoz } from '../services/pessoasVoz';
import { acharPessoa, buscarComNota, buscarMaterial, interpretarComando } from '../utils/buscaFalada';
import { pessoasPeloTexto, rotuloDoDia } from '../utils/pessoaDigitada';
import { resolvePhotoUri } from '../components/StockCountPanel';
import FotoItem from '../components/FotoItem';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';

// ---------- Saídas de hoje na Devolução (2.7.5) ----------
// Pedido do usuário em 01/12/2026: "quando dermos um comando de devolução de qualquer material, quero que apareça a
// lista de todos os materiais que saíram no dia corrente; então eu escolho e dou a devolução". A lista vem de
// /api/mobile/saidas/hoje; o toque abre a Devolver com o item e quem retirou. A devolução falada não abre mais
// direto: o que bate com o material (e com a pessoa) dito sobe na lista, marcado, e a pessoa escolhe.
const bateMaterial = (linha, texto) => buscarComNota([{ codigo_barras: linha.codigo, descricao: linha.descricao }], texto, { limite: 1 }).length > 0;
const batePessoa = (linha, texto) => Boolean(linha.nome) && acharPessoa([{ nome: linha.nome, matricula: linha.matricula }], texto).candidatos.length > 0;

const TAB_KEY = 'galint_movimento_aba';
const TABS = [
    { key: 'retirada', icon: '📤', label: 'Retirada' },
    { key: 'devolucao', icon: '📥', label: 'Devolução' },
];
const EMPTY_SUMMARY = { employees: 0, tools: 0, overdue: 0 };

// 2.5.0 (26/11/2026): Retirada e Devolução viraram dois itens do menu. A Retirada é a FilaSaidaScreen (uma ou
// várias de uma vez); a Devolução é esta tela fixa na aba Devolução (rota "Devolucao", params.fixo): ler o
// código de um item ou dar baixa em várias ferramentas da custódia do dia, sem textos explicativos.
// 2.6.2 (27/11/2026), pedido do usuário: "remove essas informações de custódia daqui, deixe limpo". A Devolução fica
// com "Ler código" e "Código, nome ou 🎤" (a mesma busca da Retirada; "por Júlio furadeira" leva quem devolve).
// Com quem está cada ferramenta: comando "custódia" (tela Custodia). A baixa em várias ferramentas segue no site.
// 2.7.5 (01/12/2026): embaixo da busca, "Saíram hoje" (todas as saídas do dia); o toque abre a devolução com o item e
// quem retirou, e a devolução falada (aqui, na tela inicial ou na câmera) mostra essa lista em vez de abrir direto.
export default function MovimentoScreen({ navigation, route }) {
    const user = route?.params?.user || null;
    const fixo = route?.params?.fixo === true;
    const [tab, setTab] = useState(route?.params?.tab || 'retirada');
    const [custody, setCustody] = useState({ visible: true, loading: false, groups: [], summary: EMPTY_SUMMARY, message: '' });
    const [returning, setReturning] = useState(false);
    const [done, setDone] = useState(null); // janela de conclusão com a imagem única das devoluções (2.10.0)
    const [limpeza, setLimpeza] = useState(0); // muda depois de cada baixa: limpa a seleção da custódia
    const [busca, setBusca] = useState('');
    const [sugestoes, setSugestoes] = useState([]);
    const [abrindo, setAbrindo] = useState(false);
    const fala = useRef(null); // quantidade e quem devolve ditos no 🎤, à espera do item tocado na lista
    const [hoje, setHoje] = useState({ carregando: false, linhas: [], aviso: '' });
    const [destaque, setDestaque] = useState(null); // { material, pessoa } da devolução falada
    // 2.8.2 (02/12/2026, "PRECISO QUE DÊ PARA SELECIONAR MAIS DE 1 ITEM POR VEZ PARA DEVOLUÇÃO"): ids das saídas marcadas
    // em "Saíram hoje"; null = sem marcação (o toque abre a Devolver de um item, como antes).
    // 2.9.8 (08/12/2026, "as devoluções, quando eram realizadas via apk, ficavam opacas e inselecionáveis... e não fica
    // mais"): a saída que já voltou (pendente === false, conta do servidor por saída) fica opaca, com a hora da devolução,
    // e não abre nada no toque (antes só o toque longo era barrado: a LUMINÁRIA do RAIMUNDO foi devolvida duas vezes).
    const [marcadas, setMarcadas] = useState(null);

    // 2.12.0 (23/12/2026, pedido do usuário): "quando digitarmos o nome do colaborador vai aparecer a lista de todos os
    // itens que ele retirou, de todos do dia e dos dias anteriores, com a opção de selecionar para entrar na lista de
    // devolução, e assim dá uma devolução unica do colaborador". O nome digitado (utils/pessoaDigitada) abre as saídas
    // dele por dia (/api/mobile/saidas/colaborador), já com a seleção ligada; "Devolver N itens" leva à DevolverVarios.
    // Quem não é administrador/gerente só acha a si mesmo. GALINT sem a rota (404): fica a lista de hoje, como antes.
    const podeEscolher = Boolean(user?.is_admin || user?.is_manager || String(user?.cargo || '').toLowerCase().includes('gerente'));
    const [pessoas, setPessoas] = useState([]);
    const [pessoa, setPessoa] = useState(null); // { matricula, nome }
    const [daPessoa, setDaPessoa] = useState({ carregando: false, linhas: [], mais: false, antes: null, aviso: '' });
    const semRotaColaborador = useRef(false);
    const pedidoDaPessoa = useRef(null); // matrícula do último pedido: resposta de outra pessoa é descartada
    const pessoaAberta = useRef(null); // a mesma pessoa, para recarregar ao voltar da devolução

    const carregarHoje = useCallback(async () => {
        setHoje((atual) => ({ ...atual, carregando: true }));
        const resultado = await ApiService.getSaidasHoje();
        const linhas = resultado?.success && Array.isArray(resultado.data) ? resultado.data : [];
        setHoje({ carregando: false, linhas, aviso: resultado?.success ? '' : (resultado?.message || '') });
        return linhas;
    }, []);

    useFocusEffect(
        useCallback(() => {
            if (fixo) carregarHoje();
            return undefined;
        }, [carregarHoje, fixo])
    );

    const carregarDaPessoa = useCallback(async (quem, antes = null) => {
        if (!quem?.matricula) return;
        pedidoDaPessoa.current = quem.matricula;
        setDaPessoa((atual) => ({ ...(antes ? atual : { linhas: [], mais: false, antes: null }), carregando: true, aviso: '' }));
        const resultado = await ApiService.getSaidasDoColaborador(quem.matricula, antes);
        if (pedidoDaPessoa.current !== quem.matricula) return;
        if (resultado?.semRota) {
            semRotaColaborador.current = true;
            setPessoa(null);
            return;
        }
        if (!resultado?.success) {
            setDaPessoa((atual) => ({ ...atual, carregando: false, aviso: resultado?.message || 'Sem resposta do servidor.' }));
            return;
        }
        const novas = Array.isArray(resultado.data) ? resultado.data : [];
        setDaPessoa((atual) => {
            const vistas = new Set(antes ? atual.linhas.map((linha) => linha.id) : []);
            return {
                carregando: false,
                linhas: antes ? [...atual.linhas, ...novas.filter((linha) => !vistas.has(linha.id))] : novas,
                mais: Boolean(resultado.mais),
                antes: resultado.antes || null,
                aviso: '',
            };
        });
    }, []);

    useFocusEffect(
        useCallback(() => {
            if (fixo) pessoasParaVoz().then((lista) => setPessoas(Array.isArray(lista) ? lista : [])).catch(() => {});
            // Voltando da devolução, a lista do colaborador recarrega (o que voltou fica opaco) e a seleção religa.
            if (fixo && pessoaAberta.current) {
                setMarcadas([]);
                carregarDaPessoa(pessoaAberta.current);
            }
            return undefined;
        }, [carregarDaPessoa, fixo])
    );

    const candidatos = useMemo(() => {
        if (!fixo || semRotaColaborador.current) return [];
        const achados = pessoasPeloTexto(pessoas, busca);
        if (podeEscolher) return achados;
        const minha = String(user?.matricula || '').trim();
        return achados.filter((achado) => String(achado?.matricula || '').trim() === minha);
    }, [busca, fixo, pessoas, podeEscolher, user]);

    // Um nome só: abre direto. Vários (duas GLÁUCIAs): a pessoa toca no nome. O texto deixou de bater: volta a busca.
    useEffect(() => {
        if (candidatos.length === 1) {
            if (candidatos[0].matricula !== pessoa?.matricula) setPessoa({ matricula: candidatos[0].matricula, nome: candidatos[0].nome });
        } else if (pessoa && !candidatos.some((achado) => achado.matricula === pessoa.matricula)) {
            setPessoa(null);
        }
    }, [candidatos]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        pessoaAberta.current = pessoa;
        if (!pessoa) {
            pedidoDaPessoa.current = null;
            setDaPessoa({ carregando: false, linhas: [], mais: false, antes: null, aviso: '' });
            setMarcadas(null);
            return;
        }
        setMarcadas([]);
        carregarDaPessoa(pessoa);
    }, [pessoa?.matricula]); // eslint-disable-line react-hooks/exhaustive-deps

    // Com texto digitado, só as saídas que batem (material ou pessoa); com a fala, as que batem sobem.
    const linhasHoje = useMemo(() => {
        const texto = busca.trim();
        if (texto.length >= 2) return hoje.linhas.filter((linha) => bateMaterial(linha, texto) || batePessoa(linha, texto)).map((linha) => ({ linha, marcada: false }));
        const nota = (linha) => (destaque?.material && bateMaterial(linha, destaque.material) ? 2 : 0)
            + (destaque?.pessoa && batePessoa(linha, destaque.pessoa) ? 1 : 0);
        return hoje.linhas
            .map((linha, ordem) => ({ linha, ordem, pontos: destaque ? nota(linha) : 0 }))
            .sort((a, b) => b.pontos - a.pontos || a.ordem - b.ordem)
            .map(({ linha, pontos }) => ({ linha, marcada: pontos > 0 }));
    }, [busca, destaque, hoje.linhas]);

    useEffect(() => {
        if (route?.params?.tab) return;
        AsyncStorage.getItem(TAB_KEY)
            .then((saved) => {
                if (TABS.some((entry) => entry.key === saved)) setTab(saved);
            })
            .catch(() => {});
    }, [route?.params?.tab]);

    const chooseTab = useCallback((key) => {
        InactivityService.recordActivity();
        setTab(key);
        AsyncStorage.setItem(TAB_KEY, key).catch(() => {});
    }, []);

    const open = useCallback((screen, params = {}) => {
        InactivityService.recordActivity();
        navigation.navigate(screen, { user, ...params });
    }, [navigation, user]);

    const loadCustody = useCallback(async (silent = false) => {
        if (!silent) setCustody((current) => ({ ...current, loading: true }));
        const result = await ApiService.getDailyCustodyFeed();
        if (result?.success) {
            const payload = result.data || {};
            setCustody({
                visible: true,
                loading: false,
                groups: Array.isArray(payload.groups) ? payload.groups : [],
                summary: payload.summary || EMPTY_SUMMARY,
                message: '',
            });
            return;
        }
        setCustody({
            visible: Number(result?.status) !== 403, // sem permissão: a custódia some
            loading: false,
            groups: [],
            summary: EMPTY_SUMMARY,
            message: result?.message || 'Não foi possível carregar a custódia do dia agora.',
        });
    }, []);

    useFocusEffect(
        useCallback(() => {
            if (tab === 'devolucao' && !fixo) loadCustody(true);
            return undefined;
        }, [fixo, loadCustody, tab])
    );

    // Fila de saída guardada no celular (2.4.0): quantos itens esperam a saída.
    const [naFila, setNaFila] = useState(0);
    useFocusEffect(
        useCallback(() => {
            let ativo = true;
            contarFila(user).then((total) => {
                if (ativo) setNaFila(total);
            });
            return () => {
                ativo = false;
            };
        }, [user])
    );

    useEffect(() => {
        if (tab === 'devolucao' && !fixo) loadCustody(false);
    }, [fixo, loadCustody, tab]);

    // ---------- Devolução pela busca e pela voz (2.6.2) ----------
    useEffect(() => {
        const termo = busca.trim();
        if (termo.length < 2) {
            setSugestoes([]);
            return undefined;
        }
        const timer = setTimeout(() => {
            listarTodosItens().then((lista) => setSugestoes(buscarMaterial(lista, termo, { limite: 10 }))).catch(() => setSugestoes([]));
        }, 180);
        return () => clearTimeout(timer);
    }, [busca]);

    const abrirDevolucao = useCallback(async (entry) => {
        const codigo = String(entry?.codigo_barras || entry?.id || entry || '').trim();
        if (!codigo || abrindo) return;
        InactivityService.recordActivity();
        Keyboard.dismiss();
        setAbrindo(true);
        const item = await ApiService.buscarItemPorCodigo(codigo).catch(() => null);
        setAbrindo(false);
        if (!item) {
            Alert.alert('Não encontrado', ApiService.lastItemLookupFailure === 'network' ? 'Sem conexão com o servidor.' : `O código ${codigo} não está cadastrado.`);
            return;
        }
        const dito = fala.current || {};
        fala.current = null;
        setBusca('');
        setSugestoes([]);
        setDestaque(null);
        open('Devolver', { item, ...dito });
    }, [abrindo, open]);

    // Toque numa saída de hoje: a Devolver abre com o item e quem retirou (ou quem foi dito no 🎤).
    const abrirDaLista = useCallback(async (linha) => {
        if (!linha?.codigo || abrindo) return;
        InactivityService.recordActivity();
        Keyboard.dismiss();
        setAbrindo(true);
        const item = await ApiService.buscarItemPorCodigo(String(linha.codigo)).catch(() => null);
        setAbrindo(false);
        if (!item) {
            Alert.alert('Não encontrado', ApiService.lastItemLookupFailure === 'network' ? 'Sem conexão com o servidor.' : `O código ${linha.codigo} não está cadastrado.`);
            return;
        }
        const dito = fala.current || {};
        fala.current = null;
        setBusca('');
        setSugestoes([]);
        setDestaque(null);
        const pessoa = dito.pessoaFalada || linha.nome || null;
        open('Devolver', { item, ...dito, ...(pessoa ? { pessoaFalada: pessoa } : {}) });
    }, [abrindo, open]);

    const alternar = useCallback((linha) => {
        if (!linha || linha.pendente === false) return;
        InactivityService.recordActivity();
        Keyboard.dismiss();
        setMarcadas((atual) => {
            const lista = atual || [];
            const resto = lista.filter((id) => id !== linha.id);
            return resto.length === lista.length ? [...lista, linha.id] : resto;
        });
    }, []);

    const devolverMarcadas = useCallback(() => {
        const fonte = pessoa ? daPessoa.linhas : hoje.linhas;
        const escolhidas = fonte.filter((linha) => (marcadas || []).includes(linha.id));
        if (!escolhidas.length) return;
        setMarcadas(null);
        open('DevolverVarios', { linhas: escolhidas });
    }, [daPessoa.linhas, hoje.linhas, marcadas, open, pessoa]);

    const ouvirNaDevolucao = useCallback(async (frase) => {
        InactivityService.recordActivity();
        // 2.7.4: "furadeira Felipe" (material e depois quem devolve, sem "por") também vale nesta tela
        const pedido = interpretarComando(frase, { pessoas: await pessoasParaVoz(), acaoPadrao: 'devolucao' });
        fala.current = {
            ...(pedido.quantidade != null ? { quantidadeFalada: pedido.quantidade, modoFalado: pedido.modo } : {}),
            ...(pedido.pessoa ? { pessoaFalada: pedido.pessoa } : {}),
        };
        const material = String(pedido.material || '').trim();
        // 2.7.5: a lista das saídas de hoje aparece com o que bate em cima; a pessoa escolhe (sem abrir direto).
        setBusca('');
        setDestaque({ material, pessoa: pedido.pessoa || '' });
        const linhas = await carregarHoje();
        // O material não saiu hoje: a busca no estoque mostra as sugestões para escolher.
        if (material && !linhas.some((linha) => bateMaterial(linha, material))) setBusca(material);
    }, [carregarHoje]);

    // 2.7.1: fala dita no 🎤 da câmera ("Ler código" → Falar) volta para cá e segue o mesmo caminho.
    const falaRecebida = route?.params?.falaRecebida || '';
    const falaId = route?.params?.falaId || 0;
    useEffect(() => {
        if (!falaRecebida) return;
        navigation.setParams({ falaRecebida: null, falaId: null });
        ouvirNaDevolucao(falaRecebida);
    }, [falaId]); // eslint-disable-line react-hooks/exhaustive-deps

    const executeReturn = useCallback(async (entries) => {
        // 2.10.0: a baixa de várias ferramentas do card de Custódia Diária vai numa chamada só (uma notificação no 🔔) e
        // termina numa imagem única das devoluções, agrupada por colaborador, para mandar no WhatsApp.
        const lista = Array.isArray(entries) ? entries.filter((entry) => entry?.group && entry?.item) : [];
        if (!lista.length) return;
        setReturning(true);
        InactivityService.recordActivity();
        let resultado;
        try {
            resultado = await ApiService.returnDailyCustodyLote(lista.map((entry) => ({
                saida_id: entry.item?.saida_id || entry.item?.id || null,
                codigo: entry.item?.codigo,
                quantidade: entry.item?.quantidade || 1,
                descricao: entry.item?.descricao,
            })));
        } finally {
            setReturning(false);
        }
        setLimpeza((valor) => valor + 1);
        const linhas = Array.isArray(resultado?.resultados) ? resultado.resultados : [];
        const feitosIdx = new Set(linhas.filter((linha) => linha?.success).map((linha) => linha.index));
        const falhas = linhas.filter((linha) => linha && linha.success === false);
        if (resultado?.success || feitosIdx.size) loadCustody(true);
        if (!resultado?.success && !feitosIdx.size) {
            Alert.alert('Custódia do dia', resultado?.message || 'Não foi possível dar baixa.');
            return;
        }

        const porPessoa = new Map();
        lista.forEach((entry, indice) => {
            if (feitosIdx.size && !feitosIdx.has(indice + 1)) return; // index do servidor é 1-based, na ordem enviada
            const nome = entry.group?.usuario || entry.group?.matricula_full || 'Colaborador';
            if (!porPessoa.has(nome)) porPessoa.set(nome, []);
            porPessoa.get(nome).push({
                codigo: entry.item?.codigo,
                descricao: entry.item?.descricao || 'Ferramenta',
                quantidade: Number(entry.item?.quantidade) > 1 ? String(entry.item.quantidade) : '',
                ferramenta: true,
            });
        });
        const total = [...porPessoa.values()].reduce((soma, itens) => soma + itens.length, 0);
        const fotos = lista.map((entry) => resolvePhotoUri(entry.item)).filter(Boolean);
        setDone({
            title: total === 1 ? 'Devolução registrada' : `${total} devoluções registradas`,
            itemName: [...porPessoa.keys()].join(', '),
            summary: falhas.length ? `${total} devolvida(s) · ${falhas.length} com falha` : `${total} ferramenta(s)`,
            photoUri: fotos[0] || null,
            photoUris: fotos,
            message: returnManyMessage({
                grupos: [...porPessoa.entries()].map(([devolvidoPor, items]) => ({ devolvidoPor, items })),
                registradoPor: user?.nome,
            }),
            onFinish: () => setDone(null),
        });
    }, [loadCustody, user]);

    const confirmReturn = useCallback((entries, options = {}) => {
        const list = Array.isArray(entries) ? entries.filter((entry) => entry?.group && entry?.item) : [];
        if (!list.length) return;
        const who = options?.group?.usuario;
        const message = list.length === 1
            ? `Dar baixa de ${list[0].item?.descricao || 'esta ferramenta'}?`
            : `Dar baixa de ${list.length} ferramentas${who ? ` de ${who}` : ''}?`;
        Alert.alert('Dar baixa', message, [
            { text: 'Cancelar', style: 'cancel' },
            { text: 'Dar baixa', onPress: () => executeReturn(list) },
        ]);
    }, [executeReturn]);

    const action = (icon, title, hint, onPress, primary = false) => (
        <TouchableOpacity key={title} style={[styles.action, primary && styles.actionPrimary]} onPress={onPress} activeOpacity={0.85}>
            <Text style={styles.actionIcon}>{icon}</Text>
            <View style={styles.actionText}>
                <Text style={[styles.actionTitle, primary && styles.actionTitlePrimary]}>{title}</Text>
                {hint ? <Text style={[styles.actionHint, primary && styles.actionHintPrimary]}>{hint}</Text> : null}
            </View>
            <Text style={[styles.actionArrow, primary && styles.actionTitlePrimary]}>›</Text>
        </TouchableOpacity>
    );

    const linhaDaLista = (linha, marcada, comNome) => {
        const foto = resolvePhotoUri(linha);
        const voltou = linha.pendente === false;
        const escolhida = Boolean(marcadas && marcadas.includes(linha.id));
        return (
            <TouchableOpacity
                key={String(linha.id)}
                style={[styles.hojeLinha, marcada && styles.hojeLinhaMarcada, escolhida && styles.hojeLinhaEscolhida, voltou && styles.hojeLinhaVoltou]}
                onPress={() => (voltou ? null : marcadas ? alternar(linha) : abrirDaLista(linha))}
                disabled={voltou}
                onLongPress={() => (voltou ? null : alternar(linha))}
                delayLongPress={350}
                activeOpacity={0.8}
            >
                <FotoItem uri={foto} style={styles.hojeFoto} icone={linha.ferramenta ? '🔧' : '📦'} />
                <View style={styles.hojeTexto}>
                    <Text style={styles.listaNome} numberOfLines={2}>{linha.descricao}</Text>
                    <Text style={styles.hojeQtd} numberOfLines={1}>{linha.quantidade_texto}{voltou ? `  ✓ devolvido${linha.devolvida_as ? ` ${linha.devolvida_as}` : ''}` : ''}</Text>
                    <Text style={styles.listaDetalhe} numberOfLines={1}>
                        {[comNome ? linha.nome : null, linha.local, linha.hora].filter(Boolean).join(' • ')}
                    </Text>
                </View>
                {marcadas && !voltou ? (
                    <View style={[styles.caixa, escolhida && styles.caixaMarcada]}>
                        {escolhida ? <Text style={styles.caixaVisto}>✓</Text> : null}
                    </View>
                ) : null}
            </TouchableOpacity>
        );
    };

    return (
        <View style={styles.container}>
        <ScrollView style={styles.container} contentContainerStyle={[styles.content, marcadas?.length ? styles.contentComBarra : null]}>
            {fixo ? null : (
            <>
            <View style={styles.track} accessibilityRole="tablist">
                {TABS.map((entry) => {
                    const active = entry.key === tab;
                    return (
                        <TouchableOpacity
                            key={entry.key}
                            style={[styles.tab, active && styles.tabActive]}
                            onPress={() => chooseTab(entry.key)}
                            accessibilityRole="tab"
                            accessibilityState={{ selected: active }}
                            activeOpacity={0.85}
                        >
                            <Text style={styles.tabIcon}>{entry.icon}</Text>
                            <Text style={[styles.tabLabel, active && styles.tabLabelActive]} numberOfLines={1}>{entry.label}</Text>
                        </TouchableOpacity>
                    );
                })}
            </View>
            <View style={styles.tabsGap} />
            </>
            )}
            {tab === 'retirada' ? (
                <>
                    {action('📷', 'Ler código', 'Material ou ferramenta', () => open('Scanner', { mode: 'withdraw' }), true)}
                    {action(
                        '🧺',
                        'Fila de saída',
                        naFila ? `${naFila} ${naFila === 1 ? 'item esperando' : 'itens esperando'}` : 'Vários itens e colaboradores',
                        () => open('FilaSaida'),
                    )}
                </>
            ) : null}

            {tab === 'devolucao' ? (
                <>
                    {action('📷', 'Ler código', null, () => open('Scanner', { mode: 'return' }), true)}
                    {fixo ? (
                        <>
                            <View style={styles.codigoRow}>
                                <TextInput
                                    style={styles.input}
                                    value={busca}
                                    onChangeText={(texto) => { fala.current = null; setBusca(texto); }}
                                    placeholder="Código, nome ou 🎤"
                                    placeholderTextColor="#94a3b8"
                                    autoCorrect={false}
                                    returnKeyType="search"
                                    onSubmitEditing={() => {
                                        if (sugestoes.length === 1) abrirDevolucao(sugestoes[0]);
                                        else if (busca.trim() && !sugestoes.length) abrirDevolucao(busca.trim());
                                    }}
                                />
                                <BotaoVoz tamanho={54} onFala={ouvirNaDevolucao} />
                            </View>
                            {abrindo ? <ActivityIndicator color={heroPalette.primary} style={styles.abrindo} /> : null}
                            {!pessoa && candidatos.length > 1 ? (
                                <View style={styles.pessoasLinha}>
                                    {candidatos.map((achado) => (
                                        <TouchableOpacity
                                            key={String(achado.matricula)}
                                            style={styles.pessoaChip}
                                            onPress={() => {
                                                Keyboard.dismiss();
                                                setPessoa({ matricula: achado.matricula, nome: achado.nome });
                                            }}
                                            activeOpacity={0.85}
                                        >
                                            <Text style={styles.pessoaChipTexto} numberOfLines={1}>👤 {String(achado.nome || '').toUpperCase()}</Text>
                                        </TouchableOpacity>
                                    ))}
                                </View>
                            ) : null}
                            {sugestoes.length && !pessoa ? (
                                <View style={styles.lista}>
                                    {sugestoes.map((entry) => (
                                        <TouchableOpacity
                                            key={String(entry.codigo_barras || entry.id)}
                                            style={styles.listaLinha}
                                            onPress={() => abrirDevolucao(entry)}
                                            activeOpacity={0.8}
                                        >
                                            <Text style={styles.listaNome} numberOfLines={2}>{entry.descricao}</Text>
                                            <Text style={styles.listaDetalhe} numberOfLines={1}>{entry.codigo_barras || entry.id}</Text>
                                        </TouchableOpacity>
                                    ))}
                                </View>
                            ) : null}
                            {pessoa ? (
                                <View style={styles.hoje}>
                                    <View style={styles.hojeTopo}>
                                        <Text style={[styles.hojeTitulo, styles.pessoaTitulo]} numberOfLines={1}>👤 {String(pessoa.nome || '').toUpperCase()}</Text>
                                        <View style={styles.hojeAcoes}>
                                            {daPessoa.carregando && !daPessoa.linhas.length ? <ActivityIndicator size="small" color={heroPalette.primary} /> : (
                                                <Text style={styles.hojeTotal}>{daPessoa.linhas.length}{daPessoa.mais ? '+' : ''}</Text>
                                            )}
                                            <TouchableOpacity
                                                onPress={() => {
                                                    Keyboard.dismiss();
                                                    setBusca('');
                                                    setPessoa(null);
                                                }}
                                                style={styles.varios}
                                                hitSlop={8}
                                                accessibilityLabel="Fechar"
                                                activeOpacity={0.8}
                                            >
                                                <Text style={styles.variosTexto}>✕</Text>
                                            </TouchableOpacity>
                                        </View>
                                    </View>
                                    {daPessoa.aviso && !daPessoa.linhas.length ? <Text style={styles.hojeAviso}>{daPessoa.aviso}</Text> : null}
                                    {daPessoa.linhas.map((linha, indice) => {
                                        const dia = rotuloDoDia(linha.data);
                                        const novoDia = indice === 0 || dia !== rotuloDoDia(daPessoa.linhas[indice - 1].data);
                                        return (
                                            <React.Fragment key={String(linha.id)}>
                                                {novoDia && dia ? <Text style={styles.dia}>{dia}</Text> : null}
                                                {linhaDaLista(linha, false, false)}
                                            </React.Fragment>
                                        );
                                    })}
                                    {daPessoa.mais ? (
                                        <TouchableOpacity
                                            style={styles.maisAntigas}
                                            onPress={() => carregarDaPessoa(pessoa, daPessoa.antes)}
                                            disabled={daPessoa.carregando}
                                            activeOpacity={0.85}
                                        >
                                            {daPessoa.carregando ? <ActivityIndicator size="small" color={heroPalette.primary} /> : (
                                                <Text style={styles.maisAntigasTexto}>MAIS ANTIGAS</Text>
                                            )}
                                        </TouchableOpacity>
                                    ) : null}
                                </View>
                            ) : linhasHoje.length || hoje.carregando || hoje.aviso ? (
                                <View style={styles.hoje}>
                                    <View style={styles.hojeTopo}>
                                        <Text style={styles.hojeTitulo}>Saíram hoje</Text>
                                        <View style={styles.hojeAcoes}>
                                            {linhasHoje.some(({ linha }) => linha.pendente !== false) ? (
                                                <TouchableOpacity onPress={() => setMarcadas(marcadas ? null : [])} style={[styles.varios, marcadas && styles.variosAtivo]} activeOpacity={0.8}>
                                                    <Text style={[styles.variosTexto, marcadas && styles.variosTextoAtivo]}>{marcadas ? 'Cancelar' : '☑ Vários'}</Text>
                                                </TouchableOpacity>
                                            ) : null}
                                            {hoje.carregando ? <ActivityIndicator size="small" color={heroPalette.primary} /> : (
                                                <Text style={styles.hojeTotal}>{linhasHoje.length}</Text>
                                            )}
                                        </View>
                                    </View>
                                    {hoje.aviso && !linhasHoje.length ? <Text style={styles.hojeAviso}>{hoje.aviso}</Text> : null}
                                    {linhasHoje.map(({ linha, marcada }) => linhaDaLista(linha, marcada, true))}
                                </View>
                            ) : null}
                        </>
                    ) : custody.visible ? (
                        <View style={styles.custody}>
                            <DailyCustodyPanel
                                groups={custody.groups}
                                summary={custody.summary}
                                loading={custody.loading}
                                message={custody.message}
                                isReturning={returning}
                                onReload={() => loadCustody(false)}
                                onReturnSelectedPress={confirmReturn}
                                onReturnAllPress={confirmReturn}
                                resetKey={limpeza}
                            />
                        </View>
                    ) : null}
                </>
            ) : null}
        </ScrollView>
        {marcadas?.length ? (
            <View style={styles.barra}>
                <TouchableOpacity style={styles.barraBotao} onPress={devolverMarcadas} activeOpacity={0.85}>
                    <Text style={styles.barraTexto}>{marcadas.length === 1 ? 'Devolver 1 item' : `Devolver ${marcadas.length} itens`}</Text>
                </TouchableOpacity>
            </View>
        ) : null}
        <DoneModal done={done} />
        </View>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 40 },
    track: { flexDirection: 'row', backgroundColor: heroPalette.panel, borderRadius: 18, padding: 4, borderWidth: 1, borderColor: heroPalette.border },
    tab: { flex: 1, alignItems: 'center', paddingVertical: 10, borderRadius: 14 },
    tabActive: { backgroundColor: heroPalette.primaryStrong },
    tabIcon: { fontSize: 18 },
    tabLabel: { color: heroPalette.textSoft, fontSize: 14, fontWeight: '800', marginTop: 3 },
    tabLabelActive: { color: heroPalette.bg },
    tabsGap: { height: 16 },
    action: { flexDirection: 'row', alignItems: 'center', gap: 14, backgroundColor: heroPalette.panel, borderRadius: 18, padding: 16, borderWidth: 1, borderColor: heroPalette.border, marginBottom: 12, ...heroSoftShadow },
    actionPrimary: { backgroundColor: heroPalette.primaryStrong, borderColor: heroPalette.primaryStrong },
    actionIcon: { fontSize: 28 },
    actionText: { flex: 1 },
    actionTitle: { color: heroPalette.text, fontSize: 17, fontWeight: '800' },
    actionTitlePrimary: { color: heroPalette.bg },
    actionHint: { color: heroPalette.textMuted, fontSize: 13, marginTop: 2 },
    actionHintPrimary: { color: heroPalette.bg, opacity: 0.8 },
    actionArrow: { color: heroPalette.textMuted, fontSize: 26, fontWeight: '300' },
    custody: { marginTop: 6 },
    codigoRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
    input: { flex: 1, backgroundColor: '#fff', color: '#0f172a', borderRadius: 14, paddingHorizontal: 16, height: 54, fontSize: 16, fontWeight: '700' },
    abrindo: { marginTop: 12 },
    lista: { marginTop: 8, borderRadius: 12, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, overflow: 'hidden' },
    listaLinha: { paddingHorizontal: 14, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: heroPalette.border },
    listaNome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    listaDetalhe: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    hoje: { marginTop: 16 },
    hojeTopo: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 },
    hojeTitulo: { color: heroPalette.text, fontSize: 16, fontWeight: '800' },
    hojeTotal: { color: heroPalette.textMuted, fontSize: 14, fontWeight: '800' },
    hojeAviso: { color: heroPalette.textMuted, fontSize: 13 },
    hojeLinha: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: heroPalette.panel, borderRadius: 14, padding: 10, marginBottom: 8, borderWidth: 1, borderColor: heroPalette.border },
    hojeLinhaMarcada: { borderColor: heroPalette.primary, borderWidth: 2 },
    hojeLinhaVoltou: { opacity: 0.5 },
    hojeFoto: { width: 52, height: 52, borderRadius: 10, backgroundColor: '#fff' },
    hojeSemFoto: { alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.border },
    hojeSemFotoIcone: { fontSize: 24 },
    hojeTexto: { flex: 1 },
    hojeQtd: { color: heroPalette.primary, fontSize: 14, fontWeight: '800', marginTop: 2 },
    // 2.8.2: marcar várias saídas para devolver de uma vez
    contentComBarra: { paddingBottom: 110 },
    hojeAcoes: { flexDirection: 'row', alignItems: 'center', gap: 10 },
    varios: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 10, borderWidth: 1, borderColor: heroPalette.border },
    variosAtivo: { borderColor: heroPalette.primary },
    variosTexto: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '800' },
    variosTextoAtivo: { color: heroPalette.primary },
    hojeLinhaEscolhida: { borderColor: heroPalette.primary, borderWidth: 2 },
    caixa: { width: 28, height: 28, borderRadius: 8, borderWidth: 2, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    caixaMarcada: { backgroundColor: heroPalette.primary, borderColor: heroPalette.primary },
    caixaVisto: { color: heroPalette.bg, fontSize: 16, fontWeight: '900' },
    barra: { position: 'absolute', left: 0, right: 0, bottom: 0, padding: 16, backgroundColor: heroPalette.bg, borderTopWidth: 1, borderTopColor: heroPalette.border },
    barraBotao: { height: 54, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.primaryStrong },
    barraTexto: { color: heroPalette.bg, fontSize: 17, fontWeight: '800' },
    // 2.12.0: devolução pelo nome do colaborador (todas as saídas dele, por dia)
    pessoasLinha: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 10 },
    pessoaChip: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 12, borderWidth: 1, borderColor: heroPalette.primary, backgroundColor: heroPalette.panel },
    pessoaChipTexto: { color: heroPalette.text, fontSize: 14, fontWeight: '800' },
    pessoaTitulo: { flex: 1, marginRight: 10 },
    dia: { color: heroPalette.textMuted, fontSize: 13, fontWeight: '900', letterSpacing: 0.5, marginTop: 8, marginBottom: 6 },
    maisAntigas: { height: 46, borderRadius: 14, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: heroPalette.border, backgroundColor: heroPalette.panel, marginTop: 4 },
    maisAntigasTexto: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
});
