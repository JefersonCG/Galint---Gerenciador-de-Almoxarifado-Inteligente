// Tela inicial do app (2.2.0): a Conferência.
//
// Pedido do usuário em 21/11/2026:
// - no lugar do círculo azul, a câmera do código de barras fica sempre ligada dentro do círculo,
//   mas só lê quando a pessoa toca nele;
// - "Consultar estoque" sai: a consulta é a própria conferência (todos veem foto, nome e saldo;
//   só quem tem "Pode alterar o estoque" grava a quantidade). A busca por nome usa a base do
//   celular (services/localDb.js), que a sincronização mantém igual à do servidor;
// - avisos mais visíveis (ninguém olha o Telegram): faixa na tela, sino com número e alerta do
//   celular quando chega aviso novo com o app aberto;
// - menu ☰ enxuto: Conferência, Movimento de material, Avisos, Painel e Sair.
// Em 23/11/2026 (2.2.6): código que não existe no GALINT pergunta "Deseja cadastrar?" (só para quem
// lança entrada) e abre o mesmo "Lançar entrada" com os campos do item novo; na volta, o item abre aqui.
// Em 25/11/2026 (2.4.0): com itens guardados na Fila de saída, o menu ☰ mostra "Fila de saída" com o número
// (pedido do usuário: se o app fechar, o que estava sendo retirado volta).
// Em 26/11/2026 (2.5.0), pedidos do usuário:
// - menu ☰ sem textos explicativos; Retirada (simples e várias juntas, com o número da fila) e Devolução no
//   lugar de "Movimento de material"; "Será que temos!?" (busca pela foto) em destaque, com contorno sutil na cor
//   do sistema;
// - "App só de retirada" (marcado em Usuários; celular da supervisão e zeladoria: RAPHAEL, ISAÍAS, FELIPE e
//   ANDERSON): a tela inicial são três botões (Retirada, Devolução, Será que temos!?) e o menu fica sem Painel,
//   Configurações e "Atualizar a base agora" (a base se atualiza sozinha).
// Em 27/11/2026 (2.6.1), comandos de voz: "retirada lâmpada bolbo 9w kian 6 unidades" abre a Retirada com o item e
// a quantidade; "devolução …" abre a Devolução; "alteração/conferir …" abre a conferência do item. Com mais de um
// item parecido, a lista aparece com a faixa do comando e o toque no item faz o comando. Sem comando, o toque no
// item da lista pergunta: Retirada, Devolução ou Alteração. O app só de retirada ganha o 🎤 embaixo dos três botões.
// Em 27/11/2026 (2.6.2): quem retira/devolve e o local ditos no comando ("retirada por Gláucia de 5 papel toalhas
// para local das áreas comuns") vão para a tela seguinte, também depois de escolher o item na lista; "custódia
// <ferramenta ou pessoa>" abre com quem está cada ferramenta (e a opção Custódia no item que é ferramenta).
// Em 30/11/2026 (2.7.3), pedidos do usuário com print da tela (item novo "pendente de cadastro" + faixa "2 avisos
// novos"):
// - "ao finalizar um registro de entrada de material, essa tela não deve aparecer mais": depois de concluir o
//   registro (EntradaNF), a tela abre limpa; antes abria o item cadastrado ou mantinha o card do item;
// - "essas mensagens de notificações não apareçam mais aí em cima; podem ficar só mostrando a quantidade no
//   sininho": saem a faixa de avisos novos e o alerta do celular; fica o número no 🔔;
// - supervisores e zeladores ("App só de retirada"): "só apareça o ícone de retirada, devolução e Será que
//   temos!?": sai o 🎤 grande de baixo dos três botões (o 🎤 continua dentro da Retirada e da Devolução).
// Em 03/12/2026 (2.9.5), pedidos do usuário:
// - "coloque nos menus a opção de escolher o semicírculo e o três traços, no caso é um toggle": o ☰ do cabeçalho só
//   aparece com os três traços escolhidos (services/tipoMenu.js); com o semicírculo, só o MenuRadial;
// - "remove do APK: Olá, JEFERSON e 1072 itens atualizados": sai a linha de cima (saudação e situação da base; a
//   situação segue no cabeçalho do ☰);
// - no ☰, "um menu Configurações e dentro terá: Entrar no computador e Painel de configurações" (mais o toggle do
//   semicírculo) "e um outro menu chamado Fiscal, que irá ter: Ler NF, Pré-cadastrados, Relatórios". Os dois abrem e
//   fecham no toque, dentro do próprio ☰.
//
// A tela também cuida da sessão (sinal de vida, inatividade) e da sincronização da base.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    AppState,
    Dimensions,
    FlatList,
    Keyboard,
    KeyboardAvoidingView,
    Modal,
    Platform,
    ScrollView,
    StyleSheet,
    Switch,
    Text,
    TouchableOpacity,
    Vibration,
    View,
} from 'react-native';
import TextInput from '../components/UpperTextInput';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useIsFocused } from '@react-navigation/native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { CameraView, useCameraPermissions } from 'expo-camera';

import ApiService from '../services/api';
import { tirarPedidoTelaInicialLimpa } from '../services/telaInicial';
import HeartbeatService from '../services/heartbeatService';
import InactivityService from '../services/inactivityService';
import SyncService from '../services/dbSync';
import { getItemByCodigo, listarTodosItens } from '../services/localDb';
import { buscarComNota, buscarMaterial, interpretarComando, vencedorClaro } from '../utils/buscaFalada';
import { pessoasParaVoz } from '../services/pessoasVoz';
import BotaoVoz from '../components/BotaoVoz';
import { contarFila } from '../services/filaSaida';
import { subscribeNotifyInboxChanged } from '../services/notifyEvents';
import StockCountPanel from '../components/StockCountPanel';
import ItemPhotoLinkModal from '../components/ItemPhotoLinkModal';
import { ENTRADAS_FISCAIS_NO_APP } from '../config/features';
import { isRegistrableCode } from '../utils/itemCode';
import { extrairChave, podeEnviarNF, podeLerNF } from '../utils/chaveNF';
import { documentoCompartilhado } from '../services/documento';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';
import { SEMICIRCULO, TRACOS, definirTipoMenu, useTipoMenu } from '../services/tipoMenu';

const { width: SCREEN_WIDTH } = Dimensions.get('window');
const CIRCLE = Math.round(Math.min(SCREEN_WIDTH * 0.72, 300));
// Máscara em anel da cor do fundo: no Android a prévia da câmera não respeita borda redonda, então
// um anel grosso cobre os cantos do quadrado (precisa de pelo menos 21% do diâmetro).
const MASK = Math.ceil(CIRCLE * 0.22) + 2;
// A planilha usa Code128; as embalagens costumam ter EAN/UPC.
const BARCODE_TYPES = ['code128', 'ean13', 'ean8', 'upc_a', 'upc_e', 'code39', 'code93', 'itf14', 'qr'];
const CAPTURE_WINDOW_MS = 700; // toque logo depois de o código aparecer: usa o que já foi visto
const ARMED_MS = 4000; // sem código à vista no toque: espera até 4 s pelo primeiro que aparecer
const INBOX_POLL_MS = 30 * 1000;

function getUserRole(user) {
    if (!user) return 'operacional';
    const cargo = String(user.cargo || '').toLowerCase().trim();
    const setor = String(user.setor || '').toLowerCase().trim();
    const isAdmin = user.is_admin === true || user.is_admin === 1 || String(user.is_admin || '').trim() === '1';
    if (isAdmin || cargo.includes('almoxarif') || cargo === 'master') return 'master';
    if (cargo.includes('gerente') || setor.includes('gerenc') || setor.includes('adm') || cargo.includes('supervisor') || setor.includes('supervisor')) return 'gerencia';
    return 'operacional';
}

function roleLabel(role) {
    if (role === 'master') return 'Master';
    if (role === 'gerencia') return 'Gerência';
    return 'Operação';
}

function syncLabel(status) {
    if (!status.lastSyncAt) return status.online ? 'Baixando a base...' : 'Sem conexão';
    if (!status.online) return `Sem conexão • ${status.count} itens no celular`;
    const seconds = Math.max(0, Math.round((Date.now() - status.lastSyncAt) / 1000));
    const when = seconds < 60 ? 'agora' : `há ${Math.round(seconds / 60)} min`;
    return `${status.count} itens • atualizada ${when}`;
}

// 2.6.1: comandos de voz e opções do item tocado na lista.
const estaZerado = (entry) => !(Number(entry?.quantidade ?? entry?.saldo ?? 0) > 0);
const ACOES = { retirada: ['📤', 'Retirada'], devolucao: ['📥', 'Devolução'], alterar: ['✏️', 'Alteração'], custodia: ['🧰', 'Custódia'] };
const ehFerramenta = (entry) => String(entry?.categoria || '').toLowerCase().includes('ferrament');
const COM_ACENTO = { peca: 'peça', pecas: 'peças', galao: 'galão', galoes: 'galões' };
const qtdFalada = (comando) => (comando?.quantidade != null
    ? `${String(comando.quantidade).replace('.', ',')} ${COM_ACENTO[comando.unidade] || comando.unidade || ''}`.trim()
    : '');

export default function EstoqueScreen({ navigation, route }) {
    const [user, setUser] = useState(route.params?.user || null);
    const [permission, requestPermission] = useCameraPermissions();
    const insets = useSafeAreaInsets();
    const isFocused = useIsFocused();
    const [appActive, setAppActive] = useState(AppState.currentState === 'active');
    const [menuOpen, setMenuOpen] = useState(false);
    const [grupoMenu, setGrupoMenu] = useState(null); // submenu aberto no ☰: 'fiscal' ou 'config'
    const tipoMenu = useTipoMenu();
    // 2.11.0: no modo círculo a tela inicial (Estoque) fica limpa, só com o botão do menu no meio; a Conferência (câmera)
    // abre pela rota Conferencia (route.params.conferir). Com os três traços, a tela inicial segue como antes.
    const conferir = route.params?.conferir === true;
    const telaLimpa = tipoMenu === SEMICIRCULO && route.name === 'Estoque' && !conferir;
    const [torch, setTorch] = useState(false);
    const [armed, setArmed] = useState(false);
    const [panel, setPanel] = useState(null); // { item, loading, note }
    const [notice, setNotice] = useState(null); // { tone, text }
    const [counted, setCounted] = useState(0);
    const [search, setSearch] = useState('');
    const [results, setResults] = useState([]);
    const [sync, setSync] = useState(SyncService.getStatus());
    const [inbox, setInbox] = useState({ unread: 0 });
    const [itemMenu, setItemMenu] = useState(false); // ☰ do item lido (lançar entrada com NF)
    const [photoModal, setPhotoModal] = useState(false); // foto do item pelo link
    const [missing, setMissing] = useState(null); // código lido que não existe: pergunta se cadastra
    const [comando, setComando] = useState(null); // comando falado à espera do item: { acao, quantidade, modo, unidade }
    const [escolha, setEscolha] = useState(null); // item tocado na lista: Retirada, Devolução ou Alteração
    const abrindo = useRef(false);
    const lastSeen = useRef({ code: '', at: 0 });
    const armedUntil = useRef(0);
    const lookupId = useRef(0);
    const cameraRef = useRef(null); // 2.11.2: a foto do círculo vai para o servidor ler os números
    const lendoNumeros = useRef(false);

    const role = useMemo(() => getUserRole(user), [user]);
    const soRetirada = user?.app_so_retirada === true || user?.app_so_retirada === 1;
    // Retirada e Devolução: como o antigo "Movimento de material", que a gerência não via; o app só de
    // retirada vê sempre.
    const podeMovimentar = soRetirada || role !== 'gerencia';
    // Lançar entrada com NF usa a rota dos documentos fiscais: só administradores (como no servidor).
    const canLaunchEntry = user?.is_admin === true || user?.is_admin === 1 || String(user?.is_admin || '') === '1';
    // Alteração = a conferência do item (o painel de contagem); o app só de retirada não tem.
    const podeAlterar = !soRetirada;
    // 2.9.0: Ler NF pelo app (chave na conferência, PDF, pré-cadastrados): administrador ou "Pode alterar o estoque".
    const podeNF = podeLerNF(user);
    // 2.9.9: Upload NFs (quem lê NF e quem tem "Pode enviar NF").
    const podeEnviar = podeEnviarNF(user);
    const cameraActive = Boolean(permission?.granted) && isFocused && appActive && !menuOpen && !panel && !search && !soRetirada;

    // ---------- sessão e sincronização ----------
    useEffect(() => {
        if (!route.params?.user) {
            AsyncStorage.getItem('user')
                .then((stored) => stored && setUser(JSON.parse(stored)))
                .catch(() => {});
        } else {
            AsyncStorage.setItem('user', JSON.stringify(route.params.user)).catch(() => {});
        }

        SyncService.start();
        const removeSync = SyncService.addListener(() => setSync(SyncService.getStatus()));
        HeartbeatService.start();
        InactivityService.start(() => {
            Alert.alert('Sessão encerrada', 'Você saiu por inatividade (6 minutos sem uso).', [
                {
                    text: 'OK',
                    onPress: () => {
                        HeartbeatService.stop();
                        InactivityService.stop();
                        SyncService.stop();
                        ApiService.logout().catch(() => {});
                        navigation.reset({ index: 0, routes: [{ name: 'Login' }] });
                    },
                },
            ], { cancelable: false });
        });
        const appStateSub = AppState.addEventListener('change', (state) => setAppActive(state === 'active'));

        return () => {
            removeSync();
            appStateSub.remove();
            HeartbeatService.stop();
            InactivityService.stop();
            SyncService.stop();
        };
    }, [navigation, route.params?.user]);

    useEffect(() => {
        if (permission && !permission.granted && permission.canAskAgain) requestPermission();
    }, [permission, requestPermission]);

    // 2.7.0: plantão (07h às 19h, marcado em Usuários). No fim, o app sai sozinho. Pedido do usuário em 27/11/2026:
    // "sempre que encerrar essa carga horária o sistema deslogará o usuário, para ninguém usar o usuário dele". O
    // servidor também recusa todo pedido depois do fim (token vence e /api/mobile responde "Plantão encerrado").
    const plantaoAte = Number(user?.plantao?.ate) || 0;
    useEffect(() => {
        if (!plantaoAte) return undefined;
        let saiu = false;
        const conferir = () => {
            if (saiu || Date.now() < plantaoAte) return;
            saiu = true;
            HeartbeatService.stop();
            InactivityService.stop();
            SyncService.stop();
            ApiService.logout().catch(() => {});
            navigation.reset({ index: 0, routes: [{ name: 'Login', params: { fromLogout: true, aviso: 'Plantão encerrado.' } }] });
        };
        conferir();
        const timer = setInterval(conferir, 30000);
        const sub = AppState.addEventListener('change', (estado) => {
            if (estado === 'active') conferir();
        });
        return () => {
            clearInterval(timer);
            sub.remove();
        };
    }, [navigation, plantaoAte]);

    // O rótulo "atualizada agora / há N min" anda sozinho.
    useEffect(() => {
        const timer = setInterval(() => setSync(SyncService.getStatus()), 20000);
        return () => clearInterval(timer);
    }, []);

    // ---------- avisos ----------
    // 2.7.3: só o número no 🔔 (sem faixa na tela e sem alerta do celular), pedido do usuário em 30/11/2026.
    const loadInbox = useCallback(async () => {
        const result = await ApiService.getNotifyInbox(1, 1);
        if (!result?.success) return;
        setInbox({ unread: Number(result.unread_count || 0) });
    }, []);

    useEffect(() => {
        if (!isFocused || !appActive) return undefined;
        loadInbox();
        const timer = setInterval(loadInbox, INBOX_POLL_MS);
        const unsubscribe = subscribeNotifyInboxChanged(() => loadInbox());
        return () => {
            clearInterval(timer);
            unsubscribe();
        };
    }, [appActive, isFocused, loadInbox]);

    const openNotifications = useCallback(() => {
        InactivityService.recordActivity();
        setMenuOpen(false);
        navigation.navigate('Notifications');
    }, [navigation]);

    // ---------- leitura e consulta ----------
    const lookup = useCallback(async (rawCode) => {
        const code = String(rawCode || '').trim();
        if (!code) return;
        InactivityService.recordActivity();
        Keyboard.dismiss();
        const requestId = ++lookupId.current;
        Vibration.vibrate(50);
        setArmed(false);
        armedUntil.current = 0;
        setNotice(null);
        setSearch('');
        setResults([]);

        // 2.9.0: chave de acesso (código de barras do DANFE ou QR da NFC-e) abre o Ler NF com a NF identificada.
        const chaveNF = extrairChave(code);
        if (chaveNF) {
            setPanel(null);
            if (podeNF) navigation.navigate('LerNF', { user, chave: chaveNF });
            else setNotice({ tone: 'error', text: 'Chave de NF: só administrador ou quem pode alterar o estoque.' });
            return;
        }

        const local = await getItemByCodigo(code).catch(() => null);
        const localItem = local ? { ...local, codigo: local.codigo_barras || local.id || code } : null;
        if (requestId !== lookupId.current) return;
        setPanel({ item: localItem || { codigo: code, descricao: 'Procurando...' }, loading: true, note: '' });

        const result = await ApiService.buscarItemContagem(code);
        if (requestId !== lookupId.current) return;
        if (result.success && result.item) {
            setPanel({ item: { ...localItem, ...result.item }, loading: false, note: '' });
            return;
        }
        if (result.authError) {
            Alert.alert('Sessão', result.message || 'Faça login novamente.');
        }
        if (result.notFound && !localItem) {
            setPanel(null);
            Vibration.vibrate([0, 80, 80, 80]);
            if (canLaunchEntry && isRegistrableCode(code)) {
                setMissing(code);
                return;
            }
            setNotice({ tone: 'error', text: `Código ${code} não encontrado no GALINT.` });
            return;
        }
        if (localItem) {
            // Sem resposta do servidor: mostra o que a base do celular tem, só para consulta.
            setPanel({
                item: { ...localItem, pode_ajustar: false },
                loading: false,
                note: result.notFound ? 'O servidor não achou este código.' : (result.message || 'Sem conexão: só consulta agora.'),
            });
            return;
        }
        setPanel(null);
        setNotice({ tone: 'error', text: result.message || 'Não foi possível buscar o item.' });
    }, [canLaunchEntry, navigation, podeNF, user]);

    // Voltou de outra tela com um item aberto: o saldo dele se atualiza sozinho.
    // 2.7.3: voltou de um registro de entrada concluído (item novo ou que já existia): a tela abre limpa, sem o
    // item. Antes o item cadastrado abria aqui ("pendente de cadastro") e o usuário pediu que não aparecesse mais.
    const wasFocused = useRef(isFocused);
    useEffect(() => {
        const codigo = panel?.item?.codigo;
        if (isFocused && !wasFocused.current && tirarPedidoTelaInicialLimpa()) {
            Keyboard.dismiss();
            lookupId.current += 1;
            setPanel(null);
            setNotice(null);
            setSearch('');
            lastSeen.current = { code: '', at: 0 };
        } else if (isFocused && !wasFocused.current && codigo && !panel?.loading) {
            ApiService.buscarItemContagem(codigo).then((result) => {
                if (!result?.success || !result.item) return;
                setPanel((current) => (current && current.item?.codigo === codigo
                    ? { ...current, item: { ...current.item, ...result.item } }
                    : current));
            });
        }
        wasFocused.current = isFocused;
    }, [isFocused, panel?.item?.codigo, panel?.loading]);

    const onBarcode = useCallback(({ data }) => {
        const code = String(data || '').trim();
        if (!code) return;
        lastSeen.current = { code, at: Date.now() };
        if (armedUntil.current && armedUntil.current >= Date.now()) {
            armedUntil.current = 0;
            lookup(code);
        }
    }, [lookup]);

    // 2.11.2 (17/12/2026): o código de barras não apareceu (cortado, amassado, com brilho). Em vez de só avisar
    // "nenhum código lido", a foto do círculo vai para o servidor, que lê os NÚMEROS impressos e devolve a chave da
    // NF ou o código do item — era o que faltava para a NF da foto do usuário, com o código de barras cortado.
    const lerPelosNumeros = useCallback(async () => {
        if (lendoNumeros.current) return;
        if (!cameraRef.current?.takePictureAsync) {
            setNotice({ tone: 'error', text: 'NENHUM CÓDIGO LIDO. APROXIME O CÓDIGO DO CÍRCULO E TOQUE DE NOVO.' });
            return;
        }
        lendoNumeros.current = true;
        const requestId = lookupId.current; // se a pessoa ler outra coisa enquanto isso, esta leitura é abandonada
        setNotice({ tone: 'info', text: 'LENDO OS NÚMEROS...' });
        try {
            const foto = await cameraRef.current.takePictureAsync({ quality: 0.8, skipProcessing: true });
            if (!foto?.uri) throw new Error('sem foto');
            const resposta = await ApiService.lerNumerosDaFoto(foto.uri, 'tudo');
            if (requestId !== lookupId.current) return;
            const dados = resposta?.data || {};
            if (resposta?.success && dados.chave) {
                setNotice(null);
                if (podeNF) navigation.navigate('LerNF', { user, chave: dados.chave });
                else setNotice({ tone: 'error', text: 'CHAVE DE NF: SÓ ADMINISTRADOR OU QUEM PODE ALTERAR O ESTOQUE.' });
                return;
            }
            if (resposta?.success && dados.codigo) {
                lookup(dados.codigo);
                return;
            }
            setNotice({ tone: 'error', text: resposta?.message || 'NENHUM CÓDIGO LIDO. APROXIME E TOQUE DE NOVO.' });
        } catch (erro) {
            if (requestId === lookupId.current) {
                setNotice({ tone: 'error', text: 'NENHUM CÓDIGO LIDO. APROXIME O CÓDIGO DO CÍRCULO E TOQUE DE NOVO.' });
            }
        } finally {
            lendoNumeros.current = false;
        }
    }, [lookup, navigation, podeNF, user]);

    // Só lê quando a pessoa toca no círculo.
    const capture = useCallback(() => {
        InactivityService.recordActivity();
        Keyboard.dismiss();
        if (!permission?.granted) {
            requestPermission();
            return;
        }
        const seen = lastSeen.current;
        if (seen.code && Date.now() - seen.at <= CAPTURE_WINDOW_MS) {
            lookup(seen.code);
            return;
        }
        armedUntil.current = Date.now() + ARMED_MS;
        setArmed(true);
        setNotice(null);
        setTimeout(() => {
            if (armedUntil.current && armedUntil.current <= Date.now()) {
                armedUntil.current = 0;
                setArmed(false);
                lerPelosNumeros();
            }
        }, ARMED_MS + 100);
    }, [lerPelosNumeros, lookup, permission?.granted, requestPermission]);

    const closePanel = useCallback(() => {
        Keyboard.dismiss();
        lookupId.current += 1;
        setPanel(null);
        lastSeen.current = { code: '', at: 0 };
    }, []);

    const onSaved = useCallback((item, result) => {
        setCounted((total) => total + 1);
        const before = item?.saldo_display || '';
        const after = result?.saldo_display || '';
        setNotice({
            tone: 'success',
            text: result?.changed ? `${item?.descricao}: ${before} → ${after}` : `${item?.descricao}: já estava certo (${after || before}).`,
        });
        closePanel();
    }, [closePanel]);

    useEffect(() => {
        const term = search.trim();
        if (!term) {
            setResults([]);
            return undefined;
        }
        // 2.6.0: a mesma busca da voz (código, "20 amperes", "fio de 2 e meio", abreviações), zerados incluídos.
        const timer = setTimeout(() => {
            listarTodosItens().then((itens) => setResults(buscarMaterial(itens, term, { limite: 60 }))).catch(() => setResults([]));
        }, 180);
        return () => clearTimeout(timer);
    }, [search]);

    // ---------- menu e cabeçalho ----------
    const go = useCallback((screen, params = {}) => {
        InactivityService.recordActivity();
        setMenuOpen(false);
        navigation.navigate(screen, { user, ...params });
    }, [navigation, user]);

    // 2.9.0: PDF ou foto da NF que chegou por "Compartilhar → GALINT" (ou "Abrir com"): abre o Ler NF com ele.
    useEffect(() => {
        let vivo = true;
        const conferirCompartilhado = async () => {
            const arquivo = await documentoCompartilhado();
            if (!vivo || !arquivo) return;
            if (!podeNF) {
                // 2.9.9: quem só pode enviar NF manda o PDF compartilhado para a fila Uploads NFs.
                const pdf = String(arquivo?.tipo || '').toLowerCase() === 'application/pdf' || /\.pdf$/i.test(String(arquivo?.nome || ''));
                if (podeEnviar && pdf) {
                    navigation.navigate('UploadNFs', { user, arquivos: [arquivo], envioId: Date.now() });
                    return;
                }
                Alert.alert('Ler NF', 'Só administrador ou quem pode alterar o estoque.');
                return;
            }
            navigation.navigate('LerNF', { user, arquivo });
        };
        conferirCompartilhado();
        const sub = AppState.addEventListener('change', (estado) => {
            if (estado === 'active') conferirCompartilhado();
        });
        return () => {
            vivo = false;
            sub.remove();
        };
    }, [navigation, podeEnviar, podeNF, user]);

    // ---------- comandos de voz (2.6.1) ----------
    // Pedido do usuário em 27/11/2026: "eu falo 'Retirada lâmpada bolbo 9w kian 6 unidades' e ele abre a retirada com
    // o material que pedi e a quantidade; se só falar o material e ele achar, ao clicar no item quero a opção de fazer
    // alteração, retirada ou devolução". Sem palavra de comando, a fala é só busca (como na 2.6.0).
    useEffect(() => {
        if (!search.trim()) setComando(null);
    }, [search]);

    const executar = useCallback(async (acao, entry, pedido = null) => {
        const codigo = String(entry?.codigo_barras || entry?.id || '').trim();
        setEscolha(null);
        setComando(null);
        if (!codigo || abrindo.current) return;
        if (acao === 'alterar') {
            if (podeAlterar) lookup(codigo);
            return;
        }
        if (acao === 'custodia') {
            go('Custodia', { codigo, titulo: entry?.descricao || codigo });
            return;
        }
        if (!podeMovimentar) return;
        if (acao === 'retirada' && estaZerado(entry)) {
            Alert.alert('Estoque zerado', entry?.descricao || codigo);
            return;
        }
        abrindo.current = true;
        const item = await ApiService.buscarItemPorCodigo(codigo).catch(() => null);
        abrindo.current = false;
        if (!item) {
            Alert.alert('Não encontrado', ApiService.lastItemLookupFailure === 'network' ? 'Sem conexão com o servidor.' : `O código ${codigo} não está cadastrado.`);
            return;
        }
        Keyboard.dismiss();
        setSearch('');
        const fala = {
            ...(pedido?.quantidade != null ? { quantidadeFalada: pedido.quantidade, modoFalado: pedido.modo || null } : {}),
            ...(pedido?.pessoa ? { pessoaFalada: pedido.pessoa } : {}),
        };
        if (acao === 'retirada') go('FilaSaida', { scannedItem: item, ...fala, ...(pedido?.local ? { localFalado: pedido.local } : {}) });
        else go('Devolver', { item, ...fala });
    }, [go, lookup, podeAlterar, podeMovimentar]);

    const ouvirComando = useCallback(async (frase) => {
        InactivityService.recordActivity();
        let pedido = interpretarComando(frase);
        if (pedido.acao === 'custodia') {
            // "custódia" (todas), "custódia furadeira", "com quem está a trena", "custódia da Gláucia"
            setComando(null);
            go('Custodia', { filtro: pedido.material });
            return;
        }
        const permitido = pedido.acao === 'alterar' ? podeAlterar : podeMovimentar;
        if (!pedido.acao || !permitido) {
            setComando(null);
            setSearch(pedido.acao ? pedido.material || frase : frase);
            return;
        }
        // 2.7.5, pedido do usuário em 01/12/2026: "quando dermos um comando de devolução de qualquer material, quero que
        // apareça a lista de todos os materiais que saíram no dia corrente; então eu escolho e dou a devolução". A
        // Devolução recebe a frase e mostra as saídas de hoje, com o que bate com o material dito em cima.
        if (pedido.acao === 'devolucao') {
            setComando(null);
            go('Devolucao', { falaRecebida: frase, falaId: Date.now() });
            return;
        }
        // 2.6.2: "retirada por Gláucia … para local …": a lista de pessoas diz onde o nome acaba
        if (pedido.acao !== 'alterar') pedido = interpretarComando(frase, { pessoas: await pessoasParaVoz() });
        if (!pedido.material) {
            // Só "retirada" ou "devolução" (com ou sem quem e onde): abre a tela ("conferência" sozinha é esta tela).
            setComando(null);
            if (pedido.acao === 'retirada') {
                go('FilaSaida', { ...(pedido.pessoa ? { pessoaFalada: pedido.pessoa } : {}), ...(pedido.local ? { localFalado: pedido.local } : {}) });
            } else if (pedido.acao === 'devolucao') go('Devolucao');
            return;
        }
        const itens = await listarTodosItens().catch(() => []);
        const achados = buscarComNota(itens, pedido.material, { limite: 60 });
        const certo = vencedorClaro(achados);
        if (certo) {
            executar(pedido.acao, certo, pedido);
            return;
        }
        if (!achados.length && pedido.acao === 'alterar') {
            lookup(pedido.material); // código que a base do celular ainda não tem: o servidor procura
            return;
        }
        setComando(pedido);
        setSearch(pedido.material);
    }, [executar, go, lookup, podeAlterar, podeMovimentar]);

    // Toque no item da lista: com comando falado, faz o comando; senão pergunta (Retirada, Devolução, Alteração).
    const tocarItem = useCallback((entry) => {
        InactivityService.recordActivity();
        if (comando?.acao) {
            executar(comando.acao, entry, comando);
            return;
        }
        const opcoes = [podeMovimentar && 'retirada', podeMovimentar && 'devolucao', podeAlterar && 'alterar', ehFerramenta(entry) && 'custodia'].filter(Boolean);
        if (opcoes.length === 1) {
            executar(opcoes[0], entry);
            return;
        }
        Keyboard.dismiss();
        setEscolha(entry);
    }, [comando, executar, podeAlterar, podeMovimentar]);

    // Fila de saída guardada no celular: aparece no menu com o número de itens.
    const [naFila, setNaFila] = useState(0);
    useEffect(() => {
        if (!menuOpen && !(soRetirada && isFocused)) return undefined;
        let ativo = true;
        contarFila(user).then((total) => {
            if (ativo) setNaFila(total);
        });
        return () => {
            ativo = false;
        };
    }, [isFocused, menuOpen, soRetirada, user]);

    const logout = useCallback(() => {
        setMenuOpen(false);
        Alert.alert('Sair', 'Sair do GALINT neste celular?', [
            { text: 'Cancelar', style: 'cancel' },
            {
                text: 'Sair',
                style: 'destructive',
                onPress: () => {
                    HeartbeatService.stop();
                    InactivityService.stop();
                    SyncService.stop();
                    ApiService.logout().catch(() => {});
                    navigation.reset({ index: 0, routes: [{ name: 'Login', params: { fromLogout: true } }] });
                },
            },
        ]);
    }, [navigation]);

    const refreshBase = useCallback(async () => {
        setMenuOpen(false);
        setNotice({ tone: 'info', text: 'Atualizando a base do celular...' });
        await SyncService.syncNow({ full: true });
        const status = SyncService.getStatus();
        setSync(status);
        setNotice(status.online && !status.lastError
            ? { tone: 'success', text: `Base atualizada: ${status.count} itens.` }
            : { tone: 'error', text: status.lastError || 'Sem conexão com o servidor.' });
    }, []);

    useLayoutEffect(() => {
        const opcoes = {
            title: conferir ? 'Conferência' : 'GALINT',
            headerShown: !telaLimpa, // a tela inicial limpa (modo círculo) não tem cabeçalho, como no app da Pipoca
            headerRight: () => (
                <TouchableOpacity onPress={openNotifications} style={[styles.headerButton, inbox.unread > 0 && styles.headerBellOn]} accessibilityLabel={`Avisos${inbox.unread ? `, ${inbox.unread} novos` : ''}`}>
                    <Text style={styles.headerBell}>🔔</Text>
                    {inbox.unread > 0 ? (
                        <View style={styles.headerBadge}>
                            <Text style={styles.headerBadgeText}>{inbox.unread > 99 ? '99+' : inbox.unread}</Text>
                        </View>
                    ) : null}
                </TouchableOpacity>
            ),
        };
        // Só na tela inicial (Estoque) o cabeçalho tem o ☰ (três traços) ou nada; na Conferencia fica o "← Voltar" padrão.
        if (route.name === 'Estoque') {
            opcoes.headerLeft = () => (tipoMenu === TRACOS ? (
                <TouchableOpacity onPress={() => { InactivityService.recordActivity(); setGrupoMenu(null); setMenuOpen(true); }} style={styles.headerButton} accessibilityLabel="Abrir menu">
                    <Text style={styles.headerHamburger}>☰</Text>
                </TouchableOpacity>
            ) : null);
        }
        navigation.setOptions(opcoes);
    }, [conferir, inbox.unread, navigation, openNotifications, route.name, telaLimpa, tipoMenu]);

    const menuEntry = (icon, label, onPress, badge = 0, destaque = false) => (
        <TouchableOpacity key={label} style={[styles.menuEntry, destaque && styles.menuEntryDestaque]} onPress={onPress} activeOpacity={0.8}>
            <Text style={styles.menuEntryIcon}>{icon}</Text>
            <View style={{ flex: 1 }}>
                <Text style={[styles.menuEntryLabel, destaque && styles.menuEntryLabelDestaque]}>{label}</Text>
            </View>
            {badge > 0 ? (
                <View style={styles.menuBadge}>
                    <Text style={styles.menuBadgeText}>{badge > 99 ? '99+' : badge}</Text>
                </View>
            ) : null}
        </TouchableOpacity>
    );

    // Submenu do ☰ (2.9.5): Fiscal e Configurações abrem e fecham no toque, com as opções logo abaixo, recuadas.
    const menuGrupo = (chave, icon, label, filhos) => {
        const lista = filhos.filter(Boolean);
        if (!lista.length) return null;
        const aberto = grupoMenu === chave;
        return (
            <View key={chave}>
                <TouchableOpacity style={styles.menuEntry} onPress={() => { InactivityService.recordActivity(); setGrupoMenu(aberto ? null : chave); }} activeOpacity={0.8} accessibilityState={{ expanded: aberto }}>
                    <Text style={styles.menuEntryIcon}>{icon}</Text>
                    <View style={{ flex: 1 }}>
                        <Text style={styles.menuEntryLabel}>{label}</Text>
                    </View>
                    <Text style={styles.menuChevron}>{aberto ? '▾' : '›'}</Text>
                </TouchableOpacity>
                {aberto ? <View style={styles.menuSub}>{lista}</View> : null}
            </View>
        );
    };

    const sideMenu = (
        <Modal visible={menuOpen} transparent animationType="fade" onRequestClose={() => setMenuOpen(false)}>
            <View style={styles.menuBackdrop}>
                <View style={[styles.menuPanel, { paddingTop: insets.top + 16 }]}>
                    <View style={styles.menuHeader}>
                        <Text style={styles.menuTitle}>GALINT</Text>
                        <Text style={styles.menuUser}>{user?.nome || user?.username || 'Usuário'}</Text>
                        <Text style={styles.menuMeta}>{roleLabel(role)} • {syncLabel(sync)}</Text>
                    </View>
                    <ScrollView contentContainerStyle={[styles.menuList, { paddingBottom: insets.bottom + 24 }]}>
                        {soRetirada ? null : menuEntry('📷', 'Conferência', () => setMenuOpen(false))}
                        {/* 2.9.8: itens que precisam de contagem; o toque abre o painel da conferência */}
                        {podeNF && !soRetirada ? menuEntry('📋', 'Saldo a conferir', () => go('SaldoConferir')) : null}
                        {podeMovimentar ? menuEntry('📤', 'Retirada', () => go('FilaSaida'), naFila) : null}
                        {podeMovimentar ? menuEntry('📥', 'Devolução', () => go('Devolucao')) : null}
                        {menuEntry('🔎', 'Será que temos!?', () => go('SeraQueTemos'), 0, true)}
                        {menuGrupo('fiscal', '🧾', 'Fiscal', [
                            podeNF ? menuEntry('🧾', 'Ler NF', () => go('LerNF')) : null,
                            podeNF ? menuEntry('🖼️', 'Pré-cadastrados', () => go('PreCadastrados')) : null,
                            podeEnviar ? menuEntry('📨', 'Upload NFs', () => go('UploadNFs')) : null,
                            ENTRADAS_FISCAIS_NO_APP && !soRetirada ? menuEntry('📑', 'Entradas fiscais', () => go('DocumentosFiscais')) : null,
                            canLaunchEntry && !soRetirada ? menuEntry('📊', 'Relatórios', () => go('Reports')) : null,
                        ])}
                        {menuEntry('🔔', 'Avisos', openNotifications, inbox.unread)}
                        {soRetirada ? null : menuEntry('⟳', 'Atualizar a base agora', refreshBase)}
                        {menuGrupo('config', '⚙️', 'Configurações', [
                            /* 2.7.6: login do site pelo QR, como o Pipocas (EntrarComputadorScreen) */
                            menuEntry('💻', 'Entrar no computador', () => go('EntrarComputador')),
                            soRetirada ? null : menuEntry('🗂️', 'Painel de configurações', () => go('Menu')),
                            <View key="tipo-menu" style={styles.menuEntry}>
                                <Text style={styles.menuEntryIcon}>◐</Text>
                                <View style={{ flex: 1 }}>
                                    <Text style={styles.menuEntryLabel}>Círculo</Text>
                                </View>
                                <Switch
                                    value={tipoMenu === SEMICIRCULO}
                                    onValueChange={(ligado) => {
                                        InactivityService.recordActivity();
                                        if (ligado) setMenuOpen(false);
                                        definirTipoMenu(ligado ? SEMICIRCULO : TRACOS);
                                    }}
                                    trackColor={{ false: heroPalette.border, true: heroPalette.primary }}
                                    thumbColor={tipoMenu === SEMICIRCULO ? heroPalette.primaryStrong : '#f4f4f5'}
                                    accessibilityLabel="Menu em círculo"
                                />
                            </View>,
                        ])}
                        {menuEntry('🚪', 'Sair', logout)}
                    </ScrollView>
                </View>
                <TouchableOpacity style={{ flex: 1 }} activeOpacity={1} onPress={() => setMenuOpen(false)} accessibilityLabel="Fechar menu" />
            </View>
        </Modal>
    );

    // ---------- tela ----------
    const noticeView = notice ? (
        <View style={[styles.notice, notice.tone === 'success' ? styles.noticeSuccess : notice.tone === 'info' ? styles.noticeInfo : styles.noticeError]}>
            <Text style={styles.noticeText}>{notice.tone === 'success' ? '✔ ' : notice.tone === 'info' ? '' : '⚠ '}{notice.text}</Text>
        </View>
    ) : null;

    const circle = (
        <View style={styles.circleWrap}>
            <View style={styles.circle}>
                {cameraActive ? (
                    <CameraView
                        ref={cameraRef}
                        style={StyleSheet.absoluteFill}
                        facing="back"
                        enableTorch={torch}
                        autoFocus="on"
                        barcodeScannerSettings={{ barcodeTypes: BARCODE_TYPES }}
                        onBarcodeScanned={onBarcode}
                    />
                ) : (
                    <View style={styles.cameraOff}>
                        <Text style={styles.cameraOffIcon}>📷</Text>
                        <Text style={styles.cameraOffText}>{permission?.granted ? 'Câmera em pausa' : 'Toque para permitir a câmera'}</Text>
                    </View>
                )}
            </View>
            <View pointerEvents="none" style={styles.circleMask} />
            <View pointerEvents="none" style={[styles.circleRing, armed && styles.circleRingArmed]} />
            <TouchableOpacity style={styles.circleTouch} onPress={capture} activeOpacity={0.7} accessibilityLabel="Ler código de barras">
                <View style={styles.reticle}>
                    <View style={[styles.reticleLine, armed && styles.reticleLineArmed]} />
                </View>
                <View style={styles.circleLabel}>
                    {armed ? <ActivityIndicator color="#fff" size="small" /> : null}
                    <Text style={styles.circleLabelText}>{armed ? 'Procurando o código...' : 'TOQUE PARA LER'}</Text>
                </View>
            </TouchableOpacity>
        </View>
    );

    // 2.11.0: tela inicial limpa do modo círculo — só o fundo; o botão do menu (MenuRadial) fica no meio, por cima.
    if (telaLimpa) {
        return <View style={styles.container} />;
    }

    return (
        <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
            <View style={styles.topoLimpo} />
            {noticeView}

            {soRetirada && !search.trim() ? (
                <View style={styles.inicio}>
                    <TouchableOpacity style={styles.inicioBotao} onPress={() => go('FilaSaida')} activeOpacity={0.85}>
                        <Text style={styles.inicioIcone}>📤</Text>
                        <Text style={styles.inicioTexto}>Retirada</Text>
                        {naFila > 0 ? (
                            <View style={styles.menuBadge}>
                                <Text style={styles.menuBadgeText}>{naFila > 99 ? '99+' : naFila}</Text>
                            </View>
                        ) : null}
                    </TouchableOpacity>
                    <TouchableOpacity style={styles.inicioBotao} onPress={() => go('Devolucao')} activeOpacity={0.85}>
                        <Text style={styles.inicioIcone}>📥</Text>
                        <Text style={styles.inicioTexto}>Devolução</Text>
                    </TouchableOpacity>
                    <TouchableOpacity style={[styles.inicioBotao, styles.inicioDestaque]} onPress={() => go('SeraQueTemos')} activeOpacity={0.85}>
                        <Text style={styles.inicioIcone}>🔎</Text>
                        <Text style={styles.inicioTexto}>Será que temos!?</Text>
                    </TouchableOpacity>
                </View>
            ) : panel ? (
                <ScrollView contentContainerStyle={styles.panelScroll} keyboardShouldPersistTaps="handled">
                    <StockCountPanel
                        item={panel.item}
                        detailsLoading={panel.loading}
                        note={panel.note}
                        onSaved={onSaved}
                        onClose={closePanel}
                        onMenu={canLaunchEntry && !panel.loading && panel.item?.descricao ? () => setItemMenu(true) : undefined}
                        onAddPhoto={canLaunchEntry && !panel.loading && panel.item?.descricao ? () => setPhotoModal(true) : undefined}
                    />
                </ScrollView>
            ) : search.trim() ? (
                <View style={styles.results}>
                {comando ? (
                    <View style={styles.comando}>
                        <Text style={styles.comandoIcone}>{ACOES[comando.acao]?.[0]}</Text>
                        <View style={{ flex: 1 }}>
                            <Text style={styles.comandoTexto} numberOfLines={1}>
                                {ACOES[comando.acao]?.[1]}{qtdFalada(comando) ? ` · ${qtdFalada(comando)}` : ''}
                            </Text>
                            {comando.pessoa || comando.local ? (
                                <Text style={styles.comandoQuem} numberOfLines={2}>
                                    {[comando.pessoa ? `👤 ${String(comando.pessoa).toUpperCase()}` : '', comando.local ? `📍 ${String(comando.local).toUpperCase()}` : ''].filter(Boolean).join('  ')}
                                </Text>
                            ) : null}
                        </View>
                        <TouchableOpacity onPress={() => setComando(null)} hitSlop={10} accessibilityLabel="Cancelar o comando">
                            <Text style={styles.searchClear}>✕</Text>
                        </TouchableOpacity>
                    </View>
                ) : null}
                <FlatList
                    style={{ flex: 1 }}
                    data={results}
                    keyExtractor={(entry, index) => String(entry.codigo_barras || entry.id || index)}
                    keyboardShouldPersistTaps="handled"
                    ListEmptyComponent={<Text style={styles.emptyText}>{sync.count ? 'Nenhum item com esse nome ou código.' : 'A base do celular ainda está vazia.'}</Text>}
                    renderItem={({ item: entry }) => (
                        <TouchableOpacity style={styles.result} onPress={() => tocarItem(entry)} activeOpacity={0.8}>
                            <View style={{ flex: 1 }}>
                                <Text style={styles.resultName} numberOfLines={2}>{entry.descricao}</Text>
                                <Text style={styles.resultMeta} numberOfLines={1}>{entry.codigo_barras || entry.id}{entry.categoria ? ` • ${entry.categoria}` : ''}</Text>
                            </View>
                            {Number(entry.quantidade ?? entry.saldo ?? 0) > 0
                                ? <Text style={styles.resultBalance}>{entry.saldo_display || ''}</Text>
                                : <Text style={[styles.resultBalance, styles.resultZero]}>ZERADO</Text>}
                        </TouchableOpacity>
                    )}
                />
                </View>
            ) : (
                <View style={styles.center}>
                    {circle}
                    <View style={styles.tools}>
                        <TouchableOpacity style={[styles.toolChip, torch && styles.toolChipOn]} onPress={() => setTorch((value) => !value)} activeOpacity={0.85}>
                            <Text style={styles.toolText}>{torch ? '🔦 Lanterna ligada' : '💡 Lanterna'}</Text>
                        </TouchableOpacity>
                        {counted > 0 ? <Text style={styles.counter}>{counted === 1 ? '1 item contado' : `${counted} itens contados`}</Text> : null}
                    </View>
                </View>
            )}

            {!panel && (!soRetirada || search.trim()) ? (
                <View style={styles.searchBox}>
                    <Text style={styles.searchIcon}>🔍</Text>
                    <TextInput
                        style={styles.searchInput}
                        value={search}
                        onChangeText={(text) => { InactivityService.recordActivity(); setSearch(text); }}
                        placeholder="Buscar, digitar o código ou falar 🎤"
                        placeholderTextColor={heroPalette.textMuted}
                        autoCorrect={false}
                        returnKeyType="search"
                        onSubmitEditing={() => {
                            // Um item só: como tocar nele. Código que a base do celular não tem: o servidor procura.
                            if (results.length === 1) tocarItem(results[0]);
                            else if (search.trim() && !results.length && podeAlterar) lookup(search.trim());
                        }}
                    />
                    {search ? (
                        <TouchableOpacity onPress={() => setSearch('')} hitSlop={10}>
                            <Text style={styles.searchClear}>✕</Text>
                        </TouchableOpacity>
                    ) : null}
                    <BotaoVoz tamanho={40} onFala={ouvirComando} />
                </View>
            ) : null}
            {sideMenu}
            <ItemPhotoLinkModal
                item={panel?.item}
                visible={photoModal}
                onClose={() => setPhotoModal(false)}
                onSaved={(fotoUrl) => {
                    setPhotoModal(false);
                    setPanel((current) => (current ? { ...current, item: { ...current.item, foto_url: fotoUrl } } : current));
                }}
            />
            <Modal visible={itemMenu} transparent animationType="fade" onRequestClose={() => setItemMenu(false)}>
                <TouchableOpacity style={styles.itemMenuBackdrop} activeOpacity={1} onPress={() => setItemMenu(false)}>
                    <View style={[styles.itemMenuCard, { marginBottom: insets.bottom + 16 }]}>
                        <Text style={styles.itemMenuTitle} numberOfLines={1}>{panel?.item?.descricao}</Text>
                        <TouchableOpacity
                            style={styles.itemMenuEntry}
                            onPress={() => {
                                setItemMenu(false);
                                go('EntradaNF', { item: panel?.item });
                            }}
                            activeOpacity={0.85}
                        >
                            <Text style={styles.itemMenuIcon}>📥</Text>
                            <Text style={styles.itemMenuLabel}>Lançar entrada com NF</Text>
                        </TouchableOpacity>
                    </View>
                </TouchableOpacity>
            </Modal>
            <Modal visible={Boolean(escolha)} transparent animationType="fade" onRequestClose={() => setEscolha(null)}>
                <TouchableOpacity style={styles.itemMenuBackdrop} activeOpacity={1} onPress={() => setEscolha(null)}>
                    <View style={[styles.itemMenuCard, { marginBottom: insets.bottom + 16 }]} onStartShouldSetResponder={() => true}>
                        <Text style={styles.escolhaNome} numberOfLines={2}>{escolha?.descricao}</Text>
                        <Text style={[styles.escolhaSaldo, estaZerado(escolha) && styles.resultZero]} numberOfLines={1}>
                            {estaZerado(escolha) ? 'ZERADO' : (escolha?.saldo_display || '')}
                        </Text>
                        {[podeMovimentar && 'retirada', podeMovimentar && 'devolucao', podeAlterar && 'alterar', ehFerramenta(escolha) && 'custodia'].filter(Boolean).map((acao) => (
                            <TouchableOpacity
                                key={acao}
                                style={[styles.itemMenuEntry, acao === 'retirada' && estaZerado(escolha) && styles.escolhaApagada]}
                                onPress={() => executar(acao, escolha)}
                                activeOpacity={0.85}
                            >
                                <Text style={styles.itemMenuIcon}>{ACOES[acao][0]}</Text>
                                <Text style={styles.itemMenuLabel}>{ACOES[acao][1]}</Text>
                            </TouchableOpacity>
                        ))}
                    </View>
                </TouchableOpacity>
            </Modal>
            <Modal visible={Boolean(missing)} transparent animationType="fade" onRequestClose={() => setMissing(null)}>
                <TouchableOpacity style={styles.itemMenuBackdrop} activeOpacity={1} onPress={() => setMissing(null)}>
                    <View style={[styles.itemMenuCard, styles.missingCard, { marginBottom: insets.bottom + 16 }]} onStartShouldSetResponder={() => true}>
                        <Text style={styles.missingTitle}>Código não encontrado</Text>
                        <Text style={styles.missingCode} selectable>{missing}</Text>
                        <Text style={styles.missingQuestion}>Deseja cadastrar?</Text>
                        <View style={styles.missingRow}>
                            <TouchableOpacity style={styles.missingNo} onPress={() => setMissing(null)} activeOpacity={0.85}>
                                <Text style={styles.missingNoText}>Não</Text>
                            </TouchableOpacity>
                            <TouchableOpacity
                                style={styles.missingYes}
                                onPress={() => {
                                    const code = missing;
                                    setMissing(null);
                                    go('EntradaNF', { codigoNovo: code });
                                }}
                                activeOpacity={0.85}
                            >
                                <Text style={styles.missingYesText}>Cadastrar</Text>
                            </TouchableOpacity>
                        </View>
                    </View>
                </TouchableOpacity>
            </Modal>
        </KeyboardAvoidingView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    headerButton: { paddingHorizontal: 12, paddingVertical: 6, justifyContent: 'center', alignItems: 'center', borderRadius: 18 },
    headerHamburger: { color: heroPalette.text, fontSize: 26, fontWeight: '700' },
    headerBellOn: { backgroundColor: 'rgba(251, 113, 133, 0.18)' },
    headerBell: { fontSize: 24 },
    headerBadge: { position: 'absolute', top: -2, right: 2, minWidth: 20, height: 20, borderRadius: 10, backgroundColor: heroPalette.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 5 },
    headerBadgeText: { color: '#fff', fontSize: 11, fontWeight: '900' },
    topRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingTop: 12, gap: 10 },
    greeting: { color: heroPalette.text, fontSize: 20, fontWeight: '800', flexShrink: 1 },
    syncChip: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 999, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, maxWidth: '62%' },
    syncChipOff: { borderColor: 'rgba(251, 113, 133, 0.5)' },
    syncDot: { width: 8, height: 8, borderRadius: 4 },
    syncText: { color: heroPalette.textMuted, fontSize: 11, fontWeight: '700' },
    notice: { marginHorizontal: 16, marginTop: 10, borderRadius: 12, paddingVertical: 10, paddingHorizontal: 14 },
    noticeSuccess: { backgroundColor: 'rgba(34,197,94,0.92)' },
    noticeError: { backgroundColor: 'rgba(225,29,72,0.92)' },
    noticeInfo: { backgroundColor: heroPalette.panelAlt },
    noticeText: { color: '#fff', fontSize: 14, fontWeight: '700' },
    center: { flex: 1, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
    circleWrap: { width: CIRCLE, height: CIRCLE, marginVertical: MASK * 0.35 },
    circle: { width: CIRCLE, height: CIRCLE, borderRadius: CIRCLE / 2, overflow: 'hidden', backgroundColor: '#000' },
    circleMask: {
        position: 'absolute',
        left: -MASK,
        top: -MASK,
        width: CIRCLE + MASK * 2,
        height: CIRCLE + MASK * 2,
        borderRadius: (CIRCLE + MASK * 2) / 2,
        borderWidth: MASK,
        borderColor: heroPalette.bg,
    },
    circleRing: { position: 'absolute', left: -3, top: -3, width: CIRCLE + 6, height: CIRCLE + 6, borderRadius: (CIRCLE + 6) / 2, borderWidth: 5, borderColor: heroPalette.primaryStrong },
    circleRingArmed: { borderColor: heroPalette.warning },
    circleTouch: { position: 'absolute', left: 0, top: 0, width: CIRCLE, height: CIRCLE, borderRadius: CIRCLE / 2, alignItems: 'center', justifyContent: 'center' },
    reticle: { width: CIRCLE * 0.62, height: CIRCLE * 0.3, borderRadius: 14, borderWidth: 2, borderColor: 'rgba(255,255,255,0.75)', alignItems: 'center', justifyContent: 'center' },
    reticleLine: { width: '86%', height: 2, backgroundColor: 'rgba(251, 113, 133, 0.9)' },
    reticleLineArmed: { backgroundColor: heroPalette.warning, height: 3 },
    circleLabel: { position: 'absolute', bottom: CIRCLE * 0.12, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 14, paddingVertical: 6, borderRadius: 999, backgroundColor: 'rgba(6,16,27,0.7)' },
    circleLabelText: { color: '#fff', fontSize: 13, fontWeight: '900', letterSpacing: 1 },
    cameraOff: { flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panel },
    cameraOffIcon: { fontSize: 44 },
    cameraOffText: { color: heroPalette.textMuted, fontSize: 13, marginTop: 6, textAlign: 'center', paddingHorizontal: 30 },
    tools: { alignItems: 'center', gap: 8, marginTop: 4 },
    toolChip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, borderWidth: 1, borderColor: heroPalette.border, backgroundColor: heroPalette.panel },
    toolChipOn: { borderColor: heroPalette.warning },
    toolText: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '700' },
    counter: { color: heroPalette.primary, fontSize: 13, fontWeight: '800' },
    panelScroll: { padding: 16, paddingBottom: 40 },
    results: { flex: 1, marginTop: 10 },
    result: { flexDirection: 'row', alignItems: 'center', gap: 12, marginHorizontal: 16, marginBottom: 8, padding: 14, borderRadius: 14, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border },
    resultName: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    resultMeta: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    resultBalance: { color: heroPalette.primary, fontSize: 13, fontWeight: '800', maxWidth: '35%', textAlign: 'right' },
    resultZero: { color: '#f87171' },
    comando: { flexDirection: 'row', alignItems: 'center', gap: 10, marginHorizontal: 16, marginBottom: 8, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 14, borderWidth: 1.5, borderColor: heroPalette.primary, backgroundColor: 'rgba(103, 232, 249, 0.08)' },
    comandoIcone: { fontSize: 20 },
    comandoTexto: { color: heroPalette.primary, fontSize: 16, fontWeight: '900' },
    comandoQuem: { color: heroPalette.accent, fontSize: 13, fontWeight: '800', marginTop: 2 },
    escolhaNome: { color: heroPalette.text, fontSize: 16, fontWeight: '800', paddingHorizontal: 14, paddingTop: 12 },
    escolhaSaldo: { color: heroPalette.primary, fontSize: 13, fontWeight: '800', paddingHorizontal: 14, paddingTop: 2, paddingBottom: 6 },
    escolhaApagada: { opacity: 0.45 },
    emptyText: { color: heroPalette.textMuted, textAlign: 'center', marginTop: 30 },
    searchBox: { flexDirection: 'row', alignItems: 'center', gap: 8, margin: 16, marginTop: 8, paddingHorizontal: 14, height: 52, borderRadius: 16, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    searchIcon: { fontSize: 16 },
    searchInput: { flex: 1, color: heroPalette.text, fontSize: 15 },
    searchClear: { color: heroPalette.textMuted, fontSize: 18, paddingHorizontal: 4 },
    itemMenuBackdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(2, 6, 23, 0.6)', paddingHorizontal: 16 },
    itemMenuCard: { backgroundColor: heroPalette.panel, borderRadius: 20, padding: 8, borderWidth: 1, borderColor: heroPalette.border },
    itemMenuTitle: { color: heroPalette.textMuted, fontSize: 13, fontWeight: '700', paddingHorizontal: 14, paddingTop: 10, paddingBottom: 6 },
    itemMenuEntry: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingHorizontal: 14, paddingVertical: 16, borderRadius: 14 },
    itemMenuIcon: { fontSize: 24 },
    itemMenuLabel: { color: heroPalette.text, fontSize: 17, fontWeight: '800' },
    missingCard: { padding: 18 },
    missingTitle: { color: heroPalette.text, fontSize: 19, fontWeight: '900', textAlign: 'center' },
    missingCode: { color: heroPalette.textSoft, fontSize: 16, fontWeight: '700', textAlign: 'center', marginTop: 6, letterSpacing: 0.5 },
    missingQuestion: { color: heroPalette.textSoft, fontSize: 15, fontWeight: '700', textAlign: 'center', marginTop: 16 },
    missingRow: { flexDirection: 'row', gap: 10, marginTop: 14 },
    missingNo: { flex: 1, height: 52, borderRadius: 14, borderWidth: 1, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    missingNoText: { color: heroPalette.text, fontSize: 16, fontWeight: '800' },
    missingYes: { flex: 1, height: 52, borderRadius: 14, backgroundColor: heroPalette.primaryStrong, alignItems: 'center', justifyContent: 'center' },
    missingYesText: { color: heroPalette.bg, fontSize: 16, fontWeight: '900' },
    menuBackdrop: { flex: 1, flexDirection: 'row', backgroundColor: 'rgba(2, 6, 23, 0.6)' },
    menuPanel: { width: '82%', maxWidth: 340, backgroundColor: heroPalette.bgAlt, borderRightWidth: 1, borderRightColor: heroPalette.border, paddingTop: 36 },
    menuHeader: { paddingHorizontal: 20, paddingBottom: 16, borderBottomWidth: 1, borderBottomColor: heroPalette.border },
    menuTitle: { color: heroPalette.primary, fontSize: 22, fontWeight: '900', letterSpacing: 4 },
    menuUser: { color: heroPalette.text, fontSize: 16, fontWeight: '700', marginTop: 6 },
    menuMeta: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    menuList: { paddingVertical: 8, paddingBottom: 32 },
    menuEntry: { flexDirection: 'row', alignItems: 'center', paddingVertical: 13, paddingHorizontal: 20 },
    menuEntryIcon: { fontSize: 22, width: 36, color: heroPalette.text },
    menuEntryLabel: { color: heroPalette.text, fontSize: 16, fontWeight: '700' },
    menuChevron: { color: heroPalette.textMuted, fontSize: 20, fontWeight: '700', paddingLeft: 8 },
    menuSub: { marginLeft: 26, borderLeftWidth: 2, borderLeftColor: heroPalette.border },
    topoLimpo: { height: 12 },
    menuEntryDestaque: { marginHorizontal: 12, marginVertical: 4, paddingHorizontal: 8, borderRadius: 14, borderWidth: 1.5, borderColor: heroPalette.primary, backgroundColor: 'rgba(103, 232, 249, 0.06)' },
    menuEntryLabelDestaque: { color: heroPalette.primary, fontWeight: '900' },
    inicio: { flex: 1, justifyContent: 'center', paddingHorizontal: 20, gap: 16 },
    inicioBotao: { flexDirection: 'row', alignItems: 'center', gap: 16, minHeight: 96, paddingHorizontal: 22, borderRadius: 24, backgroundColor: heroPalette.panel, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    inicioDestaque: { borderWidth: 2, borderColor: heroPalette.primary },
    inicioIcone: { fontSize: 36 },
    inicioTexto: { flex: 1, color: heroPalette.text, fontSize: 22, fontWeight: '900' },
    menuBadge: { minWidth: 24, height: 24, borderRadius: 12, backgroundColor: heroPalette.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6 },
    menuBadgeText: { color: '#fff', fontSize: 11, fontWeight: '900' },
});
