// Saldo a conferir (2.9.8, 08/12/2026). Pedido do usuário: "pode fazer o 'Saldo a conferir' e coloca ele no apk também.
// e ele vai mostrar quais itens têm que ter conferência, e ao clicar vai abrir como se fosse a tela de 'toque para
// ler'". A lista vem do servidor (/api/mobile/saldo-a-conferir: embalagem contada como unidade, devolução repetida,
// negativo, cópia de 19/08, contagem que não fecha); o toque abre o mesmo painel de contagem da tela inicial
// (StockCountPanel) e, gravada a contagem, o item sai da lista. Só quem pode alterar o estoque.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Image, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import StockCountPanel, { resolvePhotoUri } from '../components/StockCountPanel';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';

const DE_NOVO_MS = 3000;

export default function SaldoConferirScreen() {
    const [estado, setEstado] = useState({ carregando: true, calculando: false, itens: [], aviso: '' });
    const [painel, setPainel] = useState(null); // { item, loading, note }
    const [recado, setRecado] = useState('');
    const tentativa = useRef(null);
    const pedido = useRef(0);

    const carregar = useCallback(async () => {
        clearTimeout(tentativa.current);
        const meu = ++pedido.current;
        setEstado((atual) => ({ ...atual, carregando: true }));
        const resposta = await ApiService.getSaldoAConferir();
        if (meu !== pedido.current) return;
        const calculando = Boolean(resposta?.success && resposta.pronto === false);
        setEstado({
            carregando: false,
            calculando,
            itens: resposta?.success && Array.isArray(resposta.itens) ? resposta.itens : [],
            aviso: resposta?.success ? '' : (resposta?.message || 'Sem resposta do servidor.'),
        });
        if (calculando) tentativa.current = setTimeout(carregar, DE_NOVO_MS);
    }, []);

    useFocusEffect(useCallback(() => {
        carregar();
        return () => clearTimeout(tentativa.current);
    }, [carregar]));
    useEffect(() => () => clearTimeout(tentativa.current), []);

    const abrir = useCallback(async (linha) => {
        InactivityService.recordActivity();
        setRecado('');
        const base = { codigo: linha.codigo, descricao: linha.descricao, foto_url: linha.foto_url, saldo_display: linha.saldo_display };
        setPainel({ item: base, loading: true, note: '' });
        const resultado = await ApiService.buscarItemContagem(linha.codigo);
        if (resultado?.success && resultado.item) {
            setPainel((atual) => (atual?.item?.codigo === linha.codigo ? { item: { ...base, ...resultado.item }, loading: false, note: '' } : atual));
            return;
        }
        setPainel((atual) => (atual?.item?.codigo === linha.codigo
            ? { item: { ...base, pode_ajustar: false }, loading: false, note: resultado?.message || 'Não foi possível buscar o item.' }
            : atual));
    }, []);

    const fechar = useCallback(() => setPainel(null), []);

    const gravado = useCallback((item, resultado) => {
        const antes = item?.saldo_display || '';
        const depois = resultado?.saldo_display || '';
        setRecado(resultado?.changed ? `${item?.descricao}: ${antes} → ${depois}` : `${item?.descricao}: já estava certo (${depois || antes}).`);
        setEstado((atual) => ({ ...atual, itens: atual.itens.filter((linha) => linha.codigo !== item?.codigo) }));
        setPainel(null);
    }, []);

    if (painel) {
        return (
            <ScrollView style={styles.container} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
                <StockCountPanel item={painel.item} detailsLoading={painel.loading} note={painel.note} onSaved={gravado} onClose={fechar} />
            </ScrollView>
        );
    }

    const total = estado.itens.length;
    return (
        <ScrollView style={styles.container} contentContainerStyle={styles.content}>
            <View style={styles.topo}>
                <Text style={styles.titulo}>{estado.calculando ? 'Calculando…' : total === 1 ? '1 item' : `${total} itens`}</Text>
                {estado.carregando || estado.calculando ? <ActivityIndicator color={heroPalette.primary} /> : null}
            </View>
            {recado ? <Text style={styles.recado}>{recado}</Text> : null}
            {estado.aviso ? <Text style={styles.aviso}>{estado.aviso}</Text> : null}
            {!estado.carregando && !estado.calculando && !estado.aviso && !total ? <Text style={styles.aviso}>Nenhum item para conferir.</Text> : null}
            {estado.itens.map((linha) => {
                const foto = linha.foto_url ? resolvePhotoUri({ foto_url: linha.foto_url }) || linha.foto_url : null;
                return (
                    <TouchableOpacity key={linha.codigo} style={styles.linha} onPress={() => abrir(linha)} activeOpacity={0.8}>
                        {foto ? <Image source={{ uri: foto }} style={styles.foto} /> : (
                            <View style={[styles.foto, styles.semFoto]}><Text style={styles.semFotoIcone}>📦</Text></View>
                        )}
                        <View style={styles.texto}>
                            <Text style={styles.nome} numberOfLines={2}>{linha.descricao}</Text>
                            <Text style={styles.motivo} numberOfLines={1}>{linha.motivo}</Text>
                        </View>
                        <Text style={styles.saldo} numberOfLines={2}>{linha.saldo_display}</Text>
                    </TouchableOpacity>
                );
            })}
        </ScrollView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 40 },
    topo: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 },
    titulo: { color: heroPalette.text, fontSize: 18, fontWeight: '800' },
    recado: { color: heroPalette.success, fontSize: 14, fontWeight: '700', marginBottom: 12 },
    aviso: { color: heroPalette.textMuted, fontSize: 14, marginBottom: 12 },
    linha: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: heroPalette.panel, borderRadius: 14, padding: 10, marginBottom: 8, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    foto: { width: 56, height: 56, borderRadius: 12, backgroundColor: '#fff' },
    semFoto: { alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panelSoft },
    semFotoIcone: { fontSize: 24 },
    texto: { flex: 1 },
    nome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    motivo: { color: heroPalette.warning, fontSize: 11, fontWeight: '800', marginTop: 3 },
    saldo: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '800', maxWidth: 110, textAlign: 'right' },
});
