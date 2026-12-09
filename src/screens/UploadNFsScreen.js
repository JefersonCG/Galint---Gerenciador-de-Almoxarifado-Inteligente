// Upload NFs (2.9.9, 09/12/2026). Pedido do usuário: "coloca o upload NFs no apk!".
// A mesma fila da página Uploads NFs do site (/api/mobile/nf/uploads): os PDFs sobem um por vez, com a tartaruga
// andando conforme o envio (como no site e no "Será que temos!?"), e a lista mostra o que está lendo, o que está pronto
// para conferir, o erro e a NF que já consta no sistema. Quem lê NF toca na pronta e abre o Ler NF com ela.
// PDF: vários de uma vez (seletor do Android) ou digitalizado (scanner do Google); o PDF compartilhado para o GALINT
// chega aqui para quem só tem "Pode enviar NF" (EstoqueScreen).
// Regras do usuário: sem textos explicativos.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Animated, Easing, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { digitalizarDocumento, escolherPdfs } from '../services/documento';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';

const TRILHA = 220;
const DE_NOVO_MS = 4000; // enquanto alguma NF está lendo
const ICONE = { lendo: '⏳', lida: '✅', erro: '⚠️', duplicada: '🔁', arquivada: '📁' };
const COR = { lendo: heroPalette.primary, lida: heroPalette.success, erro: heroPalette.danger, duplicada: heroPalette.warning, arquivada: heroPalette.textMuted };

const dinheiro = (valor) => (valor == null ? '' : `R$ ${Number(valor).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const ehPdf = (arquivo) => String(arquivo?.tipo || '').toLowerCase() === 'application/pdf' || /\.pdf$/i.test(String(arquivo?.nome || ''));

// A tartaruga anda na trilha até onde o envio chegou (fracao de 0 a 1), com o passo balançando.
function Tartaruga({ fracao, texto }) {
    const pos = useRef(new Animated.Value(0)).current;
    const passo = useRef(new Animated.Value(0)).current;
    useEffect(() => {
        Animated.timing(pos, { toValue: Math.max(0, Math.min(1, fracao || 0)), duration: 250, easing: Easing.linear, useNativeDriver: true }).start();
    }, [fracao, pos]);
    useEffect(() => {
        const pisada = Animated.loop(Animated.sequence([
            Animated.timing(passo, { toValue: 1, duration: 220, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
            Animated.timing(passo, { toValue: 0, duration: 220, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
        ]));
        pisada.start();
        return () => pisada.stop();
    }, [passo]);
    const translateX = pos.interpolate({ inputRange: [0, 1], outputRange: [-TRILHA / 2 + 18, TRILHA / 2 - 18] });
    const translateY = passo.interpolate({ inputRange: [0, 1], outputRange: [0, -4] });
    const rotate = passo.interpolate({ inputRange: [0, 1], outputRange: ['-4deg', '4deg'] });
    const rastroEscala = pos.interpolate({ inputRange: [0, 1], outputRange: [0.001, 1] });
    const rastroDesloca = pos.interpolate({ inputRange: [0, 1], outputRange: [-TRILHA / 2, 0] });
    return (
        <View style={styles.progresso}>
            <View style={styles.trilha}>
                <Animated.View style={[styles.rastro, { transform: [{ translateX: rastroDesloca }, { scaleX: rastroEscala }] }]} />
                {/* O emoji olha para a esquerda: espelhado, ela anda para a direita. */}
                <Animated.Text style={[styles.tartaruga, { transform: [{ translateX }, { translateY }, { rotate }, { scaleX: -1 }] }]}>🐢</Animated.Text>
            </View>
            <Text style={styles.progressoTexto}>{texto}</Text>
        </View>
    );
}

export default function UploadNFsScreen({ navigation, route }) {
    const user = route.params?.user || null;
    const [lista, setLista] = useState({ carregando: true, itens: [], podeConferir: false, aviso: '' });
    const [envio, setEnvio] = useState(null); // { atual, total, fracao, nome }
    const [resultado, setResultado] = useState(null); // { enviadas, avisos: [], erros: [] }
    const tentativa = useRef(null);
    const pedido = useRef(0);
    const enviando = useRef(false);
    const recebido = useRef(null);

    const carregar = useCallback(async () => {
        clearTimeout(tentativa.current);
        const meu = ++pedido.current;
        const resposta = await ApiService.nfUploads();
        if (meu !== pedido.current) return;
        const itens = resposta?.success && Array.isArray(resposta.data?.itens) ? resposta.data.itens : [];
        setLista({
            carregando: false,
            itens,
            podeConferir: Boolean(resposta?.data?.pode_conferir),
            aviso: resposta?.success ? '' : (resposta?.message || 'Sem resposta do servidor.'),
        });
        if (itens.some((item) => item.status === 'lendo')) tentativa.current = setTimeout(carregar, DE_NOVO_MS);
    }, []);

    useFocusEffect(useCallback(() => {
        carregar();
        return () => clearTimeout(tentativa.current);
    }, [carregar]));
    useEffect(() => () => clearTimeout(tentativa.current), []);

    const enviar = useCallback(async (arquivos) => {
        const pdfs = (arquivos || []).filter(Boolean);
        if (!pdfs.length || enviando.current) return;
        enviando.current = true;
        InactivityService.recordActivity();
        const saida = { enviadas: 0, avisos: [], erros: [] };
        setResultado(null);
        for (let i = 0; i < pdfs.length; i += 1) {
            const arquivo = pdfs[i];
            const nome = arquivo.nome || `NF ${i + 1}.pdf`;
            setEnvio({ atual: i + 1, total: pdfs.length, fracao: i / pdfs.length, nome });
            if (!ehPdf(arquivo)) {
                saida.erros.push(`${nome}: só PDF.`);
                continue;
            }
            const resposta = await ApiService.nfUploadEnviar(arquivo, (parte) => {
                InactivityService.recordActivity();
                setEnvio({ atual: i + 1, total: pdfs.length, fracao: (i + (parte ?? 0)) / pdfs.length, nome });
            });
            if (resposta?.success) {
                saida.enviadas += 1;
                (resposta.data?.avisos || []).forEach((aviso) => saida.avisos.push(aviso));
            } else if (resposta?.status === 409) {
                saida.avisos.push(resposta.message || `${nome}: já consta no sistema.`);
            } else {
                saida.erros.push(`${nome}: ${resposta?.message || 'não foi.'}`);
            }
        }
        setEnvio({ atual: pdfs.length, total: pdfs.length, fracao: 1, nome: '' });
        setTimeout(() => setEnvio(null), 600);
        setResultado(saida);
        enviando.current = false;
        carregar();
    }, [carregar]);

    // PDF compartilhado para o GALINT (EstoqueScreen manda { arquivos, envioId }): sobe sozinho, uma vez.
    useEffect(() => {
        const arquivos = route.params?.arquivos;
        const id = route.params?.envioId;
        if (!Array.isArray(arquivos) || !arquivos.length || recebido.current === id) return;
        recebido.current = id;
        enviar(arquivos);
    }, [enviar, route.params?.arquivos, route.params?.envioId]);

    const pegar = useCallback(async (modo) => {
        if (enviando.current) return;
        InactivityService.recordActivity();
        try {
            if (modo === 'digitalizar') {
                const arquivo = await digitalizarDocumento();
                if (arquivo) enviar([arquivo]);
                return;
            }
            const arquivos = await escolherPdfs();
            if (arquivos.length) enviar(arquivos);
        } catch (erro) {
            Alert.alert('Upload NFs', erro?.message || 'Não deu para abrir os arquivos.');
        }
    }, [enviar]);

    const abrir = useCallback((item) => {
        InactivityService.recordActivity();
        if (item.status === 'lida' && lista.podeConferir) {
            navigation.navigate('LerNF', { user, leituraId: item.id });
            return;
        }
        const linhas = [item.situacao, item.mensagem, item.ja_temos ? `NF ${item.ja_temos}` : '', ...(item.parecidas || [])].filter(Boolean);
        Alert.alert(item.numero ? `NF ${item.numero}` : (item.arquivo || 'NF'), linhas.join('\n'));
    }, [lista.podeConferir, navigation, user]);

    const ocupado = Boolean(envio);
    const pendentes = lista.itens.filter((item) => item.status !== 'arquivada').length;
    return (
        <ScrollView style={styles.container} contentContainerStyle={styles.content}>
            <View style={styles.botoes}>
                <TouchableOpacity style={[styles.botao, ocupado && styles.botaoOcupado]} onPress={() => pegar('pdf')} disabled={ocupado} activeOpacity={0.85}>
                    <Text style={styles.botaoIcone}>📄</Text>
                    <Text style={styles.botaoTexto}>PDF</Text>
                </TouchableOpacity>
                <TouchableOpacity style={[styles.botao, styles.botaoAlt, ocupado && styles.botaoOcupado]} onPress={() => pegar('digitalizar')} disabled={ocupado} activeOpacity={0.85}>
                    <Text style={styles.botaoIcone}>📷</Text>
                    <Text style={styles.botaoTexto}>Digitalizar</Text>
                </TouchableOpacity>
            </View>

            {envio ? (
                <Tartaruga
                    fracao={envio.fracao}
                    texto={envio.total > 1 ? `${envio.atual} de ${envio.total} · ${Math.round(envio.fracao * 100)}%` : `${Math.round(envio.fracao * 100)}%`}
                />
            ) : null}

            {resultado && !envio ? (
                <View style={styles.resultado}>
                    {resultado.enviadas ? <Text style={styles.ok}>✓ {resultado.enviadas === 1 ? '1 enviada' : `${resultado.enviadas} enviadas`}</Text> : null}
                    {resultado.avisos.map((texto, i) => <Text key={`a${i}`} style={styles.avisoLinha}>🔁 {texto}</Text>)}
                    {resultado.erros.map((texto, i) => <Text key={`e${i}`} style={styles.erroLinha}>✖ {texto}</Text>)}
                </View>
            ) : null}

            <View style={styles.topo}>
                <Text style={styles.titulo}>{pendentes === 1 ? '1 na fila' : `${pendentes} na fila`}</Text>
                {lista.carregando ? <ActivityIndicator color={heroPalette.primary} /> : (
                    <TouchableOpacity onPress={carregar} hitSlop={10} accessibilityLabel="Atualizar">
                        <Text style={styles.atualizar}>⟳</Text>
                    </TouchableOpacity>
                )}
            </View>
            {lista.aviso ? <Text style={styles.aviso}>{lista.aviso}</Text> : null}

            {lista.itens.map((item) => (
                <TouchableOpacity key={item.id} style={styles.linha} onPress={() => abrir(item)} activeOpacity={0.8}>
                    <Text style={styles.linhaIcone}>{ICONE[item.status] || '📄'}</Text>
                    <View style={styles.texto}>
                        <Text style={styles.nome} numberOfLines={1}>{item.numero ? `${item.modelo || 'NF'} ${item.numero}` : (item.arquivo || 'NF')}</Text>
                        <Text style={styles.detalhe} numberOfLines={1}>
                            {[item.fornecedor, dinheiro(item.total), item.itens ? `${item.itens} ${item.itens === 1 ? 'item' : 'itens'}` : ''].filter(Boolean).join(' · ') || item.arquivo || ''}
                        </Text>
                        <Text style={styles.quem} numberOfLines={1}>{[item.enviado_por, item.quando].filter(Boolean).join(' · ')}</Text>
                    </View>
                    <Text style={[styles.situacao, { color: COR[item.status] || heroPalette.textSoft }]} numberOfLines={2}>
                        {item.fila ? `${item.situacao} · ${item.fila}º` : item.situacao}
                    </Text>
                </TouchableOpacity>
            ))}
        </ScrollView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 40 },
    botoes: { flexDirection: 'row', gap: 12, marginBottom: 14 },
    botao: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: 18, borderRadius: 18, backgroundColor: heroPalette.primaryStrong, ...heroSoftShadow },
    botaoAlt: { backgroundColor: heroPalette.panelAlt, borderWidth: 1, borderColor: heroPalette.border },
    botaoOcupado: { opacity: 0.5 },
    botaoIcone: { fontSize: 30 },
    botaoTexto: { color: heroPalette.text, fontSize: 16, fontWeight: '900', marginTop: 4 },
    progresso: { alignItems: 'center', paddingVertical: 16, paddingHorizontal: 20, borderRadius: 22, backgroundColor: heroPalette.panel, marginBottom: 14, borderWidth: 1, borderColor: heroPalette.border },
    trilha: { width: TRILHA, height: 46, justifyContent: 'flex-end', alignItems: 'center', overflow: 'hidden' },
    rastro: { position: 'absolute', left: 0, bottom: 4, width: TRILHA, height: 4, borderRadius: 2, backgroundColor: heroPalette.primary, opacity: 0.85 },
    tartaruga: { fontSize: 34, marginBottom: 4 },
    progressoTexto: { color: heroPalette.text, fontSize: 16, fontWeight: '900', marginTop: 8 },
    resultado: { marginBottom: 12, gap: 4 },
    ok: { color: heroPalette.success, fontSize: 15, fontWeight: '800' },
    avisoLinha: { color: heroPalette.warning, fontSize: 13, fontWeight: '700' },
    erroLinha: { color: heroPalette.danger, fontSize: 13, fontWeight: '700' },
    topo: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 },
    titulo: { color: heroPalette.text, fontSize: 18, fontWeight: '800' },
    atualizar: { color: heroPalette.primary, fontSize: 22, fontWeight: '900' },
    aviso: { color: heroPalette.textMuted, fontSize: 14, marginBottom: 12 },
    linha: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: heroPalette.panel, borderRadius: 14, padding: 12, marginBottom: 8, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    linhaIcone: { fontSize: 24 },
    texto: { flex: 1 },
    nome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    detalhe: { color: heroPalette.textSoft, fontSize: 12, marginTop: 2 },
    quem: { color: heroPalette.textMuted, fontSize: 11, marginTop: 2 },
    situacao: { fontSize: 11, fontWeight: '900', maxWidth: 110, textAlign: 'right' },
});
