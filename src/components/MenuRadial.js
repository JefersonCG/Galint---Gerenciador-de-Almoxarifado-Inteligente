// Menu circular (360°) do app, no molde do app da equipe da Pipoca (0.11.0), que nasceu deste mesmo menu quando ainda era
// semicírculo (AnyDesk, 2.9.2). 2.11.0 (14/12/2026), pedido do usuário: "aplique o mesmo menu circular que o apk da pipoca
// tem no apk do galint. a camera que fica direto na tela vai pro menu circular também".
// Um botão redondo: no MEIO da tela inicial (Estoque, que fica limpa, sem a câmera e sem os cards) e, nas outras telas,
// na beirada, arrastável, para não cobrir a tela. O toque leva o botão para o meio da tela e abre em volta dele, em 360°,
// o anel dos grupos: o primeiro em cima e os outros no sentido do relógio, com o ícone e o nome dentro de cada fatia e o
// ✕ vermelho no centro. O grupo com mais de uma opção abre o anel de fora (submenu), centrado nele, com a fatia realçada;
// o grupo de uma opção só vai direto. Toque fora (ou no ✕) fecha.
// O que tem: só o que a pessoa pode usar (as mesmas regras do ☰), sem a tela em que já está; "Conferência" (a câmera que
// saía direto na tela inicial) virou uma opção do menu (📷), que abre a rota Conferencia; "Digitalizar NF" abre o Ler NF
// já com o scanner; contadores da fila de saída e dos avisos (e um ponto no botão quando há algum); abre com mola e vibra
// de leve; cores do tema da Aparência (heroPalette). Some no login, nas telas de câmera cheia e com o teclado aberto.
// Em Configurações, "Três traços" troca para o ☰ do cabeçalho (services/tipoMenu.js); o rótulo visível do círculo é
// "Círculo" (o valor guardado continua "semicirculo", então a escolha de quem já usa vale).
// As fatias são desenhadas com react-native-svg; o toque é medido pelo ângulo e pela distância do meio da tela.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Dimensions, Image, Keyboard, PanResponder, StyleSheet, Text, TouchableWithoutFeedback, Vibration, View } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Svg, { Path } from 'react-native-svg';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { contarFila } from '../services/filaSaida';
import { podeEnviarNF, podeLerNF } from '../utils/chaveNF';
import { heroPalette } from '../theme/heroTheme';
import { SEMICIRCULO, TRACOS, definirTipoMenu, useTipoMenu } from '../services/tipoMenu';

const BOTAO = 58;
const MARGEM = 6;
const FURO = 38; // raio do vão do meio, em volta do ✕
const RAIO_MIN = 150; // raio de fora do anel: o que cabe na tela, entre estes dois
const RAIO_MAX = 210;
const TOPO = 270; // o meio da primeira fatia: em cima (0° = direita, 90° = para baixo)
const PASSO_SUB = 40; // graus de cada fatia do submenu (menos, se não couberem na volta)
const FOLGA = 1.6; // graus entre as fatias
const GUARDADO = 'galint_menu_radial_v1';
const HOME = 'Estoque'; // a tela inicial: o botão fica parado no meio e a tela fica limpa
const SEM_MENU = new Set(['Login', 'Scanner', 'SeraQueTemos', 'EntrarComputador']);

const sim = (valor) => valor === true || valor === 1 || String(valor ?? '').trim() === '1';

const ICONES = {
    movimento: require('../../assets/menu/movimento.png'),
    retirada: require('../../assets/menu/retirada.png'),
    devolucao: require('../../assets/menu/devolucao.png'),
    custodia: require('../../assets/menu/custodia.png'),
    notas: require('../../assets/menu/notas.png'),
    digitalizar: require('../../assets/menu/digitalizar.png'),
    lernf: require('../../assets/menu/lernf.png'),
    precadastro: require('../../assets/menu/precadastro.png'),
    estoque: require('../../assets/menu/estoque.png'),
    inicio: require('../../assets/menu/inicio.png'),
    sera: require('../../assets/menu/sera.png'),
    avisos: require('../../assets/menu/avisos.png'),
    mais: require('../../assets/menu/mais.png'),
    computador: require('../../assets/menu/computador.png'),
    relatorios: require('../../assets/menu/relatorios.png'),
    painel: require('../../assets/menu/painel.png'),
    configuracoes: require('../../assets/menu/configuracoes.png'),
    tracos: require('../../assets/menu/tracos.png'),
};

// Cor do ícone sobre a fatia: escuro em fatia clara, branco em fatia escura (o tema da Aparência escolhe a fatia).
export function corDoIcone(fundo, escuro = '#06101b') {
    const texto = String(fundo || '').trim();
    let rgb = null;
    const hex = texto.match(/^#([0-9a-f]{6})$/i);
    if (hex) rgb = [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16));
    const funcao = texto.match(/^rgba?\(([\d.\s]+),([\d.\s]+),([\d.\s]+)/i);
    if (!rgb && funcao) rgb = [funcao[1], funcao[2], funcao[3]].map(Number);
    if (!rgb) return '#ffffff';
    const [r, g, b] = rgb.map((c) => c / 255);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55 ? escuro : '#ffffff';
}

// A mesma regra do ☰ da tela inicial (EstoqueScreen): a gerência não tinha Retirada/Devolução; o app só de retirada tem.
function podeMovimentar(user) {
    if (sim(user?.app_so_retirada)) return true;
    const cargo = String(user?.cargo || '').toLowerCase();
    const setor = String(user?.setor || '').toLowerCase();
    if (sim(user?.is_admin) || cargo.includes('almoxarif') || cargo === 'master') return true;
    return !(cargo.includes('gerente') || setor.includes('gerenc') || setor.includes('adm') || cargo.includes('supervisor') || setor.includes('supervisor'));
}

export function gruposDoMenu(user, rota) {
    const soRetirada = sim(user?.app_so_retirada);
    const movimenta = podeMovimentar(user);
    const nf = podeLerNF(user);
    const enviaNF = podeEnviarNF(user);
    const admin = sim(user?.is_admin);
    const grupos = [
        // 2.11.0: a Conferência (câmera) saiu da tela inicial e virou a primeira opção do menu (fatia de cima).
        { chave: 'conferencia', emoji: '📷', rotulo: 'Conferência', itens: [
            !soRetirada && { chave: 'conferencia', emoji: '📷', rotulo: 'Conferência', tela: 'Conferencia' },
        ] },
        { chave: 'mov', icone: ICONES.movimento, rotulo: 'Movimento', itens: [
            movimenta && { chave: 'fila', icone: ICONES.retirada, rotulo: 'Retirada', tela: 'FilaSaida' },
            movimenta && { chave: 'devolucao', icone: ICONES.devolucao, rotulo: 'Devolução', tela: 'Devolucao' },
            movimenta && !soRetirada && { chave: 'custodia', icone: ICONES.custodia, rotulo: 'Custódia', tela: 'Custodia' },
        ] },
        { chave: 'nf', icone: ICONES.notas, rotulo: 'Fiscal', itens: [
            nf && { chave: 'digitalizar', icone: ICONES.digitalizar, rotulo: 'Digitalizar NF', tela: 'LerNF', params: { acao: 'digitalizar' } },
            nf && { chave: 'lernf', icone: ICONES.lernf, rotulo: 'Ler NF', tela: 'LerNF' },
            nf && { chave: 'pre', icone: ICONES.precadastro, rotulo: 'Pré-cadastrados', tela: 'PreCadastrados' },
            // 2.9.9: PDFs das NFs para a fila Uploads NFs (também quem só tem "Pode enviar NF")
            enviaNF && { chave: 'uploadnf', icone: ICONES.notas, rotulo: 'Upload NFs', tela: 'UploadNFs' },
            admin && !soRetirada && { chave: 'relatorios', icone: ICONES.relatorios, rotulo: 'Relatórios', tela: 'Reports' },
        ] },
        { chave: 'estoque', icone: ICONES.estoque, rotulo: 'Estoque', itens: [
            { chave: 'inicio', icone: ICONES.inicio, rotulo: 'Início', tela: 'Estoque' },
            { chave: 'sera', icone: ICONES.sera, rotulo: 'Será que temos!?', tela: 'SeraQueTemos' },
            // 2.9.8: itens que precisam de contagem (quem pode alterar o estoque, como o Ler NF)
            nf && !soRetirada && { chave: 'conferir', icone: ICONES.estoque, rotulo: 'Saldo a conferir', tela: 'SaldoConferir' },
        ] },
        { chave: 'avisos', icone: ICONES.avisos, rotulo: 'Avisos', itens: [{ chave: 'avisos', icone: ICONES.avisos, rotulo: 'Avisos', tela: 'Notifications' }] },
        { chave: 'config', icone: ICONES.configuracoes, rotulo: 'Configurações', itens: [
            { chave: 'computador', icone: ICONES.computador, rotulo: 'Entrar no computador', tela: 'EntrarComputador' },
            !soRetirada && { chave: 'painel', icone: ICONES.painel, rotulo: 'Painel', tela: 'Menu' },
            { chave: 'tracos', icone: ICONES.tracos, rotulo: 'Três traços', tipoMenu: TRACOS },
        ] },
    ];
    return grupos
        .map((grupo) => ({ ...grupo, itens: grupo.itens.filter((item) => item && !(item.tela === rota && !item.params)) }))
        .filter((grupo) => grupo.itens.length);
}

// Os raios do anel dos grupos e do submenu, pelo raio que cabe na tela; o dos grupos é um pouco mais largo.
export function aneis(raioQueCabe) {
    const fora = Math.min(RAIO_MAX, Math.max(RAIO_MIN, raioQueCabe));
    const divisa = FURO + (fora - FURO) * 0.52;
    return [[FURO, divisa], [divisa + 5, fora]];
}

// Fatias do anel dos grupos: a volta inteira, a primeira centrada em cima e as outras no sentido do relógio.
export function fatiasDoCirculo(quantidade) {
    const passo = 360 / Math.max(1, quantidade);
    const inicio = TOPO - passo / 2;
    return Array.from({ length: quantidade }, (_, i) => [inicio + i * passo, inicio + (i + 1) * passo]);
}

// Fatias do submenu, centradas no grupo aberto, no sentido do relógio.
export function fatiasDoSubmenu(quantidade, centro) {
    const passo = Math.min(PASSO_SUB, 360 / Math.max(1, quantidade));
    const inicio = centro - (quantidade * passo) / 2;
    return Array.from({ length: quantidade }, (_, i) => [inicio + i * passo, inicio + (i + 1) * passo]);
}

// O ângulo do toque (atan2, de −180° a 180°) dentro da fatia, dando a volta no 0°/360°.
export function dentro(grau, [a0, a1]) {
    const meio = (a0 + a1) / 2;
    const abertura = a1 - a0;
    const distancia = (((grau - meio) % 360) + 540) % 360 - 180;
    return Math.abs(distancia) <= abertura / 2;
}

// Caminho SVG de uma fatia de anel (graus no sentido da tela), com o centro em (c, c).
function caminhoDaFatia(c, r0, r1, a0, a1) {
    const rad = (g) => (g * Math.PI) / 180;
    const ponto = (r, g) => `${(c + r * Math.cos(rad(g))).toFixed(2)} ${(c + r * Math.sin(rad(g))).toFixed(2)}`;
    if (a1 - a0 >= 359) {
        // Uma volta inteira (um grupo só): dois semicírculos, para o arco não colapsar.
        const meio = a0 + 180;
        return `M ${ponto(r1, a0)} A ${r1} ${r1} 0 1 1 ${ponto(r1, meio)} A ${r1} ${r1} 0 1 1 ${ponto(r1, a0)} Z`
            + `M ${ponto(r0, a0)} A ${r0} ${r0} 0 1 0 ${ponto(r0, meio)} A ${r0} ${r0} 0 1 0 ${ponto(r0, a0)} Z`;
    }
    const grande = a1 - a0 > 180 ? 1 : 0;
    return `M ${ponto(r1, a0)} A ${r1} ${r1} 0 ${grande} 1 ${ponto(r1, a1)} L ${ponto(r0, a1)} A ${r0} ${r0} 0 ${grande} 0 ${ponto(r0, a0)} Z`;
}

function Contador({ numero }) {
    if (!(numero > 0)) return null;
    return (
        <View style={[styles.contador, { backgroundColor: heroPalette.danger }]}>
            <Text style={styles.contadorTexto}>{numero > 99 ? '99+' : numero}</Text>
        </View>
    );
}

export default function MenuRadial({ navigationRef, rota, insets }) {
    const tipoMenu = useTipoMenu();
    const [tela, setTela] = useState(Dimensions.get('window'));
    const [user, setUser] = useState(null);
    const [pos, setPos] = useState({ lado: 'direita', y: null });
    const [aberto, setAberto] = useState(false);
    const [grupoAberto, setGrupoAberto] = useState(null);
    const [teclado, setTeclado] = useState(false);
    const [contagem, setContagem] = useState({ fila: 0, avisos: 0 });
    const anim = useRef(new Animated.Value(0)).current;
    const animSub = useRef(new Animated.Value(0)).current;
    const arrasto = useRef(new Animated.ValueXY()).current;

    useEffect(() => {
        const sub = Dimensions.addEventListener('change', ({ window }) => setTela(window));
        const mostra = Keyboard.addListener('keyboardDidShow', () => setTeclado(true));
        const esconde = Keyboard.addListener('keyboardDidHide', () => setTeclado(false));
        AsyncStorage.getItem(GUARDADO).then((texto) => {
            const salvo = JSON.parse(texto || 'null');
            if (salvo && (salvo.lado === 'esquerda' || salvo.lado === 'direita')) setPos({ lado: salvo.lado, y: Number(salvo.y) || null });
        }).catch(() => {});
        return () => {
            sub?.remove?.();
            mostra.remove();
            esconde.remove();
        };
    }, []);

    // Quem está logado: o mesmo usuário que o login guarda (ApiService, chave "user").
    useEffect(() => {
        if (!rota || rota === 'Login') {
            setUser(null);
            setAberto(false);
            setGrupoAberto(null);
            anim.setValue(0);
            return;
        }
        AsyncStorage.getItem('user').then((texto) => setUser(JSON.parse(texto || 'null'))).catch(() => setUser(null));
    }, [rota]); // eslint-disable-line react-hooks/exhaustive-deps

    const largura = tela.width;
    const cima = insets?.top || 0;
    const baixo = tela.height - (insets?.bottom || 0);
    // O meio da tela, entre as barras do celular: o centro do anel aberto e o lugar do botão na tela inicial.
    const meio = useMemo(() => ({ x: largura / 2, y: (cima + baixo) / 2 }), [largura, cima, baixo]);
    const [anel1, anel2] = useMemo(() => aneis(Math.min(largura, baixo - cima) / 2 - 8), [largura, baixo, cima]);
    const R = anel2[1];

    const folga = BOTAO / 2 + MARGEM;
    const prender = useCallback((y) => Math.max(cima + folga, Math.min(baixo - folga, y)), [cima, baixo, folga]);
    const ehHome = rota === HOME; // na tela inicial o botão fica parado no meio; nas outras, na beirada e arrasta
    const repouso = ehHome
        ? meio
        : {
            x: pos.lado === 'esquerda' ? MARGEM + BOTAO / 2 : largura - MARGEM - BOTAO / 2,
            y: prender(pos.y ?? tela.height * 0.6),
        };

    const grupos = useMemo(() => gruposDoMenu(user, rota), [rota, user]);
    const fatias = useMemo(() => fatiasDoCirculo(grupos.length), [grupos.length]);
    const indiceAberto = grupos.findIndex((grupo) => grupo.chave === grupoAberto);
    const sub = indiceAberto >= 0 ? grupos[indiceAberto].itens : [];
    const fatiasSub = useMemo(() => {
        if (indiceAberto < 0 || !fatias[indiceAberto]) return [];
        const [a0, a1] = fatias[indiceAberto];
        return fatiasDoSubmenu(sub.length, (a0 + a1) / 2);
    }, [fatias, indiceAberto, sub.length]);

    // Contadores (fila de saída do celular e avisos não lidos): ao abrir e ao trocar de tela, no máximo a cada 30 s.
    const ultimaContagem = useRef(0);
    const contar = useCallback((forcar = false) => {
        if (!user || (!forcar && Date.now() - ultimaContagem.current < 30000)) return;
        ultimaContagem.current = Date.now();
        contarFila(user).then((fila) => setContagem((atual) => ({ ...atual, fila: Number(fila) || 0 }))).catch(() => {});
        ApiService.getNotifyInbox(1, 1)
            .then((resposta) => {
                if (resposta?.success) setContagem((atual) => ({ ...atual, avisos: Number(resposta.unread_count || 0) }));
            })
            .catch(() => {});
    }, [user]);

    useEffect(() => {
        contar();
    }, [contar, rota]);

    const abrir = useCallback(() => {
        InactivityService.recordActivity();
        Vibration.vibrate(12);
        Keyboard.dismiss();
        setGrupoAberto(null);
        animSub.setValue(0);
        setAberto(true);
        anim.setValue(0);
        Animated.spring(anim, { toValue: 1, friction: 7, tension: 70, useNativeDriver: true }).start();
        contar(true);
    }, [anim, animSub, contar]);

    const fechar = useCallback((depois) => {
        Animated.timing(anim, { toValue: 0, duration: 150, useNativeDriver: true }).start(() => {
            setAberto(false);
            setGrupoAberto(null);
            if (typeof depois === 'function') depois();
        });
    }, [anim]);

    const ir = useCallback((item) => {
        Vibration.vibrate(10);
        fechar(() => {
            if (item.tipoMenu) {
                definirTipoMenu(item.tipoMenu);
                return;
            }
            if (navigationRef?.isReady?.()) navigationRef.navigate(item.tela, { user, ...(item.params || {}) });
        });
    }, [fechar, navigationRef, user]);

    const abrirGrupo = useCallback((grupo) => {
        InactivityService.recordActivity();
        if (grupo.itens.length === 1) {
            ir(grupo.itens[0]);
            return;
        }
        Vibration.vibrate(8);
        if (grupoAberto === grupo.chave) {
            Animated.timing(animSub, { toValue: 0, duration: 120, useNativeDriver: true }).start(() => setGrupoAberto(null));
            return;
        }
        setGrupoAberto(grupo.chave);
        animSub.setValue(0);
        Animated.spring(animSub, { toValue: 1, friction: 7, tension: 80, useNativeDriver: true }).start();
    }, [animSub, grupoAberto, ir]);

    // Toque no menu aberto: pela distância e pelo ângulo em relação ao meio da tela.
    const tocar = useCallback((evento) => {
        const { pageX, pageY } = evento.nativeEvent;
        const distancia = Math.hypot(pageX - meio.x, pageY - meio.y);
        const grau = (Math.atan2(pageY - meio.y, pageX - meio.x) * 180) / Math.PI;
        if (sub.length) {
            const indice = fatiasSub.findIndex((fatia) => dentro(grau, fatia));
            if (indice >= 0 && distancia >= anel2[0] - 4 && distancia <= anel2[1] + 14) {
                ir(sub[indice]);
                return;
            }
        }
        const indice = fatias.findIndex((fatia) => dentro(grau, fatia));
        if (indice >= 0 && distancia >= anel1[0] && distancia <= anel1[1] + 4) {
            abrirGrupo(grupos[indice]);
            return;
        }
        fechar();
    }, [abrirGrupo, anel1, anel2, fatias, fatiasSub, fechar, grupos, ir, meio, sub]);

    const posRef = useRef({ repouso, aberto, largura, ehHome });
    posRef.current = { repouso, aberto, largura, ehHome };

    const responder = useMemo(() => PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: (_, g) => !posRef.current.aberto && !posRef.current.ehHome && Math.abs(g.dx) + Math.abs(g.dy) > 6,
        onPanResponderMove: (_, g) => {
            if (!posRef.current.aberto && !posRef.current.ehHome) arrasto.setValue({ x: g.dx, y: g.dy });
        },
        onPanResponderRelease: (_, g) => {
            arrasto.setValue({ x: 0, y: 0 });
            if (Math.abs(g.dx) + Math.abs(g.dy) < 6) {
                if (posRef.current.aberto) fechar();
                else abrir();
                return;
            }
            if (posRef.current.aberto || posRef.current.ehHome) return;
            const lado = posRef.current.repouso.x + g.dx < posRef.current.largura / 2 ? 'esquerda' : 'direita';
            const novo = { lado, y: prender(posRef.current.repouso.y + g.dy) };
            setPos(novo);
            AsyncStorage.setItem(GUARDADO, JSON.stringify(novo)).catch(() => {});
        },
        onPanResponderTerminate: () => arrasto.setValue({ x: 0, y: 0 }),
    }), [abrir, arrasto, fechar, prender]);

    if (tipoMenu !== SEMICIRCULO || !user || !rota || SEM_MENU.has(rota) || teclado || !grupos.length) return null;

    const contadorDe = (chave) => {
        if (chave === 'fila' || chave === 'mov') return contagem.fila;
        if (chave === 'avisos') return contagem.avisos;
        return 0;
    };
    const escala = anim.interpolate({ inputRange: [0, 1], outputRange: [0.25, 1] });
    const opacidade = anim.interpolate({ inputRange: [0, 0.4, 1], outputRange: [0, 1, 1], extrapolate: 'clamp' });
    const escalaSub = animSub.interpolate({ inputRange: [0, 1], outputRange: [0.7, 1] });
    const giro = anim.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '90deg'] });
    // Da beirada para o meio enquanto o anel abre, e de volta ao fechar (na home não se move: repouso já é o meio).
    const vaiX = anim.interpolate({ inputRange: [0, 1], outputRange: [0, meio.x - repouso.x] });
    const vaiY = anim.interpolate({ inputRange: [0, 1], outputRange: [0, meio.y - repouso.y] });

    const caixa = { position: 'absolute', left: meio.x - R, top: meio.y - R, width: R * 2, height: R * 2 };
    // Ponto no meio da fatia, num raio, em coordenadas da caixa (que tem o centro em R, R).
    const noAnel = (fatia, raio) => {
        const meioAng = (fatia[0] + fatia[1]) / 2;
        const rad = (meioAng * Math.PI) / 180;
        return { x: R + Math.cos(rad) * raio, y: R + Math.sin(rad) * raio };
    };
    // A corda da fatia no meio do anel, para a largura do nome (numa fatia larga, até 104).
    const larguraDoNome = (fatia, raio) => {
        const abertura = Math.min(fatia[1] - fatia[0], 180);
        const corda = 2 * raio * Math.sin((abertura * Math.PI) / 360);
        return Math.min(104, Math.max(44, corda * 0.84));
    };
    // Ícone (imagem ou emoji) e nome dentro da fatia, no meio do anel.
    const opcaoNaFatia = (opcao, fatia, anel, chave, numero, fundoDaFatia) => {
        const raio = (anel[0] + anel[1]) / 2;
        const ponto = noAnel(fatia, raio);
        const w = larguraDoNome(fatia, raio);
        const cor = corDoIcone(fundoDaFatia);
        return (
            <View key={chave} pointerEvents="none" style={[styles.fatiaConteudo, { width: w, left: ponto.x - w / 2, top: ponto.y - 24 }]}>
                <View>
                    {opcao.emoji
                        ? <Text style={styles.fatiaEmoji}>{opcao.emoji}</Text>
                        : <Image source={opcao.icone} style={[styles.fatiaIcone, { tintColor: cor }]} resizeMode="contain" />}
                    <Contador numero={numero} />
                </View>
                <Text style={[styles.fatiaNome, { color: opcao.emoji ? '#fff' : cor }]} numberOfLines={2}>{opcao.rotulo}</Text>
            </View>
        );
    };

    return (
        <View style={StyleSheet.absoluteFill} pointerEvents="box-none">
            {aberto ? (
                <TouchableWithoutFeedback onPress={tocar}>
                    <Animated.View style={[StyleSheet.absoluteFill, styles.fundo, { opacity: opacidade }]} />
                </TouchableWithoutFeedback>
            ) : null}

            {aberto && sub.length ? (
                <Animated.View pointerEvents="none" style={[caixa, { opacity: animSub, transform: [{ scale: escalaSub }] }]}>
                    <Svg width={R * 2} height={R * 2}>
                        {fatiasSub.map((fatia, i) => (
                            <Path key={sub[i].chave} d={caminhoDaFatia(R, anel2[0], anel2[1], fatia[0] + FOLGA / 2, fatia[1] - FOLGA / 2)} fill={heroPalette.primary} stroke={heroPalette.bg} strokeWidth={1} />
                        ))}
                    </Svg>
                    {sub.map((item, i) => opcaoNaFatia(item, fatiasSub[i], anel2, `si-${item.chave}`, contadorDe(item.chave), heroPalette.primary))}
                </Animated.View>
            ) : null}

            {aberto ? (
                <Animated.View pointerEvents="none" style={[caixa, { opacity: opacidade, transform: [{ scale: escala }] }]}>
                    <Svg width={R * 2} height={R * 2}>
                        {fatias.map((fatia, i) => {
                            const realce = i === indiceAberto;
                            return <Path key={grupos[i].chave} d={caminhoDaFatia(R, anel1[0], anel1[1], fatia[0] + FOLGA / 2, fatia[1] - FOLGA / 2)} fill={realce ? heroPalette.warning : heroPalette.primaryStrong} stroke={heroPalette.bg} strokeWidth={1} />;
                        })}
                    </Svg>
                    {grupos.map((grupo, i) => opcaoNaFatia(grupo, fatias[i], anel1, `gi-${grupo.chave}`, contadorDe(grupo.chave), i === indiceAberto ? heroPalette.warning : heroPalette.primaryStrong))}
                </Animated.View>
            ) : null}

            <Animated.View
                {...responder.panHandlers}
                style={[styles.botao, {
                    left: repouso.x - BOTAO / 2,
                    top: repouso.y - BOTAO / 2,
                    backgroundColor: aberto ? heroPalette.danger : heroPalette.primaryStrong,
                    borderColor: aberto ? 'rgba(255,255,255,0.35)' : heroPalette.borderStrong,
                    transform: [
                        { translateX: vaiX },
                        { translateY: vaiY },
                        { translateX: arrasto.x },
                        { translateY: arrasto.y },
                        { rotate: giro },
                    ],
                }]}
                accessibilityRole="button"
                accessibilityLabel={aberto ? 'Fechar menu' : 'Abrir menu'}
            >
                <Text style={[styles.botaoTexto, { color: aberto ? '#fff' : heroPalette.bg }]}>{aberto ? '✕' : '◆'}</Text>
                {!aberto && contagem.avisos + contagem.fila > 0 ? <View style={[styles.ponto, { backgroundColor: heroPalette.danger }]} /> : null}
            </Animated.View>
        </View>
    );
}

const styles = StyleSheet.create({
    fundo: { backgroundColor: 'rgba(2, 6, 23, 0.6)' },
    fatiaConteudo: { position: 'absolute', alignItems: 'center', justifyContent: 'flex-start' },
    fatiaIcone: { width: 26, height: 26 },
    fatiaEmoji: { fontSize: 24, textAlign: 'center', width: 26, height: 30 },
    fatiaNome: { color: '#fff', fontSize: 11, fontWeight: '800', textAlign: 'center', lineHeight: 13, marginTop: 2 },
    contador: { position: 'absolute', top: -4, right: -6, minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
    contadorTexto: { color: '#fff', fontSize: 10, fontWeight: '900' },
    botao: { position: 'absolute', width: BOTAO, height: BOTAO, borderRadius: BOTAO / 2, alignItems: 'center', justifyContent: 'center', borderWidth: 2, elevation: 12, shadowColor: '#020617', shadowOpacity: 0.4, shadowRadius: 10, shadowOffset: { width: 0, height: 6 } },
    botaoTexto: { fontSize: 24, fontWeight: '900' },
    ponto: { position: 'absolute', top: 4, right: 4, width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: '#fff' },
});
