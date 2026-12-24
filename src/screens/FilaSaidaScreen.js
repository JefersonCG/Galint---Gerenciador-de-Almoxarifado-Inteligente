// Fila de saída (2.4.0, 25/11/2026). Pedido do usuário: "preciso que no apk tenha restauração de saída dos
// itens, caso o apk feche ele restaure o que estava sendo retirado. e quero que crie fila de retirada igual
// temos. para quando quiser dar a saída vai sair todos."
//
// Igual à lista "Itens para Saída" do site (templates_mako/movements/saida.mako): a fila é dividida por
// colaborador e local; "Dar saída em tudo" manda uma parte por colaborador (o site usa
// /movimentos/saida-multipla, o app /api/mobile/retirar_multipla) e o que falhar fica na fila com o motivo.
// A fila é gravada no celular a cada mudança e quando o app vai para o fundo (services/filaSaida.js), e
// volta ao abrir esta tela. Item com embalagem sai na embalagem ou na unidade base ("3 pacotes = 3.000
// unidades"); a rota recebe a quantidade na unidade base. "Estoque zera com esta saída" e "Saldo
// insuficiente" somam o mesmo item em toda a fila, como no site.
//
// 2.5.0 (26/11/2026): esta é a Retirada do app, para todos. Pedido do usuário: "em retirada se mescle com
// retirada múltipla, uma junção dessas duas funções em 1 só click". Item lido: "Dar saída" sai na hora (um item
// não pergunta nada); "Mais um item" guarda na fila e lê o próximo. O campo de código também busca pelo nome na
// base do celular. 2.6.0: busca por voz (🎤) e a mesma busca inteligente; zerados aparecem marcados, sem entrar. A saída vai ao WhatsApp numa mensagem só, com a foto de cada item.
// 2.6.1 (27/11/2026): a quantidade dita na voz entra no item ("lâmpada kian 6 unidades", "cimento 2 sacos"), vinda do
// comando da tela inicial ou do 🎤 desta tela; um item claramente à frente abre direto.
// 2.6.2 (27/11/2026): quem retira e o local ditos na voz entram nos campos ("retirada por Gláucia de 5 papel toalhas
// para local das áreas comuns"); sem unidade dita num item com embalagem, pergunta "5 pacotes ou 5 unidades?".
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    AppState,
    FlatList,
    Keyboard,
    KeyboardAvoidingView,
    Modal,
    Platform,
    ScrollView,
    StyleSheet,
    Text,
    TouchableOpacity,
    View,
} from 'react-native';

import TextInput from '../components/UpperTextInput';
import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import DoneModal from '../components/DoneModal';
import { resolvePhotoUri } from '../components/StockCountPanel';
import FotoItem from '../components/FotoItem';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';
import { unitLabel } from '../utils/provaReal';
import { baseQty, baseQtyAccepted, fmt, isTool, modosPermitidos, pesoOuVolume, precisaFracionado, qtyText, quantidadeDaFala, snapshot, stockWarning, unidadeFracionada } from '../utils/filaSaidaConta';
import { saidaMessage } from '../utils/shareWhatsApp';
import { apagarFila, gravarFila, lerFila } from '../services/filaSaida';
import { listarTodosItens } from '../services/localDb';
import { acharPessoa, buscarComNota, buscarMaterial, interpretarComando, vencedorClaro } from '../utils/buscaFalada';
import BotaoVoz from '../components/BotaoVoz';
import SyncService from '../services/dbSync';

const cap = (text) => {
    const value = String(text || '');
    return value ? value.charAt(0).toUpperCase() + value.slice(1) : value;
};
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
const normalize = (text) => String(text || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();

function filterUsers(usuarios, texto) {
    const termo = normalize(texto);
    if (!termo) return usuarios;
    const achados = usuarios.filter((u) => normalize(u?.nome).includes(termo) || String(u?.matricula || '').includes(termo));
    // 2.6.2: nome falado ("Rafael" para RAPHAEL, "Luiz" para LUÍZ) quando a busca por trecho não acha ninguém
    return achados.length ? achados : acharPessoa(usuarios, texto).candidatos;
}

// Junta a linha no grupo do colaborador + local (mesmo item, modo e custódia somam a quantidade).
function juntarNaFila(lista, linha, retirante, local) {
    const grupoId = `${retirante.matricula}::${local}`;
    const copia = lista.map((grupo) => ({ ...grupo, itens: [...grupo.itens] }));
    let grupo = copia.find((entry) => entry.id === grupoId);
    if (!grupo) {
        grupo = { id: grupoId, matricula: retirante.matricula, nome: retirante.nome, cargo: retirante.cargo || null, local, itens: [] };
        copia.push(grupo);
    }
    const igual = grupo.itens.findIndex((l) => l.codigo === linha.codigo && l.modo === linha.modo && (l.tipo_custodia || '') === (linha.tipo_custodia || ''));
    if (igual >= 0) grupo.itens[igual] = { ...grupo.itens[igual], quantidade: grupo.itens[igual].quantidade + linha.quantidade, erro: undefined };
    else grupo.itens.push(linha);
    return copia;
}

// Códigos com que o item pode chegar (base do celular: codigo_barras/id; API: codigo).
const codigosDoItem = (item) => [item?.codigo_barras, item?.id, item?.codigo].filter(Boolean).map((c) => String(c).trim());

// Retirada assistida (2.11.5, 22/12/2026). Pedido do usuário: "quando eu for digitando no apk as informações irem
// entrando aqui em saida de material? em tempo real?". A fila, quem retira, o local e o item aberto vão para o GALINT
// (ApiService.assistidaGravar) e aparecem no painel do site, com os valores. O site pode mexer (−, +, tirar) e
// registrar ("Sim, pelos dois"); a retirada começada no site não vem para o app ("retirada na web não vira assistida
// no apk"). Cada linha leva a quantidade na unidade base e a unidade fracionada já resolvidas, para o site dar a
// saída igual ao app.
function linhaParaOSite(l) {
    return {
        id: l.id,
        codigo: l.codigo,
        descricao: l.descricao,
        categoria: l.categoria || '',
        unidade: l.unidade || '',
        embalagem: l.embalagem || '',
        fator: Number(l.fator) || 0,
        modo: l.modo || 'base',
        quantidade: Number(l.quantidade) || 0,
        quantidade_base: Number(baseQty(l)) || 0,
        unidade_fracionada: precisaFracionado(l) ? unidadeFracionada(l) : null,
        tipo_custodia: l.tipo_custodia || null,
        foto_url: l.foto_url || null,
        ...(l.erro ? { erro: l.erro } : {}),
    };
}

// `escolhe`: admin/gerente escolhe quem retira (a escolha já é começar); para os demais, quem retira é sempre ele
// mesmo, e só vai junto quando há outra coisa (abrir a tela não abre o painel no site).
function estadoParaOSite({ grupos, retirante, local, digitando, escolhe }) {
    const temOutro = grupos.length > 0 || Boolean(local) || Boolean(digitando);
    const quem = retirante?.matricula && (escolhe || temOutro)
        ? { matricula: retirante.matricula, nome: retirante.nome || '', cargo: retirante.cargo || null }
        : null;
    return {
        tipo: 'retirada',
        grupos: grupos.map((g) => ({
            id: g.id, matricula: g.matricula, nome: g.nome, cargo: g.cargo || null, local: g.local, itens: g.itens.map(linhaParaOSite),
        })),
        atual: { retirante: quem, local: local || '' },
        digitando: digitando ? linhaParaOSite(digitando) : null,
    };
}

export default function FilaSaidaScreen({ navigation, route }) {
    const user = route.params?.user || null;
    const scannedItem = route.params?.scannedItem || null;
    // 2.6.1: comando de voz da tela inicial ("retirada lâmpada kian 6 unidades") chega com a quantidade dita.
    const quantidadeFalada = route.params?.quantidadeFalada ?? null;
    const modoFalado = route.params?.modoFalado ?? null;
    // 2.6.2: quem retira e o local ditos na voz ("retirada por Gláucia … para local das áreas comuns").
    const pessoaFalada = route.params?.pessoaFalada ?? null;
    const localFalado = route.params?.localFalado ?? null;

    const canChoose = useMemo(() => {
        if (!user) return false;
        if (user.is_admin || user.is_manager) return true;
        return String(user.cargo || '').toLowerCase().includes('gerente');
    }, [user]);
    const eu = useMemo(() => (
        user?.matricula
            ? { matricula: String(user.matricula).trim(), nome: String(user.nome || user.username || user.matricula).trim(), cargo: user.cargo || null }
            : null
    ), [user]);

    const [pronto, setPronto] = useState(false);
    const [grupos, setGrupos] = useState([]);
    const [retirante, setRetirante] = useState(null);
    const [busca, setBusca] = useState('');
    const [mostrarLista, setMostrarLista] = useState(false);
    const [local, setLocal] = useState('');
    const [usuarios, setUsuarios] = useState([]);
    const [dadosFalados, setDadosFalados] = useState(null); // { pessoa, local } ditos na voz, à espera da fila guardada
    const [codigoBusca, setCodigoBusca] = useState('');
    const [buscando, setBuscando] = useState(false);
    const [itemAtual, setItemAtual] = useState(null);
    const [quantidade, setQuantidade] = useState('1');
    const [modo, setModo] = useState('base');
    const [custodia, setCustodia] = useState('temporaria');
    const [enviando, setEnviando] = useState(false);
    const [done, setDone] = useState(null);
    const [trocando, setTrocando] = useState(null);
    const [buscaTroca, setBuscaTroca] = useState('');
    const [sugestoes, setSugestoes] = useState([]);
    // 2.9.7 (07/12/2026): ‹ › no card passam pelos itens da última busca, sem buscar de novo (pedido do usuário).
    const [navegacao, setNavegacao] = useState(null); // { codigos: [...], indice }

    const localNorm = local.trim().toUpperCase();
    const estado = useRef({ pronto: false, grupos: [], atual: null });

    // Retirada assistida (2.11.5): versão conhecida no GALINT, o último estado enviado e a fila de envios (um por vez,
    // na ordem). `momento` é o que a tela mostra agora, para aplicar o que vem do site sem esperar outro desenho.
    const autorAssistida = useRef(`app-${newId()}`).current;
    const assistida = useRef({ versao: 0, conhecida: false, ativa: false, enviado: '', fila: Promise.resolve() });
    const momento = useRef({ grupos: [], retirante: null, local: '', digitando: null, texto: '' });
    const enviandoRef = useRef(false);
    const travaSiteRef = useRef(false);
    const [travaSite, setTravaSite] = useState(false); // o computador está registrando esta lista
    const [focada, setFocada] = useState(true);

    useLayoutEffect(() => {
        navigation.setOptions({ title: 'Retirada' });
    }, [navigation]);

    // Quem retira: admin e gerente escolhem; os demais retiram para si.
    useEffect(() => {
        if (!canChoose) {
            if (eu) {
                setRetirante(eu);
                setBusca(eu.nome);
            }
            return;
        }
        ApiService.getUsuarios().then((lista) => setUsuarios(Array.isArray(lista) ? lista : [])).catch(() => {});
    }, [canChoose, eu]);

    // Volta a fila que estava no celular.
    useEffect(() => {
        let ativo = true;
        lerFila(user).then((fila) => {
            if (!ativo) return;
            if (fila) {
                setGrupos(fila.grupos);
                const atual = fila.atual || {};
                if (canChoose && atual.retirante?.matricula) {
                    setRetirante(atual.retirante);
                    setBusca(atual.retirante.nome || '');
                }
                if (atual.local) setLocal(String(atual.local));
            }
            setPronto(true);
        });
        return () => {
            ativo = false;
        };
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    // Grava a cada mudança (e ao sair da tela ou mandar o app para o fundo).
    useEffect(() => {
        const atual = { retirante: canChoose ? retirante : null, local: localNorm };
        estado.current = { pronto, grupos, atual };
        if (!pronto) return undefined;
        const timer = setTimeout(() => gravarFila(user, grupos, atual), 300);
        return () => clearTimeout(timer);
    }, [canChoose, grupos, localNorm, pronto, retirante, user]);

    useEffect(() => {
        const salvarAgora = () => {
            if (estado.current.pronto) gravarFila(user, estado.current.grupos, estado.current.atual);
        };
        const sub = AppState.addEventListener('change', (status) => {
            if (status !== 'active') salvarAgora();
        });
        return () => {
            sub.remove();
            salvarAgora();
        };
    }, [user]);

    const escolherItem = useCallback((item) => {
        Keyboard.dismiss();
        if (item?.pre_cadastro_pendente) {
            Alert.alert('Pré-cadastro', 'Conclua o pré-cadastro no site antes da saída.');
            return;
        }
        setItemAtual(item);
        setQuantidade('1');
        // Peso/volume com embalagem abre na embalagem (o comum é levar o balde inteiro); o chip da unidade fica ao
        // lado para quem vai tirar um pedaço (2.11.3). 2.12.1: item que sai só num modo já abre nele.
        const linha = snapshot(item);
        const modos = modosPermitidos(linha);
        setModo(modos.length === 1 ? modos[0] : (pesoOuVolume(linha) && linha.fator > 0 ? 'embalagem' : 'base'));
        setCustodia('temporaria');
    }, []);

    // Quantidade dita na voz vai para o item aberto (o modo segue a unidade dita: "2 caixas" ou "6 unidades").
    const aplicarFala = useCallback((item, falada, modoDito) => {
        if (falada == null || !item || item.pre_cadastro_pendente) return;
        const linha = snapshot(item);
        const certa = quantidadeDaFala(linha, falada, modoDito);
        if (certa?.fracionada) {
            Alert.alert('Quantidade', `${linha.descricao} sai em ${unitLabel(linha.unidade, 2).toLowerCase()} inteiros: ${fmt(falada)} não dá.`);
        } else if (!certa) {
            // 2.12.1: "6 unidades" de um item que sai só em pacote (ou "2 caixas" do que sai só em unidade).
            const so = linha.saiEm === 'unidade' ? linha.unidade : (linha.embalagem || 'embalagem');
            Alert.alert('Quantidade', `${linha.descricao} sai só em ${String(so).toLowerCase()}.`);
        } else {
            setQuantidade(String(certa.quantidade));
            setModo(certa.modo);
            if (certa.perguntar) {
                // "5 papel toalhas": 5 pacotes ou 5 unidades? (o item tem embalagem e a unidade não foi dita)
                const q = certa.quantidade;
                Alert.alert('Quantidade', linha.descricao, [
                    { text: `${q} ${unitLabel(linha.embalagem, q)}`, onPress: () => setModo('embalagem') },
                    { text: `${q} ${unitLabel(linha.unidade, q)}`, onPress: () => setModo('base') },
                ]);
            }
        }
    }, []);

    // Quem retira e o local ditos na voz: entram depois que a fila guardada voltou (senão ela os trocaria).
    useEffect(() => {
        if (!pessoaFalada && !localFalado) return;
        setDadosFalados({ pessoa: pessoaFalada, local: localFalado });
        navigation.setParams({ pessoaFalada: null, localFalado: null });
    }, [localFalado, navigation, pessoaFalada]);

    useEffect(() => {
        if (!dadosFalados || !pronto) return;
        const { pessoa, local: lugar } = dadosFalados;
        if (lugar) setLocal(String(lugar).toUpperCase());
        if (pessoa && !canChoose) {
            if (!acharPessoa(eu ? [eu] : [], pessoa).pessoa) Alert.alert('Quem retira', `A retirada fica no seu nome: ${eu?.nome || ''}.`);
        } else if (pessoa) {
            const certa = acharPessoa(usuarios, pessoa).pessoa;
            if (certa) {
                setRetirante({ matricula: String(certa.matricula), nome: certa.nome, cargo: certa.cargo || null });
                setBusca(certa.nome);
                setMostrarLista(false);
            } else {
                // duas pessoas parecidas ou nome fora do cadastro: a lista aparece com o nome dito
                setRetirante(null);
                setBusca(String(pessoa).toUpperCase());
                setMostrarLista(true);
                if (!usuarios.length) return; // a lista de pessoas ainda vem do servidor: tenta de novo quando chegar
            }
        }
        setDadosFalados(null);
    }, [canChoose, dadosFalados, eu, pronto, usuarios]);
    const falaPendente = useRef(null); // quantidade dita no 🎤 desta tela, à espera do item escolhido na lista

    // Item lido no leitor de código (Scanner com returnTo: 'FilaSaida') ou pedido no comando de voz.
    useEffect(() => {
        if (!scannedItem) return;
        setNavegacao(null);
        escolherItem(scannedItem);
        aplicarFala(scannedItem, quantidadeFalada, modoFalado);
        navigation.setParams({ scannedItem: null, quantidadeFalada: null, modoFalado: null });
    }, [aplicarFala, escolherItem, modoFalado, navigation, quantidadeFalada, scannedItem]);

    const lerCodigo = useCallback(() => {
        InactivityService.recordActivity();
        Keyboard.dismiss();
        falaPendente.current = null;
        navigation.navigate('Scanner', { mode: 'withdraw_multi', user, multiCallback: true, returnTo: 'FilaSaida' });
    }, [navigation, user]);

    // Nome ou código digitado: até 6 itens da base do celular, só os que têm saldo.
    useEffect(() => {
        const termo = codigoBusca.trim();
        if (termo.length < 2) {
            setSugestoes([]);
            return undefined;
        }
        const timer = setTimeout(() => {
            // 2.6.0: busca falada ou digitada (código, "20 amperes", "fio de 2 e meio", abreviações). Zerados aparecem
            // marcados, mas não entram na saída (pedido do usuário: "procura os itens, zerados ou não").
            listarTodosItens()
                .then((lista) => setSugestoes(buscarMaterial(lista, termo, { limite: 10 })))
                .catch(() => setSugestoes([]));
        }, 180);
        return () => clearTimeout(timer);
    }, [codigoBusca]);

    const buscarCodigo = useCallback(async (codigoEscolhido) => {
        const code = String(typeof codigoEscolhido === 'string' ? codigoEscolhido : codigoBusca).trim();
        if (!code || buscando) return;
        setSugestoes([]);
        InactivityService.recordActivity();
        setBuscando(true);
        const found = await ApiService.buscarItemPorCodigo(code).catch(() => null);
        setBuscando(false);
        if (!found) {
            Alert.alert('Não encontrado', ApiService.lastItemLookupFailure === 'network' ? 'Sem conexão com o servidor.' : `O código ${code} não está cadastrado.`);
            return;
        }
        setCodigoBusca('');
        escolherItem(found);
        const fala = falaPendente.current;
        falaPendente.current = null;
        if (fala) aplicarFala(found, fala.quantidade, fala.modo);
    }, [aplicarFala, buscando, codigoBusca, escolherItem]);

    // Itens com saldo da mesma busca (até 50), na ordem da lista, para as setas do card.
    const abrirDaBusca = useCallback((termo, codigo) => {
        setNavegacao(null);
        listarTodosItens()
            .then((lista) => {
                const codigos = buscarMaterial(lista, termo, { limite: 50 })
                    .filter((entry) => Number(entry.quantidade ?? entry.saldo ?? 0) > 0)
                    .map((entry) => String(entry.codigo_barras || entry.id));
                const indice = codigos.indexOf(codigo);
                setNavegacao(codigos.length > 1 && indice >= 0 ? { codigos, indice } : null);
            })
            .catch(() => setNavegacao(null));
        buscarCodigo(codigo);
    }, [buscarCodigo]);

    const navegar = useCallback((passo) => {
        if (!navegacao || buscando) return;
        const indice = navegacao.indice + passo;
        if (indice < 0 || indice >= navegacao.codigos.length) return;
        InactivityService.recordActivity();
        setNavegacao({ ...navegacao, indice });
        buscarCodigo(navegacao.codigos[indice]);
    }, [buscando, buscarCodigo, navegacao]);

    // 🎤 nesta tela: "lâmpada bolbo 9w kian 6 unidades" (com ou sem "retirada" na frente). Um item claramente à
    // frente abre direto com a quantidade; senão a lista aparece e a quantidade vai para o item tocado.
    // 2.6.2: "por Gláucia … para local …" preenche quem retira e o local.
    // 2.7.4: "PU40 Branco Lorran bloco 3 1003" (material, quem e o local, sem "por"/"para"/"local").
    const ouvirNaRetirada = useCallback(async (frase) => {
        InactivityService.recordActivity();
        const pedido = interpretarComando(frase, { pessoas: canChoose ? usuarios : (eu ? [eu] : []), acaoPadrao: 'retirada' });
        if (pedido.pessoa || pedido.local) setDadosFalados({ pessoa: pedido.pessoa, local: pedido.local });
        const material = String(pedido.material || '').trim();
        if (!material) return;
        falaPendente.current = pedido.quantidade != null ? { quantidade: pedido.quantidade, modo: pedido.modo } : null;
        const lista = await listarTodosItens().catch(() => []);
        const certo = vencedorClaro(buscarComNota(lista, material, { limite: 10 }));
        if (certo && Number(certo.quantidade ?? certo.saldo ?? 0) > 0) {
            buscarCodigo(String(certo.codigo_barras || certo.id));
            return;
        }
        setCodigoBusca(material);
    }, [buscarCodigo, canChoose, eu, usuarios]);

    // 2.7.1: fala dita no 🎤 da câmera ("Mais um item" → Falar) volta para cá e segue o mesmo caminho.
    const falaRecebida = route.params?.falaRecebida || '';
    const falaId = route.params?.falaId || 0;
    useEffect(() => {
        if (!falaRecebida) return;
        navigation.setParams({ falaRecebida: null, falaId: null });
        ouvirNaRetirada(falaRecebida);
    }, [falaId]); // eslint-disable-line react-hooks/exhaustive-deps

    const pedidoPorCodigo = useMemo(() => {
        const mapa = new Map();
        grupos.forEach((grupo) => grupo.itens.forEach((linha) => mapa.set(linha.codigo, (mapa.get(linha.codigo) || 0) + baseQty(linha))));
        return mapa;
    }, [grupos]);

    const avisoSaldo = useCallback(
        (codigo, saldo, unidade, extra = 0) => stockWarning((pedidoPorCodigo.get(codigo) || 0) + extra, saldo, unidade),
        [pedidoPorCodigo],
    );

    const atual = itemAtual ? snapshot(itemAtual) : null;
    // 2.12.1 (24/12/2026): o modo de verdade do item aberto. Item que sai só na embalagem ou só na unidade (Editar
    // item do site) tem um modo só; sem embalagem, sempre a unidade base.
    const modosAtual = atual ? modosPermitidos(atual) : ['base'];
    const modoAtual = modosAtual.includes(modo) ? modo : modosAtual[0];
    // 2.11.3: item em quilo ou litro aceita pedaço no avulso (5 de um balde de 10 kg); o resto segue inteiro.
    const fracionavel = atual ? pesoOuVolume(atual) : false;
    const qtdNum = (fracionavel && modoAtual !== 'embalagem'
        ? parseFloat(String(quantidade).replace(',', '.'))
        : parseInt(quantidade, 10)) || 0;
    const ferramentaAtual = atual ? isTool(atual.categoria) : false;
    const previa = atual ? { ...atual, modo: modoAtual, quantidade: qtdNum } : null;
    const faltaAtual = !retirante ? 'Falta quem retira' : !localNorm ? 'Falta o local' : !(qtdNum > 0) ? 'Falta a quantidade' : '';

    // A linha do item aberto, pronta para a fila (null se falta algo ou se a quantidade é fracionada).
    const linhaAtual = useCallback(() => {
        if (!atual || faltaAtual || !atual.codigo) return null;
        InactivityService.recordActivity();
        const linha = {
            ...atual,
            id: newId(),
            modo: modoAtual,
            quantidade: qtdNum,
            tipo_custodia: ferramentaAtual ? custodia : undefined,
        };
        if (!baseQtyAccepted(linha)) {
            Alert.alert('Quantidade', `${linha.descricao} sai em ${unitLabel(linha.unidade, 2).toLowerCase()} inteiros: ${qtyText(linha)} não dá.`);
            return null;
        }
        return linha;
    }, [atual, custodia, faltaAtual, ferramentaAtual, modoAtual, qtdNum]);

    // "Mais um item": guarda na fila e abre o leitor para o próximo.
    const maisUmItem = useCallback(() => {
        const linha = linhaAtual();
        if (!linha) return;
        setGrupos((lista) => juntarNaFila(lista, linha, retirante, localNorm));
        setItemAtual(null);
        setQuantidade('1');
        navigation.navigate('Scanner', { mode: 'withdraw_multi', user, multiCallback: true, returnTo: 'FilaSaida' });
    }, [linhaAtual, localNorm, navigation, retirante, user]);

    const mudarQtd = useCallback((grupoId, linhaId, delta) => {
        setGrupos((lista) => lista.map((grupo) => (grupo.id !== grupoId ? grupo : {
            ...grupo,
            itens: grupo.itens.map((l) => (l.id !== linhaId ? l : { ...l, quantidade: Math.max(1, l.quantidade + delta), erro: undefined })),
        })));
    }, []);

    const remover = useCallback((grupoId, linhaId) => {
        setGrupos((lista) => lista
            .map((grupo) => (grupo.id !== grupoId ? grupo : { ...grupo, itens: grupo.itens.filter((l) => l.id !== linhaId) }))
            .filter((grupo) => grupo.itens.length));
    }, []);

    const trocarPara = useCallback((grupoId, novo) => {
        setGrupos((lista) => {
            const origem = lista.find((grupo) => grupo.id === grupoId);
            if (!origem) return lista;
            const destinoId = `${novo.matricula}::${origem.local}`;
            if (destinoId === grupoId) return lista;
            if (lista.some((grupo) => grupo.id === destinoId)) {
                return lista
                    .filter((grupo) => grupo.id !== grupoId)
                    .map((grupo) => (grupo.id === destinoId ? { ...grupo, itens: [...grupo.itens, ...origem.itens] } : grupo));
            }
            return lista.map((grupo) => (grupo.id === grupoId ? { ...grupo, id: destinoId, matricula: novo.matricula, nome: novo.nome, cargo: novo.cargo || null } : grupo));
        });
        setTrocando(null);
        setBuscaTroca('');
    }, []);

    const totalLinhas = grupos.reduce((total, grupo) => total + grupo.itens.length, 0);
    const doAtual = retirante ? (grupos.find((grupo) => grupo.id === `${retirante.matricula}::${localNorm}`)?.itens.length || 0) : 0;

    // O que veio do GALINT: o site mexeu na fila (aplica aqui) ou registrou a saída (limpa a tela e avisa).
    const receberAssistida = useCallback((r) => {
        const a = assistida.current;
        if (!r || typeof r.versao !== 'number') return;
        a.conhecida = true;
        if ('ativa' in r) {
            travaSiteRef.current = Boolean(r.ativa) && r.trava === 'site';
            setTravaSite(travaSiteRef.current);
        }
        if (r.versao <= a.versao) return;
        a.versao = r.versao;
        a.ativa = Boolean(r.ativa);
        if (r.origem !== 'site') return; // o próprio app (o eco do que mandou)
        const m = momento.current;
        const doCelular = new Map(m.grupos.flatMap((g) => g.itens.map((l) => [l.id, l])));
        const novos = (Array.isArray(r.estado?.grupos) ? r.estado.grupos : [])
            .map((g) => ({
                id: g.id,
                matricula: g.matricula,
                nome: g.nome,
                cargo: g.cargo || null,
                local: g.local,
                itens: (Array.isArray(g.itens) ? g.itens : []).map((l) => ({
                    ...(doCelular.get(l.id) || {}),
                    ...l,
                    quantidade: Number(l.quantidade) || 0,
                    tipo_custodia: l.tipo_custodia || undefined,
                    erro: l.erro || undefined,
                })),
            }))
            .filter((g) => g.itens.length);
        const registrada = r.motivo === 'registrada';
        const depois = { grupos: novos, retirante: m.retirante, local: m.local, digitando: m.digitando, escolhe: canChoose };
        if (registrada && !novos.length) {
            // Tudo saiu no computador: a tela fica limpa, como depois de dar saída aqui.
            setLocal('');
            setCodigoBusca('');
            setSugestoes([]);
            setItemAtual(null);
            setQuantidade('1');
            setModo('base');
            setCustodia('temporaria');
            depois.local = '';
            depois.digitando = null;
            if (canChoose) {
                setRetirante(null);
                setBusca('');
                setMostrarLista(false);
                depois.retirante = null;
            }
        }
        setGrupos(novos);
        a.enviado = JSON.stringify(estadoParaOSite(depois)); // não devolve ao site o que veio dele
        if (registrada) {
            const antes = m.grupos.reduce((total, g) => total + g.itens.length, 0);
            const ficaram = novos.reduce((total, g) => total + g.itens.length, 0);
            const saiu = Math.max(0, antes - ficaram);
            setDone({
                title: ficaram ? 'Parte saiu no computador' : 'Saída registrada no computador',
                itemName: saiu ? `${saiu} ${saiu === 1 ? 'item' : 'itens'}` : '',
                summary: ficaram ? `${ficaram} ${ficaram === 1 ? 'ficou' : 'ficaram'} na fila` : '',
                onFinish: () => {
                    setDone(null);
                    if (!ficaram) navigation.goBack();
                },
            });
        }
    }, [canChoose, navigation]);

    // Manda o estado ao GALINT, um envio por vez. Recusa (o site mudou, está registrando) traz o estado de lá.
    const enviarAssistida = useCallback((estadoSite, motivo) => {
        const a = assistida.current;
        const texto = JSON.stringify(estadoSite);
        a.fila = a.fila.then(async () => {
            if (ApiService.assistidaDesligada) return null;
            if (!motivo && texto === a.enviado) return null;
            if (!a.conhecida) {
                const lido = await ApiService.assistidaLer(0);
                if (typeof lido?.versao === 'number') {
                    a.versao = Math.max(a.versao, lido.versao);
                    a.ativa = Boolean(lido.ativa);
                    a.conhecida = true;
                }
            }
            const r = await ApiService.assistidaGravar({ autor: autorAssistida, base: a.versao, estado: estadoSite, motivo: motivo || null });
            if (r && typeof r.versao === 'number' && r.success !== false) {
                a.versao = Math.max(a.versao, r.versao);
                a.ativa = Boolean(r.ativa);
                a.enviado = texto;
                travaSiteRef.current = Boolean(r.ativa) && r.trava === 'site';
                setTravaSite(travaSiteRef.current);
            } else if (r?.registro) {
                if (r.status !== 409) a.enviado = texto; // travado ou grande demais: não insiste no mesmo estado
                receberAssistida(r.registro);
            }
            return r;
        }).catch(() => null);
        return a.fila;
    }, [autorAssistida, receberAssistida]);

    // 2.8.1 (pedido do usuário em 02/12/2026: "retirada de materiais para mais de 1 colaborador, igual ao webflask.
    // criar uma fila de colaboradores que retiraram e ainda não dei saída"): `lista` são os colaboradores que saem
    // agora; `todos` é a fila inteira. Quem não está em `lista` continua na fila (antes a fila toda era trocada pelo
    // que sobrou do envio).
    const darSaida = useCallback(async (lista, todos = lista) => {
        InactivityService.recordActivity();
        setEnviando(true);
        enviandoRef.current = true;
        // Retirada assistida: os envios pendentes primeiro e a trava (o computador não registra a mesma lista junto).
        await assistida.current.fila;
        const trava = ApiService.assistidaDesligada ? null : await ApiService.assistidaTravar(autorAssistida);
        if (trava?.status === 423) {
            setEnviando(false);
            enviandoRef.current = false;
            travaSiteRef.current = true;
            setTravaSite(true);
            Alert.alert('Retirada', trava.message || 'A SAÍDA ESTÁ SENDO REGISTRADA NO COMPUTADOR.');
            return;
        }
        const assistidaViva = Boolean(trava?.ativa) && trava?.success !== false;
        if (assistidaViva && typeof trava.versao === 'number') {
            assistida.current.versao = Math.max(assistida.current.versao, trava.versao);
        }
        const idsEnviados = new Set(lista.map((grupo) => grupo.id));
        const outros = todos.filter((grupo) => !idsEnviados.has(grupo.id));
        const restantes = [];
        const saiu = [];
        const falhas = [];
        for (const grupo of lista) {
            const payload = {
                itens: grupo.itens.map((l) => ({
                    codigo: l.codigo,
                    quantidade: baseQty(l),
                    // 2.11.3: pedaço de item em quilo/litro (5 kg do balde de 10 kg) vai marcado como fracionado;
                    // sem essa marca o servidor recusa com "só podem sair por embalagem completa".
                    unidade_fracionada: precisaFracionado(l) ? unidadeFracionada(l) : undefined,
                    tipo_custodia: l.tipo_custodia,
                    tipo_ferramenta: l.tipo_custodia ? (l.tipo_custodia === 'permanente' ? 'permanente' : 'diaria') : undefined,
                })),
                matricula_retirante: grupo.matricula,
                local_servico: grupo.local,
            };
            let result;
            try {
                result = await ApiService.registrarRetiradaMultipla(payload);
            } catch (error) {
                result = { success: false, message: error?.message || 'Não foi possível dar a saída.', resultados: [] };
            }
            const porIndice = new Map((Array.isArray(result?.resultados) ? result.resultados : []).map((r) => [Number(r.index), r]));
            const ok = [];
            const ficam = [];
            grupo.itens.forEach((linha, index) => {
                const resposta = porIndice.get(index + 1);
                if (resposta?.success) {
                    ok.push(linha);
                } else {
                    const motivo = resposta?.message || result?.message || 'Não saiu';
                    ficam.push({ ...linha, erro: motivo });
                    falhas.push(`${linha.descricao}: ${motivo}`);
                }
            });
            if (ok.length) saiu.push({ grupo, linhas: ok });
            if (ficam.length) restantes.push({ ...grupo, itens: ficam });
        }
        const filaNova = [...outros, ...restantes];
        setGrupos(filaNova);
        const limpar = saiu.length > 0;
        if (assistidaViva) {
            // O painel do site mostra "SAÍDA REGISTRADA NO APP" e fica com o que sobrou; nada saiu: só solta a trava.
            if (limpar) {
                enviarAssistida(estadoParaOSite({
                    grupos: filaNova,
                    retirante: canChoose ? null : retirante,
                    local: '',
                    digitando: null,
                    escolhe: canChoose,
                }), 'registrada');
            } else {
                ApiService.assistidaSoltar(autorAssistida);
            }
        }
        await gravarFila(user, filaNova, limpar ? { retirante: null, local: '' } : { retirante: canChoose ? retirante : null, local: localNorm });
        setEnviando(false);
        enviandoRef.current = false;
        SyncService.syncNow();
        if (limpar) {
            // 2.5.2 (pedido do usuário em 26/11/2026): formulário limpo depois de registrar a saída.
            setLocal('');
            setCodigoBusca('');
            setSugestoes([]);
            setItemAtual(null);
            setQuantidade('1');
            setModo('base');
            setCustodia('temporaria');
            if (canChoose) {
                setRetirante(null);
                setBusca('');
                setMostrarLista(false);
            }
        }

        if (!saiu.length) {
            Alert.alert('Não saiu', falhas.slice(0, 4).join('\n') || 'Tente de novo.');
            return;
        }
        const totalSaiu = saiu.reduce((total, parte) => total + parte.linhas.length, 0);
        // 2.7.4: uma mensagem só, com um bloco por colaborador e a data no fim (utils/shareWhatsApp.js).
        const mensagem = saidaMessage({
            grupos: saiu.map(({ grupo, linhas }) => ({
                retiradoPor: grupo.nome,
                local: grupo.local,
                // quantidade_base (22/12/2026): o cartão da saída escreve o valor de cada item (unidade do preço).
                items: linhas.map((l) => ({ codigo: l.codigo, descricao: l.descricao, quantidade: qtyText(l), quantidade_base: baseQty(l), ferramenta: Boolean(l.tipo_custodia) })),
            })),
            registradoPor: user?.nome,
        });
        // Uma mensagem só no WhatsApp, com a foto de cada item que saiu (2.5.0).
        const fotos = [...new Set(saiu.flatMap((parte) => parte.linhas).map((l) => resolvePhotoUri(l)).filter(Boolean))];
        const primeira = saiu[0].linhas[0];
        setDone({
            title: falhas.length ? 'Parte saiu' : 'Saída registrada',
            itemName: totalSaiu === 1 ? primeira.descricao : `${totalSaiu} itens`,
            summary: falhas.length
                ? `${falhas.length} ${falhas.length === 1 ? 'ficou' : 'ficaram'} na fila`
                : (saiu.length === 1 ? `Retirado por ${saiu[0].grupo.nome}` : `${saiu.length} colaboradores`),
            photoUri: fotos[0] || null,
            photoUris: fotos,
            message: mensagem,
            onFinish: () => {
                setDone(null);
                // Outros colaboradores ainda na fila: a tela fica aberta com eles.
                if (!falhas.length && !filaNova.length) navigation.goBack();
            },
        });
    }, [autorAssistida, canChoose, enviarAssistida, localNorm, navigation, retirante, user]);

    // Um item só sai direto; vários perguntam uma vez. `lista` = quem sai agora; `todos` = a fila inteira.
    const confirmarSaida = useCallback((lista = grupos, todos = grupos) => {
        const total = lista.reduce((soma, grupo) => soma + grupo.itens.length, 0);
        if (!total || enviando || travaSiteRef.current) return;
        Keyboard.dismiss();
        if (total === 1) {
            darSaida(lista, todos);
            return;
        }
        const pessoas = lista.length;
        Alert.alert(
            'Dar saída',
            pessoas === 1 ? `${total} itens para ${lista[0].nome}?` : `${total} itens de ${pessoas} colaboradores?`,
            [
                { text: 'Cancelar', style: 'cancel' },
                { text: 'Dar saída', onPress: () => darSaida(lista, todos) },
            ],
        );
    }, [darSaida, enviando, grupos]);

    // "Na fila": o item aberto entra na fila de quem retira e a tela volta para o próximo (outra pessoa ou item).
    const porNaFila = useCallback(() => {
        const linha = linhaAtual();
        if (!linha) return;
        setGrupos((lista) => juntarNaFila(lista, linha, retirante, localNorm));
        setItemAtual(null);
        setQuantidade('1');
    }, [linhaAtual, localNorm, retirante]);

    // "Dar saída" no item aberto: sai só o colaborador de agora (com o que ele já tinha na fila); os outros ficam.
    const darSaidaAgora = useCallback(() => {
        const linha = linhaAtual();
        if (!linha) return;
        const novos = juntarNaFila(grupos, linha, retirante, localNorm);
        setGrupos(novos);
        setItemAtual(null);
        setQuantidade('1');
        const doColaborador = novos.filter((grupo) => grupo.id === `${retirante.matricula}::${localNorm}`);
        confirmarSaida(doColaborador, novos);
    }, [confirmarSaida, grupos, linhaAtual, localNorm, retirante]);

    const limpar = useCallback(() => {
        Alert.alert('Limpar fila', 'Apagar todos os itens da fila?', [
            { text: 'Cancelar', style: 'cancel' },
            {
                text: 'Apagar',
                style: 'destructive',
                onPress: () => {
                    setGrupos([]);
                    apagarFila(user);
                },
            },
        ]);
    }, [user]);

    const sugestoesRetirante = useMemo(() => {
        if (!canChoose || !mostrarLista) return [];
        if (retirante && normalize(busca) === normalize(retirante.nome)) return [];
        return filterUsers(usuarios, busca).slice(0, 6);
    }, [busca, canChoose, mostrarLista, retirante, usuarios]);

    const fotoAtual = atual ? resolvePhotoUri(atual) : null;
    const avisoAtual = previa && qtdNum > 0 ? avisoSaldo(previa.codigo, previa.saldo, previa.unidade, baseQty(previa)) : '';

    // Retirada assistida: o item aberto vai como "digitando"; o envio sai 300 ms depois da última mudança.
    const digitandoAgora = atual?.codigo
        ? { ...atual, id: 'digitando', modo: modoAtual, quantidade: qtdNum, tipo_custodia: ferramentaAtual ? custodia : undefined }
        : null;
    const textoAssistida = JSON.stringify(estadoParaOSite({ grupos, retirante, local: localNorm, digitando: digitandoAgora, escolhe: canChoose }));
    momento.current = { grupos, retirante, local: localNorm, digitando: digitandoAgora, texto: textoAssistida };
    const bloqueado = enviando || travaSite;

    useEffect(() => {
        if (!pronto || enviando || ApiService.assistidaDesligada || textoAssistida === assistida.current.enviado) return undefined;
        const timer = setTimeout(() => enviarAssistida(JSON.parse(textoAssistida)), 300);
        return () => clearTimeout(timer);
    }, [enviando, enviarAssistida, pronto, textoAssistida]);

    useEffect(() => {
        const entrou = navigation.addListener('focus', () => {
            // A Devolução pode ter usado o painel enquanto esta tela estava escondida: a fila vai de novo.
            assistida.current.enviado = '';
            setFocada(true);
        });
        const saiu = navigation.addListener('blur', () => setFocada(false));
        return () => {
            entrou();
            saiu();
        };
    }, [navigation]);

    // Consulta a cada 1,5 s com a tela à vista: o que o site mexeu ou registrou. Com o computador registrando, pede o
    // estado inteiro (a trava vence em 1 minuto sem mudar a versão).
    useEffect(() => {
        if (!pronto || !focada) return undefined;
        let vivo = true;
        let timer = null;
        const rodar = async () => {
            if (!vivo) return;
            if (!ApiService.assistidaDesligada && !enviandoRef.current) {
                const r = await ApiService.assistidaLer(travaSiteRef.current ? 0 : assistida.current.versao);
                if (vivo && !enviandoRef.current && r && typeof r.versao === 'number' && r.mudou !== false) receberAssistida(r);
                // O último envio não chegou (sem rede): manda de novo.
                if (vivo && !enviandoRef.current && momento.current.texto !== assistida.current.enviado) {
                    enviarAssistida(JSON.parse(momento.current.texto));
                }
            }
            if (vivo) timer = setTimeout(rodar, 1500);
        };
        timer = setTimeout(rodar, 1500);
        return () => {
            vivo = false;
            clearTimeout(timer);
        };
    }, [enviarAssistida, focada, pronto, receberAssistida]);

    return (
        <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
            <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
                <Text style={styles.label}>Quem retira</Text>
                {canChoose ? (
                    <>
                        <TextInput
                            style={[styles.input, styles.inputText]}
                            value={busca}
                            onChangeText={(text) => {
                                setBusca(text);
                                setMostrarLista(true);
                                if (!text.trim()) setRetirante(null);
                            }}
                            onFocus={() => setMostrarLista(true)}
                            placeholder="Nome ou matrícula"
                            placeholderTextColor="#94a3b8"
                            autoCorrect={false}
                        />
                        {sugestoesRetirante.length ? (
                            <View style={styles.lista}>
                                {sugestoesRetirante.map((u) => (
                                    <TouchableOpacity
                                        key={String(u.matricula)}
                                        style={styles.listaLinha}
                                        onPress={() => {
                                            setRetirante({ matricula: String(u.matricula), nome: u.nome, cargo: u.cargo || null });
                                            setBusca(u.nome);
                                            setMostrarLista(false);
                                            Keyboard.dismiss();
                                        }}
                                        activeOpacity={0.8}
                                    >
                                        <Text style={styles.listaNome} numberOfLines={1}>{u.nome}</Text>
                                        <Text style={styles.listaDetalhe} numberOfLines={1}>{[u.cargo || u.setor, u.matricula].filter(Boolean).join(' · ')}</Text>
                                    </TouchableOpacity>
                                ))}
                            </View>
                        ) : null}
                    </>
                ) : (
                    <View style={styles.fixo}>
                        <Text style={styles.fixoTexto} numberOfLines={1}>{eu?.nome || '—'}</Text>
                    </View>
                )}

                <Text style={styles.label}>Local</Text>
                <TextInput
                    style={[styles.input, styles.inputText]}
                    value={local}
                    onChangeText={setLocal}
                    placeholder="EX: BLOCO A - APTO 201"
                    placeholderTextColor="#94a3b8"
                    autoCorrect={false}
                />

                <Text style={styles.label}>Item</Text>
                {atual ? (
                    <View style={styles.atual}>
                        {navegacao && navegacao.codigos.length > 1 && codigosDoItem(itemAtual).includes(navegacao.codigos[navegacao.indice]) ? (
                            <View style={styles.navegacao}>
                                <TouchableOpacity style={[styles.fechar, navegacao.indice === 0 && styles.navOff]} onPress={() => navegar(-1)} disabled={buscando || navegacao.indice === 0} accessibilityLabel="Item anterior da busca">
                                    <Text style={styles.navSeta}>‹</Text>
                                </TouchableOpacity>
                                {buscando ? <ActivityIndicator color={heroPalette.textSoft} /> : <Text style={styles.navConta}>{navegacao.indice + 1}/{navegacao.codigos.length}</Text>}
                                <TouchableOpacity style={[styles.fechar, navegacao.indice === navegacao.codigos.length - 1 && styles.navOff]} onPress={() => navegar(1)} disabled={buscando || navegacao.indice === navegacao.codigos.length - 1} accessibilityLabel="Próximo item da busca">
                                    <Text style={styles.navSeta}>›</Text>
                                </TouchableOpacity>
                            </View>
                        ) : null}
                        <View style={styles.atualTopo}>
                            <FotoItem uri={fotoAtual} style={styles.foto} />
                            <View style={{ flex: 1 }}>
                                <Text style={styles.atualNome} numberOfLines={2}>{atual.descricao}</Text>
                                <Text style={styles.atualMeta}>{atual.codigo}</Text>
                                <Text style={styles.atualMeta}>Saldo: {itemAtual?.saldo_display || `${fmt(atual.saldo)} ${unitLabel(atual.unidade, atual.saldo)}`}</Text>
                            </View>
                            <TouchableOpacity style={styles.fechar} onPress={() => setItemAtual(null)} accessibilityLabel="Tirar este item">
                                <Text style={styles.fecharTexto}>✖</Text>
                            </TouchableOpacity>
                        </View>

                        {atual.fator > 0 ? (
                            <View style={[styles.chips, { marginTop: 12 }]}>
                                {[['embalagem', cap(atual.embalagem)], ['base', cap(atual.unidade)]]
                                    .filter(([valor]) => modosAtual.includes(valor))
                                    .map(([valor, rotulo]) => (
                                    <TouchableOpacity key={valor} style={[styles.chip, modoAtual === valor && styles.chipOn]} onPress={() => setModo(valor)} activeOpacity={0.85}>
                                        <Text style={[styles.chipText, modoAtual === valor && styles.chipTextOn]}>{rotulo}</Text>
                                    </TouchableOpacity>
                                ))}
                            </View>
                        ) : null}

                        <View style={styles.stepper}>
                            <TouchableOpacity style={styles.stepBtn} onPress={() => setQuantidade(String(Math.max(1, qtdNum - 1)))} activeOpacity={0.8}>
                                <Text style={styles.stepTexto}>−</Text>
                            </TouchableOpacity>
                            <TextInput
                                style={[styles.input, styles.stepInput]}
                                value={quantidade}
                                onChangeText={(text) => setQuantidade(fracionavel && modoAtual !== 'embalagem'
                                    ? text.replace(/[^0-9.,]/g, '').replace(/[.,](?=.*[.,])/g, '')
                                    : text.replace(/[^0-9]/g, ''))}
                                keyboardType={fracionavel && modoAtual !== 'embalagem' ? 'decimal-pad' : 'number-pad'}
                            />
                            <TouchableOpacity style={styles.stepBtn} onPress={() => setQuantidade(String(qtdNum + 1))} activeOpacity={0.8}>
                                <Text style={styles.stepTexto}>+</Text>
                            </TouchableOpacity>
                        </View>
                        {previa && qtdNum > 0 ? <Text style={styles.previa}>{qtyText(previa)}</Text> : null}
                        {avisoAtual ? <Text style={styles.alerta}>⚠ {avisoAtual}</Text> : null}

                        {ferramentaAtual ? (
                            <View style={[styles.chips, { marginTop: 12 }]}>
                                {[['temporaria', 'Diária'], ['permanente', 'Permanente']].map(([valor, rotulo]) => (
                                    <TouchableOpacity key={valor} style={[styles.chip, custodia === valor && styles.chipOn]} onPress={() => setCustodia(valor)} activeOpacity={0.85}>
                                        <Text style={[styles.chipText, custodia === valor && styles.chipTextOn]}>{rotulo}</Text>
                                    </TouchableOpacity>
                                ))}
                            </View>
                        ) : null}

                        {faltaAtual ? (
                            <View style={[styles.button, styles.buttonOff]}>
                                <Text style={styles.buttonText}>{faltaAtual}</Text>
                            </View>
                        ) : (
                            <View style={styles.acoes}>
                                <TouchableOpacity style={styles.maisUm} onPress={maisUmItem} disabled={bloqueado} activeOpacity={0.85}>
                                    <Text style={styles.maisUmTexto}>➕ Mais um</Text>
                                </TouchableOpacity>
                                <TouchableOpacity style={styles.maisUm} onPress={porNaFila} disabled={bloqueado} activeOpacity={0.85}>
                                    <Text style={styles.maisUmTexto}>⏳ Na fila</Text>
                                </TouchableOpacity>
                                <TouchableOpacity style={[styles.saidaAgora, bloqueado && styles.buttonOff]} onPress={darSaidaAgora} disabled={bloqueado} activeOpacity={0.85}>
                                    {enviando ? (
                                        <ActivityIndicator color={heroPalette.bg} />
                                    ) : (
                                        <Text style={styles.buttonText}>{doAtual ? `Dar saída · ${doAtual + 1}` : 'Dar saída'}</Text>
                                    )}
                                </TouchableOpacity>
                            </View>
                        )}
                    </View>
                ) : (
                    <>
                        <TouchableOpacity style={styles.scanButton} onPress={lerCodigo} activeOpacity={0.85}>
                            <Text style={styles.scanText}>📷  Ler código</Text>
                        </TouchableOpacity>
                        <View style={styles.codigoRow}>
                            <TextInput
                                style={[styles.input, styles.inputText, { flex: 1 }]}
                                value={codigoBusca}
                                onChangeText={(texto) => { falaPendente.current = null; setCodigoBusca(texto); }}
                                placeholder="Código, nome ou 🎤"
                                placeholderTextColor="#94a3b8"
                                autoCorrect={false}
                                returnKeyType="search"
                                onSubmitEditing={buscarCodigo}
                            />
                            <BotaoVoz tamanho={54} onFala={ouvirNaRetirada} continuar={!localNorm} acaoPadrao="retirada" />
                            <TouchableOpacity style={styles.buscarBtn} onPress={() => buscarCodigo()} disabled={buscando} activeOpacity={0.85}>
                                {buscando ? <ActivityIndicator color={heroPalette.bg} /> : <Text style={styles.buscarTexto}>Buscar</Text>}
                            </TouchableOpacity>
                        </View>
                        {sugestoes.length ? (
                            <View style={styles.lista}>
                                {sugestoes.map((entry) => {
                                    const zerado = !(Number(entry.quantidade ?? entry.saldo ?? 0) > 0);
                                    return (
                                        <TouchableOpacity
                                            key={String(entry.codigo_barras || entry.id)}
                                            style={[styles.listaLinha, zerado && styles.listaZerada]}
                                            onPress={() => {
                                                if (zerado) {
                                                    Alert.alert('Estoque zerado', entry.descricao);
                                                    return;
                                                }
                                                const termo = codigoBusca.trim();
                                                setCodigoBusca('');
                                                abrirDaBusca(termo, String(entry.codigo_barras || entry.id));
                                            }}
                                            activeOpacity={0.8}
                                        >
                                            <Text style={styles.listaNome} numberOfLines={2}>{entry.descricao}</Text>
                                            <Text style={[styles.listaDetalhe, zerado && styles.listaZeradaTexto]} numberOfLines={1}>
                                                {zerado ? 'ZERADO' : (entry.saldo_display || '')}
                                            </Text>
                                        </TouchableOpacity>
                                    );
                                })}
                            </View>
                        ) : null}
                    </>
                )}

                {totalLinhas ? (
                    <>
                        <Text style={styles.label}>
                            Fila · {grupos.length} {grupos.length === 1 ? 'colaborador' : 'colaboradores'} · {totalLinhas} {totalLinhas === 1 ? 'item' : 'itens'}
                        </Text>
                        {grupos.map((grupo) => (
                            <View key={grupo.id} style={styles.grupo}>
                                <View style={styles.grupoTopo}>
                                    <View style={{ flex: 1 }}>
                                        <Text style={styles.grupoNome} numberOfLines={1}>{grupo.nome}{grupo.cargo ? ` (${grupo.cargo})` : ''}</Text>
                                        <Text style={styles.grupoLocal} numberOfLines={2}>{grupo.local} • {grupo.itens.length} {grupo.itens.length === 1 ? 'item' : 'itens'}</Text>
                                    </View>
                                    {canChoose ? (
                                        <TouchableOpacity style={styles.trocar} onPress={() => setTrocando(grupo.id)} activeOpacity={0.85}>
                                            <Text style={styles.trocarTexto}>Trocar</Text>
                                        </TouchableOpacity>
                                    ) : null}
                                    {grupos.length > 1 ? (
                                        <TouchableOpacity style={[styles.trocar, styles.saidaGrupo]} onPress={() => confirmarSaida([grupo], grupos)} disabled={bloqueado} activeOpacity={0.85}>
                                            <Text style={styles.saidaGrupoTexto}>Dar saída</Text>
                                        </TouchableOpacity>
                                    ) : null}
                                </View>
                                {grupo.itens.map((linha) => {
                                    const aviso = avisoSaldo(linha.codigo, linha.saldo, linha.unidade);
                                    const foto = resolvePhotoUri(linha);
                                    return (
                                        <View key={linha.id} style={[styles.linha, (aviso || linha.erro) && styles.linhaAlerta]}>
                                            <FotoItem uri={foto} style={styles.thumb} />
                                            <View style={{ flex: 1 }}>
                                                <Text style={[styles.linhaNome, (aviso || linha.erro) && styles.linhaNomeAlerta]} numberOfLines={2}>{linha.descricao}</Text>
                                                <Text style={styles.linhaQtd}>
                                                    {qtyText(linha)}{linha.tipo_custodia ? ` • ${linha.tipo_custodia === 'permanente' ? 'permanente' : 'diária'}` : ''}
                                                </Text>
                                                {aviso ? <Text style={styles.alerta}>⚠ {aviso}</Text> : null}
                                                {linha.erro ? <Text style={styles.alerta}>✖ {linha.erro}</Text> : null}
                                            </View>
                                            <View style={styles.linhaAcoes}>
                                                <View style={styles.mini}>
                                                    <TouchableOpacity style={styles.miniBtn} onPress={() => mudarQtd(grupo.id, linha.id, -1)} activeOpacity={0.8}>
                                                        <Text style={styles.miniTexto}>−</Text>
                                                    </TouchableOpacity>
                                                    <Text style={styles.miniValor}>{fmt(linha.quantidade)}</Text>
                                                    <TouchableOpacity style={styles.miniBtn} onPress={() => mudarQtd(grupo.id, linha.id, 1)} activeOpacity={0.8}>
                                                        <Text style={styles.miniTexto}>+</Text>
                                                    </TouchableOpacity>
                                                </View>
                                                <TouchableOpacity style={styles.remover} onPress={() => remover(grupo.id, linha.id)} activeOpacity={0.85}>
                                                    <Text style={styles.removerTexto}>Remover</Text>
                                                </TouchableOpacity>
                                            </View>
                                        </View>
                                    );
                                })}
                            </View>
                        ))}

                        <TouchableOpacity style={[styles.button, styles.buttonSaida, bloqueado && styles.buttonOff]} onPress={() => confirmarSaida()} disabled={bloqueado} activeOpacity={0.85}>
                            {enviando ? (
                                <ActivityIndicator color={heroPalette.bg} />
                            ) : (
                                <Text style={styles.buttonText}>{grupos.length > 1 ? 'Dar saída em tudo' : 'Dar saída'} · {totalLinhas} {totalLinhas === 1 ? 'item' : 'itens'}</Text>
                            )}
                        </TouchableOpacity>
                        <TouchableOpacity style={styles.limpar} onPress={limpar} disabled={bloqueado} activeOpacity={0.8}>
                            <Text style={styles.limparTexto}>Limpar fila</Text>
                        </TouchableOpacity>
                    </>
                ) : null}
            </ScrollView>

            <Modal visible={Boolean(trocando)} transparent animationType="fade" onRequestClose={() => setTrocando(null)}>
                <TouchableOpacity style={styles.pickerBackdrop} activeOpacity={1} onPress={() => setTrocando(null)}>
                    <View style={styles.pickerPanel} onStartShouldSetResponder={() => true}>
                        <Text style={styles.pickerTitle}>Trocar colaborador</Text>
                        <View style={styles.pickerBusca}>
                            <TextInput
                                style={[styles.input, styles.inputText]}
                                value={buscaTroca}
                                onChangeText={setBuscaTroca}
                                placeholder="Nome ou matrícula"
                                placeholderTextColor="#94a3b8"
                                autoCorrect={false}
                            />
                        </View>
                        <FlatList
                            data={filterUsers(usuarios, buscaTroca).slice(0, 40)}
                            keyExtractor={(u) => String(u.matricula)}
                            keyboardShouldPersistTaps="handled"
                            ListEmptyComponent={usuarios.length ? null : <ActivityIndicator color={heroPalette.primaryStrong} style={{ marginVertical: 24 }} />}
                            renderItem={({ item: u }) => (
                                <TouchableOpacity
                                    style={styles.pickerRow}
                                    onPress={() => trocarPara(trocando, { matricula: String(u.matricula), nome: u.nome, cargo: u.cargo || null })}
                                >
                                    <Text style={styles.pickerRowText}>{u.nome}</Text>
                                    <Text style={styles.listaDetalhe}>{[u.cargo || u.setor, u.matricula].filter(Boolean).join(' · ')}</Text>
                                </TouchableOpacity>
                            )}
                        />
                    </View>
                </TouchableOpacity>
            </Modal>

            <DoneModal done={done} />
        </KeyboardAvoidingView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    scroll: { padding: 16, paddingBottom: 40 },
    label: { color: heroPalette.textSoft, fontSize: 14, fontWeight: '800', marginTop: 16, marginBottom: 8 },
    input: { backgroundColor: '#fff', color: '#0f172a', borderRadius: 14, paddingHorizontal: 16, height: 54, fontSize: 20, fontWeight: '800' },
    inputText: { fontSize: 16, fontWeight: '700' },
    lista: { marginTop: 6, borderRadius: 12, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, overflow: 'hidden' },
    listaLinha: { paddingHorizontal: 14, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: heroPalette.border },
    listaNome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    listaDetalhe: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    listaZerada: { opacity: 0.6 },
    listaZeradaTexto: { color: '#f87171', fontWeight: '900' },
    fixo: { height: 54, borderRadius: 14, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, justifyContent: 'center', paddingHorizontal: 16 },
    fixoTexto: { color: heroPalette.text, fontSize: 16, fontWeight: '800' },
    scanButton: { height: 56, borderRadius: 16, backgroundColor: heroPalette.primaryStrong, alignItems: 'center', justifyContent: 'center' },
    scanText: { color: heroPalette.bg, fontSize: 16, fontWeight: '900' },
    codigoRow: { flexDirection: 'row', gap: 10, marginTop: 10 },
    buscarBtn: { width: 96, height: 54, borderRadius: 14, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    buscarTexto: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    atual: { padding: 14, borderRadius: 18, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    atualTopo: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    foto: { width: 64, height: 64, borderRadius: 12, backgroundColor: '#fff' },
    fotoVazia: { alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panelAlt },
    fotoVaziaTexto: { fontSize: 22 },
    atualNome: { color: heroPalette.text, fontSize: 16, fontWeight: '800' },
    atualMeta: { color: heroPalette.textMuted, fontSize: 13, marginTop: 2 },
    fechar: { width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panelAlt },
    fecharTexto: { color: heroPalette.textSoft, fontSize: 16, fontWeight: '900' },
    navegacao: { flexDirection: 'row', alignItems: 'center', justifyContent: 'flex-end', gap: 10, marginBottom: 8 },
    navSeta: { color: heroPalette.text, fontSize: 26, fontWeight: '900', lineHeight: 28 },
    navConta: { color: heroPalette.textSoft, fontSize: 14, fontWeight: '800', minWidth: 44, textAlign: 'center' },
    navOff: { opacity: 0.35 },
    chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
    chip: { paddingHorizontal: 16, paddingVertical: 10, borderRadius: 999, backgroundColor: heroPalette.panelAlt, borderWidth: 1, borderColor: heroPalette.border },
    chipOn: { backgroundColor: heroPalette.primaryStrong, borderColor: heroPalette.primaryStrong },
    chipText: { color: heroPalette.textSoft, fontSize: 15, fontWeight: '800' },
    chipTextOn: { color: heroPalette.bg },
    stepper: { flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 12 },
    stepBtn: { width: 54, height: 54, borderRadius: 14, backgroundColor: heroPalette.panelAlt, borderWidth: 1, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    stepTexto: { color: heroPalette.text, fontSize: 26, fontWeight: '800' },
    stepInput: { flex: 1, textAlign: 'center' },
    previa: { color: heroPalette.text, fontSize: 15, fontWeight: '700', marginTop: 8 },
    alerta: { color: '#f87171', fontSize: 13, fontWeight: '800', marginTop: 4 },
    button: { marginTop: 16, height: 56, borderRadius: 16, backgroundColor: heroPalette.primaryStrong, alignItems: 'center', justifyContent: 'center' },
    buttonSaida: { marginTop: 18 },
    buttonOff: { opacity: 0.5 },
    buttonText: { color: heroPalette.bg, fontSize: 17, fontWeight: '900' },
    acoes: { flexDirection: 'row', gap: 8, marginTop: 16 },
    maisUm: { flex: 1, height: 56, borderRadius: 16, borderWidth: 1, borderColor: heroPalette.primaryStrong, alignItems: 'center', justifyContent: 'center' },
    maisUmTexto: { color: heroPalette.text, fontSize: 15, fontWeight: '900' },
    saidaAgora: { flex: 1.2, height: 56, borderRadius: 16, backgroundColor: heroPalette.primaryStrong, alignItems: 'center', justifyContent: 'center' },
    grupo: { marginBottom: 12, borderRadius: 18, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, overflow: 'hidden' },
    grupoTopo: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14, paddingVertical: 12, backgroundColor: heroPalette.panelAlt },
    grupoNome: { color: heroPalette.text, fontSize: 15, fontWeight: '900' },
    grupoLocal: { color: heroPalette.textSoft, fontSize: 12, fontWeight: '700', marginTop: 2 },
    trocar: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 10, borderWidth: 1, borderColor: heroPalette.border },
    trocarTexto: { color: heroPalette.text, fontSize: 13, fontWeight: '800' },
    saidaGrupo: { backgroundColor: heroPalette.primaryStrong, borderColor: heroPalette.primaryStrong },
    saidaGrupoTexto: { color: heroPalette.bg, fontSize: 13, fontWeight: '900' },
    linha: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 12, paddingVertical: 10, borderTopWidth: 1, borderTopColor: heroPalette.border },
    linhaAlerta: { backgroundColor: 'rgba(239, 68, 68, 0.12)' },
    thumb: { width: 44, height: 44, borderRadius: 10, backgroundColor: '#fff' },
    linhaNome: { color: heroPalette.text, fontSize: 14, fontWeight: '800' },
    linhaNomeAlerta: { color: '#f87171' },
    linhaQtd: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '700', marginTop: 2 },
    linhaAcoes: { alignItems: 'flex-end', gap: 6 },
    mini: { flexDirection: 'row', alignItems: 'center', gap: 4 },
    miniBtn: { width: 32, height: 32, borderRadius: 16, backgroundColor: heroPalette.panelAlt, borderWidth: 1, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    miniTexto: { color: heroPalette.text, fontSize: 18, fontWeight: '800' },
    miniValor: { minWidth: 30, textAlign: 'center', color: heroPalette.text, fontSize: 15, fontWeight: '900' },
    remover: { paddingHorizontal: 10, paddingVertical: 6, borderRadius: 10, backgroundColor: '#dc2626' },
    removerTexto: { color: '#fff', fontSize: 12, fontWeight: '900' },
    limpar: { alignSelf: 'center', marginTop: 14, paddingHorizontal: 16, paddingVertical: 8 },
    limparTexto: { color: heroPalette.textMuted, fontSize: 14, fontWeight: '800' },
    pickerBackdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(2, 6, 23, 0.6)' },
    pickerPanel: { maxHeight: '75%', backgroundColor: heroPalette.panel, borderTopLeftRadius: 22, borderTopRightRadius: 22, paddingTop: 16, paddingBottom: 24, borderWidth: 1, borderColor: heroPalette.border },
    pickerTitle: { color: heroPalette.textMuted, fontSize: 13, fontWeight: '800', paddingHorizontal: 20, paddingBottom: 8 },
    pickerBusca: { paddingHorizontal: 16, paddingBottom: 8 },
    pickerRow: { paddingHorizontal: 20, paddingVertical: 13, borderBottomWidth: 1, borderBottomColor: heroPalette.border },
    pickerRowText: { color: heroPalette.text, fontSize: 16, fontWeight: '700' },
});
