// Entrar no computador pelo QR (2.7.6). Pedido do usuário em 01/12/2026: "quero que o GALINT faça login via web igual ao
// Pipocas, por QR Code". A tela de login do site mostra um QR e um número: aqui o app lê o QR, a pessoa toca no mesmo
// número entre três (contra o golpe de mandar o QR de outra tela), confirma com a digital (ou a senha do celular) e o
// navegador entra com o usuário do app. Servidor: /api/mobile/qr/ler e /qr/confirmar (galint_flask/services/login_qr.py).
// Pela internet (galint-almoxarifado.com.br) o site só entra assim; na rede, também com matrícula e senha.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as LocalAuthentication from 'expo-local-authentication';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { heroPalette } from '../theme/heroTheme';

// Digital, rosto ou a senha do celular. Celular sem nenhuma trava não libera o computador.
async function confirmarComADigital() {
    try {
        const nivel = await LocalAuthentication.getEnrolledLevelAsync();
        if (nivel === LocalAuthentication.SecurityLevel.NONE) {
            return { ok: false, message: 'Cadastre a digital ou uma senha de tela neste celular para entrar no computador.' };
        }
        const resultado = await LocalAuthentication.authenticateAsync({ promptMessage: 'Entrar no computador', cancelLabel: 'Cancelar' });
        return resultado.success ? { ok: true } : { ok: false, cancelado: true };
    } catch (erro) {
        return { ok: false, message: 'Não foi possível conferir a digital.' };
    }
}

export default function EntrarComputadorScreen({ navigation }) {
    const [permission, requestPermission] = useCameraPermissions();
    const [fase, setFase] = useState('camera'); // camera | numeros | enviando | pronto | erro
    const [pedido, setPedido] = useState(null); // { qr, computador, opcoes }
    const [mensagem, setMensagem] = useState('');
    const lendo = useRef(false);

    useEffect(() => {
        if (permission && !permission.granted && permission.canAskAgain) requestPermission();
    }, [permission, requestPermission]);

    const lerDeNovo = useCallback(() => {
        lendo.current = false;
        setPedido(null);
        setMensagem('');
        setFase('camera');
    }, []);

    const aoLer = useCallback(async ({ data }) => {
        if (lendo.current) return;
        lendo.current = true;
        InactivityService.recordActivity();
        const texto = String(data || '').trim();
        if (!texto.startsWith('GALINT-ENTRAR:')) {
            setMensagem('Este QR não é o do login do GALINT.');
            setFase('erro');
            return;
        }
        setFase('enviando');
        const resposta = await ApiService.qrLogin('ler', { qr: texto });
        if (!resposta?.success) {
            setMensagem(resposta?.message || 'Não foi possível ler este QR.');
            setFase('erro');
            return;
        }
        setPedido({ qr: texto, computador: resposta.data?.computador || 'Computador', opcoes: resposta.data?.opcoes || [] });
        setFase('numeros');
    }, []);

    const tocarNumero = useCallback(async (numero) => {
        if (!pedido) return;
        InactivityService.recordActivity();
        const digital = await confirmarComADigital();
        if (!digital.ok) {
            if (digital.message) {
                setMensagem(digital.message);
                setFase('erro');
            }
            return; // cancelou a digital: continua nos números
        }
        setFase('enviando');
        const resposta = await ApiService.qrLogin('confirmar', { qr: pedido.qr, numero });
        if (!resposta?.success) {
            setMensagem(resposta?.message || 'Não foi possível liberar o computador.');
            setFase('erro');
            return;
        }
        setFase('pronto');
        setTimeout(() => navigation.goBack(), 1500);
    }, [navigation, pedido]);

    if (fase === 'camera') {
        if (!permission?.granted) {
            return (
                <View style={styles.centro}>
                    <TouchableOpacity style={styles.botao} onPress={requestPermission} activeOpacity={0.85}>
                        <Text style={styles.botaoTexto}>Permitir a câmera</Text>
                    </TouchableOpacity>
                </View>
            );
        }
        return (
            <View style={styles.tela}>
                <CameraView
                    style={StyleSheet.absoluteFill}
                    facing="back"
                    autoFocus="on"
                    barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
                    onBarcodeScanned={aoLer}
                />
                <View style={styles.moldura} pointerEvents="none" />
                <Text style={styles.legendaCamera}>QR da tela do computador</Text>
            </View>
        );
    }

    return (
        <View style={styles.centro}>
            {fase === 'enviando' ? <ActivityIndicator size="large" color={heroPalette.primary} /> : null}
            {fase === 'numeros' && pedido ? (
                <>
                    <Text style={styles.computador}>💻 {pedido.computador}</Text>
                    <Text style={styles.titulo}>Toque no número da tela</Text>
                    <View style={styles.numeros}>
                        {pedido.opcoes.map((numero) => (
                            <TouchableOpacity key={String(numero)} style={styles.numero} onPress={() => tocarNumero(numero)} activeOpacity={0.8}>
                                <Text style={styles.numeroTexto}>{numero}</Text>
                            </TouchableOpacity>
                        ))}
                    </View>
                </>
            ) : null}
            {fase === 'pronto' ? (
                <>
                    <Text style={styles.pronto}>✓</Text>
                    <Text style={styles.titulo}>Computador liberado</Text>
                </>
            ) : null}
            {fase === 'erro' ? (
                <>
                    <Text style={styles.erro}>{mensagem}</Text>
                    <TouchableOpacity style={styles.botao} onPress={lerDeNovo} activeOpacity={0.85}>
                        <Text style={styles.botaoTexto}>Ler de novo</Text>
                    </TouchableOpacity>
                </>
            ) : null}
        </View>
    );
}

const styles = StyleSheet.create({
    tela: { flex: 1, backgroundColor: '#000' },
    moldura: { position: 'absolute', alignSelf: 'center', top: '22%', width: 250, height: 250, borderWidth: 3, borderColor: heroPalette.primary, borderRadius: 18 },
    legendaCamera: { position: 'absolute', bottom: 60, alignSelf: 'center', color: '#fff', fontSize: 16, fontWeight: '800', backgroundColor: 'rgba(0,0,0,0.55)', paddingHorizontal: 14, paddingVertical: 8, borderRadius: 12 },
    centro: { flex: 1, backgroundColor: heroPalette.bg, alignItems: 'center', justifyContent: 'center', padding: 24, gap: 18 },
    computador: { color: heroPalette.textMuted, fontSize: 15, fontWeight: '700' },
    titulo: { color: heroPalette.text, fontSize: 20, fontWeight: '800', textAlign: 'center' },
    numeros: { flexDirection: 'row', gap: 16, marginTop: 8 },
    numero: { width: 92, height: 92, borderRadius: 20, backgroundColor: heroPalette.panel, borderWidth: 2, borderColor: heroPalette.primary, alignItems: 'center', justifyContent: 'center' },
    numeroTexto: { color: heroPalette.text, fontSize: 36, fontWeight: '800' },
    pronto: { color: heroPalette.success || '#22c55e', fontSize: 72, fontWeight: '800' },
    erro: { color: heroPalette.text, fontSize: 16, fontWeight: '700', textAlign: 'center' },
    botao: { backgroundColor: heroPalette.primaryStrong, borderRadius: 14, paddingHorizontal: 24, paddingVertical: 14 },
    botaoTexto: { color: heroPalette.bg, fontSize: 16, fontWeight: '800' },
});
