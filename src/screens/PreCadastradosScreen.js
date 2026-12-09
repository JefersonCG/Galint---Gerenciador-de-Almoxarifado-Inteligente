// Pré-cadastrados com foto pelo celular (2.9.0, 02/12/2026). Pedido do usuário: "pelo APK mesmo após o cadastro dos
// itens e finalizado possamos depois em pré-cadastrados colocar a foto. pois no celular não consigo colocar o link da
// imagem do item". Lista os itens no pré-cadastro por NF (todos, ou só os da NF que acabou de entrar: params.codigos);
// o toque no item abre a câmera ou a galeria e a foto vai direto para o item (/api/mobile/itens/<codigo>/foto).
import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import * as ImagePicker from 'expo-image-picker';

import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { resolvePhotoUri } from '../components/StockCountPanel';
import FotoItem from '../components/FotoItem';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';

export default function PreCadastradosScreen({ route }) {
    const codigos = route.params?.codigos || null;
    const [estado, setEstado] = useState({ carregando: true, notas: [], aviso: '' });
    const [enviando, setEnviando] = useState(null); // código do item com a foto subindo

    const carregar = useCallback(async () => {
        setEstado((atual) => ({ ...atual, carregando: true }));
        const resposta = await ApiService.preCadastrados(codigos);
        setEstado({
            carregando: false,
            notas: resposta?.success && Array.isArray(resposta.data) ? resposta.data : [],
            aviso: resposta?.success ? '' : (resposta?.message || 'Sem resposta do servidor.'),
        });
    }, [codigos]);

    useFocusEffect(useCallback(() => {
        carregar();
        return undefined;
    }, [carregar]));

    const gravar = useCallback(async (item, origem) => {
        InactivityService.recordActivity();
        try {
            const permissao = origem === 'camera'
                ? await ImagePicker.requestCameraPermissionsAsync()
                : await ImagePicker.requestMediaLibraryPermissionsAsync();
            if (!permissao.granted) {
                Alert.alert('Permissão', origem === 'camera' ? 'Libere a câmera para o GALINT.' : 'Libere as fotos para o GALINT.');
                return;
            }
            const opcoes = { allowsEditing: true, aspect: [1, 1], quality: 0.7 };
            const resultado = origem === 'camera'
                ? await ImagePicker.launchCameraAsync(opcoes)
                : await ImagePicker.launchImageLibraryAsync({ ...opcoes, mediaTypes: ImagePicker.MediaTypeOptions.Images });
            const foto = !resultado.canceled && resultado.assets?.[0]?.uri;
            if (!foto) return;
            setEnviando(item.codigo);
            const resposta = await ApiService.fotoDoItem(item.codigo, foto);
            setEnviando(null);
            if (!resposta?.success) {
                Alert.alert('Foto', resposta?.message || 'Não deu para gravar a foto.');
                return;
            }
            const nova = `${resposta.foto_url}${String(resposta.foto_url).includes('?') ? '&' : '?'}t=${Date.now()}`;
            setEstado((atual) => ({
                ...atual,
                notas: atual.notas.map((nota) => ({
                    ...nota,
                    itens: nota.itens.map((linha) => (linha.codigo === item.codigo ? { ...linha, foto_url: nova } : linha)),
                })),
            }));
        } catch (erro) {
            setEnviando(null);
            Alert.alert('Foto', 'Não deu para abrir a câmera ou a galeria.');
        }
    }, []);

    const escolher = (item) => {
        Alert.alert(item.descricao, null, [
            { text: 'Cancelar', style: 'cancel' },
            { text: 'Galeria', onPress: () => gravar(item, 'galeria') },
            { text: 'Câmera', onPress: () => gravar(item, 'camera') },
        ]);
    };

    const total = estado.notas.reduce((soma, nota) => soma + nota.itens.length, 0);
    const semFoto = estado.notas.reduce((soma, nota) => soma + nota.itens.filter((linha) => !linha.foto_url).length, 0);

    return (
        <ScrollView style={styles.container} contentContainerStyle={styles.content}>
            <View style={styles.topo}>
                <Text style={styles.titulo}>{total === 1 ? '1 item' : `${total} itens`}</Text>
                {estado.carregando ? <ActivityIndicator color={heroPalette.primary} /> : (
                    <Text style={[styles.contador, semFoto ? styles.contadorFalta : null]}>{semFoto ? `${semFoto} sem foto` : 'todos com foto'}</Text>
                )}
            </View>
            {estado.aviso ? <Text style={styles.aviso}>{estado.aviso}</Text> : null}
            {!estado.carregando && !estado.aviso && !total ? <Text style={styles.aviso}>Nenhum item no pré-cadastro.</Text> : null}
            {estado.notas.map((nota) => (
                <View key={`${nota.numero}-${nota.fornecedor}`} style={styles.nota}>
                    <Text style={styles.notaTitulo} numberOfLines={1}>{[nota.tipo || 'NF', nota.numero].filter(Boolean).join(' ')}{nota.fornecedor ? ` · ${nota.fornecedor}` : ''}</Text>
                    {nota.itens.map((item) => {
                        const foto = item.foto_url ? resolvePhotoUri({ foto_url: item.foto_url }) || item.foto_url : null;
                        return (
                            <TouchableOpacity key={item.codigo} style={styles.linha} onPress={() => escolher(item)} activeOpacity={0.8} disabled={enviando === item.codigo}>
                                {foto ? <FotoItem uri={foto} style={styles.foto} /> : (
                                    <View style={[styles.foto, styles.semFoto]}><Text style={styles.semFotoIcone}>📷</Text></View>
                                )}
                                <View style={styles.texto}>
                                    <Text style={styles.nome} numberOfLines={2}>{item.descricao}</Text>
                                    <Text style={styles.detalhe} numberOfLines={1}>{[item.quantidade, item.codigo].filter(Boolean).join(' · ')}</Text>
                                </View>
                                {enviando === item.codigo ? <ActivityIndicator color={heroPalette.primary} /> : null}
                            </TouchableOpacity>
                        );
                    })}
                </View>
            ))}
        </ScrollView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 40 },
    topo: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 },
    titulo: { color: heroPalette.text, fontSize: 18, fontWeight: '800' },
    contador: { color: heroPalette.success, fontSize: 14, fontWeight: '800' },
    contadorFalta: { color: heroPalette.warning },
    aviso: { color: heroPalette.textMuted, fontSize: 14, marginBottom: 12 },
    nota: { marginBottom: 16 },
    notaTitulo: { color: heroPalette.textSoft, fontSize: 14, fontWeight: '800', marginBottom: 8 },
    linha: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: heroPalette.panel, borderRadius: 14, padding: 10, marginBottom: 8, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    foto: { width: 64, height: 64, borderRadius: 12, backgroundColor: '#fff' },
    semFoto: { alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panelSoft, borderWidth: 1, borderStyle: 'dashed', borderColor: heroPalette.primary },
    semFotoIcone: { fontSize: 26 },
    texto: { flex: 1 },
    nome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    detalhe: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
});
