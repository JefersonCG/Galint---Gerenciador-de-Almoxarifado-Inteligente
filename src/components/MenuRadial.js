// Menu circular, no molde do menu do AnyDesk (2.9.2 e 2.9.3, 02/12/2026).
// Pedidos do usuário (prints do AnyDesk): "quero saber se tem como criar um menu no apk igual ao do anydesk app? se tiver
// faça, e faça melhor, e que as cores mudem com o tema"; depois, "tem submenu, olha o print. o que vc acha? ... tenta".
// Um botão redondo preso na beirada da tela. O toque abre o anel de dentro, em fatias, com os grupos (Movimento, Notas,
// Estoque, Avisos, Mais) e o ✕ vermelho no lugar do botão. O grupo com mais de uma opção abre o anel de fora (submenu),
// em fatias, centrado nele, com a fatia do grupo realçada; grupo de uma opção só vai direto. Toque fora fecha.
// O que tem a mais que o do AnyDesk:
// - vale em todas as telas (some no login, nas telas de câmera e com o teclado aberto);
// - arrasta para cima/baixo e para a outra beirada; o lugar fica guardado no celular;
// - nome de cada fatia ao lado; contadores da fila de saída e dos avisos (e um ponto no botão quando há algum);
// - só o que a pessoa pode usar (as mesmas regras do ☰), sem a tela em que já está;
// - "Digitalizar NF" abre o Ler NF já com o scanner;
// - abre com mola e vibra de leve; cores do tema da Aparência (heroPalette, aplicada antes das telas).
// As fatias são desenhadas com react-native-svg; o toque é medido pelo ângulo e pela distância do centro do botão.
// 2.9.4 (03/12/2026): ícones de traço como os do AnyDesk, escolhidos do zip "ICONES GALINT" do usuário (Streamline Core,
// CC BY 4.0: assets/menu/CREDITOS.txt), pintados de escuro ou de branco conforme o contraste com a fatia (o tema muda a
// cor da fatia, o ícone acompanha).
// 2.9.5 (03/12/2026), pedidos do usuário: "coloque nos menus a opção de escolher o semicírculo e o três traços, no caso
// é um toggle" (services/tipoMenu.js: com os três traços escolhidos, este menu some) e os grupos com os nomes do ☰:
// Fiscal (Ler NF, Pré-cadastrados, Relatórios; Digitalizar NF segue aqui como atalho) e Configurações (Entrar no
// computador, Painel e "Três traços", que troca o menu).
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
const ANEL1 = [36, 116]; // raio de dentro e de fora do anel dos grupos
const ANEL2 = [122, 192]; // anel do submenu
const ARCO = [95, 265]; // graus do semicírculo (0° = direita, 90° = para baixo), do lado de dentro da tela
const PASSO_SUB = 30; // graus de cada fatia do submenu
const FOLGA = 1.6; // graus entre as fatias
const GUARDADO = 'galint_menu_radial_v1';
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

// Graus do lado da tela: na beirada direita o semicírculo abre para a esquerda (95° a 265°); na esquerda, espelhado
// (180° − grau, de −85° a 85°, sem dar a volta no 0°/360°: com o "% 360" a fatia de 180° virava 0° e ia até 326°).
export const espelhar = (grau, lado) => (lado === 'esquerda' ? 180 - grau : grau);

// Fatias do anel de dentro: [início, fim] em graus (lado direito), do alto para baixo.
export function fatiasDosGrupos(quantidade) {
    const passo = (ARCO[1] - ARCO[0]) / Math.max(1, quantidade);
    return Array.from({ length: quantidade }, (_, i) => [ARCO[1] - (i + 1) * passo, ARCO[1] - i * passo]);
}

// Fatias do submenu: centradas no grupo aberto, sem sair do semicírculo.
export function fatiasDoSubmenu(quantidade, centro) {
    const total = quantidade * PASSO_SUB;
    const fim = Math.min(ARCO[1], Math.max(ARCO[0] + total, centro + total / 2));
    return Array.from({ length: quantidade }, (_, i) => [fim - (i + 1) * PASSO_SUB, fim - i * PASSO_SUB]);
}

// [início, fim] já no lado da tela, em ordem crescente (o espelho inverte a ordem).
export const noLado = (fatia, lado) => fatia.map((g) => espelhar(g, lado)).sort((a, b) => a - b);

// Caminho SVG de uma fatia de anel (graus no sentido da tela), com o centro em (c, c).
function caminhoDaFatia(c, r0, r1, a0, a1) {
    const rad = (g) => (g * Math.PI) / 180;
    const ponto = (r, g) => `${(c + r * Math.cos(rad(g))).toFixed(2)} ${(c + r * Math.sin(rad(g))).toFixed(2)}`;
    const grande = a1 - a0 > 180 ? 1 : 0;
    return `M ${ponto(r1, a0)} A ${r1} ${r1} 0 ${grande} 1 ${ponto(r1, a1)} L ${ponto(r0, a1)} A ${r0} ${r0} 0 ${grande} 0 ${ponto(r0, a0)} Z`;
}

// Ângulo do toque (atan2, de −180° a 180°) dentro da fatia [a0, a1] já no lado: na direita, as fatias vão de 95° a
// 265°, então o toque vai para 0°–360°; na esquerda (−85° a 85°), fica como veio.
export function dentro(grau, [a0, a1], lado = 'direita') {
    const g = lado === 'esquerda' ? grau : ((grau % 360) + 360) % 360;
    return g >= a0 && g <= a1;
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

    const topo = (insets?.top || 0) + ANEL2[1] + 34; // espaço para o nome da fatia de cima
    const fundo = tela.height - (insets?.bottom || 0) - ANEL2[1] - 34;
    const prender = useCallback((y) => Math.max(topo, Math.min(fundo, y)), [fundo, topo]);
    const cy = prender(pos.y ?? tela.height * 0.6);
    const cx = pos.lado === 'esquerda' ? MARGEM + BOTAO / 2 : tela.width - MARGEM - BOTAO / 2;

    const grupos = useMemo(() => gruposDoMenu(user, rota), [rota, user]);
    const fatias = useMemo(() => fatiasDosGrupos(grupos.length), [grupos.length]);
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

    // Toque no menu aberto: pela distância e pelo ângulo em relação ao centro do botão.
    const tocar = useCallback((evento) => {
        const { pageX, pageY } = evento.nativeEvent;
        const distancia = Math.hypot(pageX - cx, pageY - cy);
        const grau = (Math.atan2(pageY - cy, pageX - cx) * 180) / Math.PI;
        if (distancia >= ANEL1[0] && distancia <= ANEL1[1] + 4) {
            const indice = fatias.findIndex((fatia) => dentro(grau, noLado(fatia, pos.lado), pos.lado));
            if (indice >= 0) {
                abrirGrupo(grupos[indice]);
                return;
            }
        }
        // O nome fica por fora do anel: tocar nele também vale (até 70 px além do anel do submenu).
        if (sub.length && distancia >= ANEL2[0] - 4 && distancia <= ANEL2[1] + 70) {
            const indice = fatiasSub.findIndex((fatia) => dentro(grau, noLado(fatia, pos.lado), pos.lado));
            if (indice >= 0) {
                ir(sub[indice]);
                return;
            }
        }
        if (!sub.length && distancia > ANEL1[1] && distancia <= ANEL1[1] + 80) {
            const indice = fatias.findIndex((fatia) => dentro(grau, noLado(fatia, pos.lado), pos.lado));
            if (indice >= 0) {
                abrirGrupo(grupos[indice]);
                return;
            }
        }
        fechar();
    }, [abrirGrupo, cx, cy, fatias, fatiasSub, fechar, grupos, ir, pos.lado, sub]);

    const posRef = useRef({ cx, cy, aberto, largura: tela.width });
    posRef.current = { cx, cy, aberto, largura: tela.width };

    const responder = useMemo(() => PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: (_, g) => !posRef.current.aberto && Math.abs(g.dx) + Math.abs(g.dy) > 6,
        onPanResponderMove: (_, g) => {
            if (!posRef.current.aberto) arrasto.setValue({ x: g.dx, y: g.dy });
        },
        onPanResponderRelease: (_, g) => {
            arrasto.setValue({ x: 0, y: 0 });
            if (Math.abs(g.dx) + Math.abs(g.dy) < 6) {
                if (posRef.current.aberto) fechar();
                else abrir();
                return;
            }
            if (posRef.current.aberto) return;
            const lado = posRef.current.cx + g.dx < posRef.current.largura / 2 ? 'esquerda' : 'direita';
            const novo = { lado, y: prender(posRef.current.cy + g.dy) };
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
    const opacidadeRotulo = anim.interpolate({ inputRange: [0, 0.7, 1], outputRange: [0, 0, 1], extrapolate: 'clamp' });
    const escalaSub = animSub.interpolate({ inputRange: [0, 1], outputRange: [0.7, 1] });
    const giro = anim.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '90deg'] });

    // Ponto no meio da fatia, num raio, em coordenadas da tela.
    const noAnel = (fatia, raio) => {
        const meio = espelhar((fatia[0] + fatia[1]) / 2, pos.lado);
        const rad = (meio * Math.PI) / 180;
        return { x: cx + Math.cos(rad) * raio, y: cy + Math.sin(rad) * raio };
    };
    const R = ANEL2[1];
    const caixa = { position: 'absolute', left: cx - R, top: cy - R, width: R * 2, height: R * 2 };
    // Ícone dentro da caixa do anel (coordenadas da caixa), para crescer junto com ela.
    const icone = (imagem, fatia, raio, chave, numero, fundoDaFatia) => {
        const ponto = noAnel(fatia, raio);
        return (
            <View key={chave} pointerEvents="none" style={[styles.icone, { left: ponto.x - (cx - R) - 20, top: ponto.y - (cy - R) - 20 }]}>
                <Image source={imagem} style={[styles.iconeImagem, { tintColor: corDoIcone(fundoDaFatia) }]} resizeMode="contain" />
                <Contador numero={numero} />
            </View>
        );
    };
    const rotulo = (texto, fatia, raio, opacity, chave) => {
        const ponto = noAnel(fatia, raio);
        return (
            <Animated.View key={chave} pointerEvents="none" style={[styles.rotulo, pos.lado === 'esquerda' ? { left: ponto.x } : { right: tela.width - ponto.x }, { top: ponto.y - 11, opacity }]}>
                <Text style={[styles.rotuloTexto, { textAlign: pos.lado === 'esquerda' ? 'left' : 'right' }]} numberOfLines={1}>{texto}</Text>
            </Animated.View>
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
                        {fatiasSub.map((fatia, i) => {
                            const [a0, a1] = noLado(fatia, pos.lado);
                            return <Path key={sub[i].chave} d={caminhoDaFatia(R, ANEL2[0], ANEL2[1], a0 + FOLGA / 2, a1 - FOLGA / 2)} fill={heroPalette.primary} stroke={heroPalette.bg} strokeWidth={1} />;
                        })}
                    </Svg>
                    {sub.map((item, i) => icone(item.icone, fatiasSub[i], (ANEL2[0] + ANEL2[1]) / 2, `si-${item.chave}`, contadorDe(item.chave), heroPalette.primary))}
                </Animated.View>
            ) : null}

            {aberto ? (
                <Animated.View pointerEvents="none" style={[caixa, { opacity: opacidade, transform: [{ scale: escala }] }]}>
                    <Svg width={R * 2} height={R * 2}>
                        {fatias.map((fatia, i) => {
                            const [a0, a1] = noLado(fatia, pos.lado);
                            const realce = i === indiceAberto;
                            return <Path key={grupos[i].chave} d={caminhoDaFatia(R, ANEL1[0], ANEL1[1], a0 + FOLGA / 2, a1 - FOLGA / 2)} fill={realce ? heroPalette.warning : heroPalette.primaryStrong} stroke={heroPalette.bg} strokeWidth={1} />;
                        })}
                    </Svg>
                    {grupos.map((grupo, i) => icone(grupo.icone, fatias[i], (ANEL1[0] + ANEL1[1]) / 2 + 6, `gi-${grupo.chave}`, contadorDe(grupo.chave), i === indiceAberto ? heroPalette.warning : heroPalette.primaryStrong))}
                </Animated.View>
            ) : null}

            {/* Nomes por fora do anel: dos grupos (submenu fechado) ou das opções do submenu aberto. */}
            {aberto && !sub.length ? grupos.map((grupo, i) => rotulo(grupo.rotulo, fatias[i], ANEL1[1] + 12, opacidadeRotulo, `gr-${grupo.chave}`)) : null}
            {aberto && sub.length ? sub.map((item, i) => rotulo(item.rotulo, fatiasSub[i], ANEL2[1] + 12, animSub, `sr-${item.chave}`)) : null}

            <Animated.View
                {...responder.panHandlers}
                style={[styles.botao, {
                    left: cx - BOTAO / 2,
                    top: cy - BOTAO / 2,
                    backgroundColor: aberto ? heroPalette.danger : heroPalette.primaryStrong,
                    borderColor: aberto ? 'rgba(255,255,255,0.35)' : heroPalette.borderStrong,
                    transform: [{ translateX: arrasto.x }, { translateY: arrasto.y }, { rotate: giro }],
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
    icone: { position: 'absolute', width: 40, height: 40, alignItems: 'center', justifyContent: 'center' },
    iconeImagem: { width: 26, height: 26 },
    contador: { position: 'absolute', top: -4, right: -6, minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
    contadorTexto: { color: '#fff', fontSize: 10, fontWeight: '900' },
    rotulo: { position: 'absolute', maxWidth: 180 },
    rotuloTexto: { color: '#fff', fontSize: 14, fontWeight: '900', textShadowColor: 'rgba(0,0,0,0.85)', textShadowOffset: { width: 0, height: 1 }, textShadowRadius: 4, paddingHorizontal: 4 },
    botao: { position: 'absolute', width: BOTAO, height: BOTAO, borderRadius: BOTAO / 2, alignItems: 'center', justifyContent: 'center', borderWidth: 2, elevation: 12, shadowColor: '#020617', shadowOpacity: 0.4, shadowRadius: 10, shadowOffset: { width: 0, height: 6 } },
    botaoTexto: { fontSize: 24, fontWeight: '900' },
    ponto: { position: 'absolute', top: 4, right: 4, width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: '#fff' },
});
