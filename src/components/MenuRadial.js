// Menu circular, no molde do menu do AnyDesk (2.9.2, 02/12/2026). Pedido do usuário (print do AnyDesk): "quero saber se
// tem como criar um menu no apk igual ao do anydesk app? se tiver faça, e faça melhor, e que as cores mudem com o tema".
// Um botão redondo preso na beirada da tela; o toque abre um semicírculo com os atalhos e o ✕ vermelho no lugar do botão.
// O que tem a mais que o do AnyDesk:
// - vale em todas as telas (some no login e nas telas de câmera, e enquanto o teclado está aberto);
// - arrasta para cima/baixo e para a outra beirada; o lugar fica guardado no celular;
// - cada atalho com o nome ao lado; contadores da fila de saída e dos avisos;
// - só os atalhos que a pessoa pode usar (as mesmas regras do ☰), sem o da tela em que já está;
// - abre com mola e vibra de leve; as cores vêm do tema da Aparência (heroPalette, aplicada antes das telas).
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Dimensions, Keyboard, PanResponder, StyleSheet, Text, TouchableOpacity, TouchableWithoutFeedback, Vibration, View } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { contarFila } from '../services/filaSaida';
import { podeLerNF } from '../utils/chaveNF';
import { heroPalette } from '../theme/heroTheme';

const BOTAO = 58;
const RAIO_DISCO = 165;
const RAIO_ICONES = 118;
const MAX_ATALHOS = 7; // mais que isso aperta o semicírculo (ícones e nomes se encostam); o resto fica no ☰
const ICONE = 50;
const MARGEM = 6;
const GUARDADO = 'galint_menu_radial_v1';
// Telas de câmera e login: o botão atrapalharia (a câmera ocupa a tela toda).
const SEM_MENU = new Set(['Login', 'Scanner', 'SeraQueTemos', 'EntrarComputador']);

const sim = (valor) => valor === true || valor === 1 || String(valor ?? '').trim() === '1';

// A mesma regra do ☰ da tela inicial (EstoqueScreen): a gerência não tinha Retirada/Devolução; o app só de retirada tem.
function podeMovimentar(user) {
    if (sim(user?.app_so_retirada)) return true;
    const cargo = String(user?.cargo || '').toLowerCase();
    const setor = String(user?.setor || '').toLowerCase();
    if (sim(user?.is_admin) || cargo.includes('almoxarif') || cargo === 'master') return true;
    return !(cargo.includes('gerente') || setor.includes('gerenc') || setor.includes('adm') || cargo.includes('supervisor') || setor.includes('supervisor'));
}

export function atalhosDoMenu(user, rota) {
    const soRetirada = sim(user?.app_so_retirada);
    const movimenta = podeMovimentar(user);
    const nf = podeLerNF(user);
    return [
        { chave: 'inicio', icone: '🏠', rotulo: 'Início', tela: 'Estoque' },
        movimenta && { chave: 'fila', icone: '📤', rotulo: 'Retirada', tela: 'FilaSaida' },
        movimenta && { chave: 'devolucao', icone: '📥', rotulo: 'Devolução', tela: 'Devolucao' },
        { chave: 'sera', icone: '🔎', rotulo: 'Será que temos!?', tela: 'SeraQueTemos' },
        nf && { chave: 'lernf', icone: '🧾', rotulo: 'Ler NF', tela: 'LerNF' },
        nf && { chave: 'pre', icone: '🖼️', rotulo: 'Pré-cadastrados', tela: 'PreCadastrados' },
        { chave: 'avisos', icone: '🔔', rotulo: 'Avisos', tela: 'Notifications' },
        { chave: 'computador', icone: '💻', rotulo: 'Entrar no computador', tela: 'EntrarComputador' },
        sim(user?.is_admin) && !soRetirada && { chave: 'relatorios', icone: '📊', rotulo: 'Relatórios', tela: 'Reports' },
    ].filter((atalho) => atalho && atalho.tela !== rota).slice(0, MAX_ATALHOS);
}

// Ângulos do semicírculo (graus, 0° = direita, 90° = para baixo): do alto para baixo, abrindo para o meio da tela.
export function angulos(quantidade, lado) {
    if (quantidade <= 0) return [];
    if (quantidade === 1) return [lado === 'esquerda' ? 0 : 180];
    const lista = [];
    for (let i = 0; i < quantidade; i += 1) {
        const grau = 265 - (i * 170) / (quantidade - 1); // 265° (acima) → 95° (abaixo), à esquerda do centro
        lista.push(lado === 'esquerda' ? (540 - grau) % 360 : grau); // espelho para a beirada esquerda
    }
    return lista;
}

export default function MenuRadial({ navigationRef, rota, insets }) {
    const [tela, setTela] = useState(Dimensions.get('window'));
    const [user, setUser] = useState(null);
    const [pos, setPos] = useState({ lado: 'direita', y: null });
    const [aberto, setAberto] = useState(false);
    const [teclado, setTeclado] = useState(false);
    const [contagem, setContagem] = useState({ fila: 0, avisos: 0 });
    const anim = useRef(new Animated.Value(0)).current;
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
            anim.setValue(0);
            return;
        }
        AsyncStorage.getItem('user').then((texto) => setUser(JSON.parse(texto || 'null'))).catch(() => setUser(null));
    }, [rota]); // eslint-disable-line react-hooks/exhaustive-deps

    const topo = (insets?.top || 0) + RAIO_DISCO + 30; // espaço para o nome do atalho de cima
    const fundo = tela.height - (insets?.bottom || 0) - RAIO_DISCO - 30;
    const prender = useCallback((y) => Math.max(topo, Math.min(fundo, y)), [fundo, topo]);
    const cy = prender(pos.y ?? tela.height * 0.62);
    const cx = pos.lado === 'esquerda' ? MARGEM + BOTAO / 2 : tela.width - MARGEM - BOTAO / 2;

    const atalhos = useMemo(() => atalhosDoMenu(user, rota), [rota, user]);
    const graus = useMemo(() => angulos(atalhos.length, pos.lado), [atalhos.length, pos.lado]);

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
        setAberto(true);
        anim.setValue(0);
        Animated.spring(anim, { toValue: 1, friction: 7, tension: 70, useNativeDriver: true }).start();
        contar(true);
    }, [anim, contar]);

    const fechar = useCallback((depois) => {
        Animated.timing(anim, { toValue: 0, duration: 150, useNativeDriver: true }).start(() => {
            setAberto(false);
            if (typeof depois === 'function') depois();
        });
    }, [anim]);

    const ir = useCallback((atalho) => {
        Vibration.vibrate(10);
        fechar(() => {
            if (navigationRef?.isReady?.()) navigationRef.navigate(atalho.tela, { user });
        });
    }, [fechar, navigationRef, user]);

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

    if (!user || !rota || SEM_MENU.has(rota) || teclado || !atalhos.length) return null;

    const escala = anim.interpolate({ inputRange: [0, 1], outputRange: [0.2, 1] });
    const opacidade = anim.interpolate({ inputRange: [0, 0.4, 1], outputRange: [0, 1, 1], extrapolate: 'clamp' });
    const opacidadeRotulo = anim.interpolate({ inputRange: [0, 0.7, 1], outputRange: [0, 0, 1], extrapolate: 'clamp' });
    const giro = anim.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '90deg'] });
    const contador = (chave) => (chave === 'fila' ? contagem.fila : chave === 'avisos' ? contagem.avisos : 0);

    return (
        <View style={StyleSheet.absoluteFill} pointerEvents="box-none">
            {aberto ? (
                <TouchableWithoutFeedback onPress={() => fechar()}>
                    <Animated.View style={[StyleSheet.absoluteFill, styles.fundo, { opacity: opacidade }]} />
                </TouchableWithoutFeedback>
            ) : null}

            {aberto ? (
                <Animated.View
                    pointerEvents="none"
                    style={[styles.disco, {
                        left: cx - RAIO_DISCO,
                        top: cy - RAIO_DISCO,
                        backgroundColor: heroPalette.primaryStrong,
                        borderColor: heroPalette.borderStrong,
                        opacity: opacidade,
                        transform: [{ scale: escala }],
                    }]}
                />
            ) : null}

            {aberto ? atalhos.map((atalho, indice) => {
                const rad = (graus[indice] * Math.PI) / 180;
                const dx = Math.cos(rad) * RAIO_ICONES;
                const dy = Math.sin(rad) * RAIO_ICONES;
                const rx = cx + Math.cos(rad) * (RAIO_DISCO + 10);
                const ry = cy + Math.sin(rad) * (RAIO_DISCO + 10);
                const numero = contador(atalho.chave);
                return (
                    <React.Fragment key={atalho.chave}>
                        <Animated.View
                            style={[styles.icone, {
                                left: cx - ICONE / 2,
                                top: cy - ICONE / 2,
                                backgroundColor: heroPalette.bg,
                                borderColor: heroPalette.primary,
                                opacity: opacidade,
                                transform: [
                                    { translateX: anim.interpolate({ inputRange: [0, 1], outputRange: [0, dx] }) },
                                    { translateY: anim.interpolate({ inputRange: [0, 1], outputRange: [0, dy] }) },
                                ],
                            }]}
                        >
                            <TouchableOpacity style={styles.iconeToque} onPress={() => ir(atalho)} activeOpacity={0.7} accessibilityLabel={atalho.rotulo}>
                                <Text style={styles.iconeTexto}>{atalho.icone}</Text>
                            </TouchableOpacity>
                            {numero > 0 ? (
                                <View style={[styles.contador, { backgroundColor: heroPalette.danger }]} pointerEvents="none">
                                    <Text style={styles.contadorTexto}>{numero > 99 ? '99+' : numero}</Text>
                                </View>
                            ) : null}
                        </Animated.View>
                        <Animated.View
                            pointerEvents="box-none"
                            style={[styles.rotulo, pos.lado === 'esquerda' ? { left: rx } : { right: tela.width - rx }, { top: ry - 13, opacity: opacidadeRotulo }]}
                        >
                            <TouchableOpacity onPress={() => ir(atalho)} activeOpacity={0.7}>
                                <Text style={[styles.rotuloTexto, { textAlign: pos.lado === 'esquerda' ? 'left' : 'right' }]} numberOfLines={1}>{atalho.rotulo}</Text>
                            </TouchableOpacity>
                        </Animated.View>
                    </React.Fragment>
                );
            }) : null}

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
    disco: { position: 'absolute', width: RAIO_DISCO * 2, height: RAIO_DISCO * 2, borderRadius: RAIO_DISCO, borderWidth: 2 },
    icone: { position: 'absolute', width: ICONE, height: ICONE, borderRadius: ICONE / 2, borderWidth: 2, elevation: 8 },
    iconeToque: { flex: 1, alignItems: 'center', justifyContent: 'center' },
    iconeTexto: { fontSize: 23 },
    contador: { position: 'absolute', top: -6, right: -6, minWidth: 22, height: 22, borderRadius: 11, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 },
    contadorTexto: { color: '#fff', fontSize: 11, fontWeight: '900' },
    rotulo: { position: 'absolute', maxWidth: 170 },
    rotuloTexto: { color: '#fff', fontSize: 14, fontWeight: '900', textShadowColor: 'rgba(0,0,0,0.8)', textShadowOffset: { width: 0, height: 1 }, textShadowRadius: 4, paddingHorizontal: 4 },
    botao: { position: 'absolute', width: BOTAO, height: BOTAO, borderRadius: BOTAO / 2, alignItems: 'center', justifyContent: 'center', borderWidth: 2, elevation: 12, shadowColor: '#020617', shadowOpacity: 0.4, shadowRadius: 10, shadowOffset: { width: 0, height: 6 } },
    botaoTexto: { fontSize: 24, fontWeight: '900' },
    ponto: { position: 'absolute', top: 4, right: 4, width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: '#fff' },
});
