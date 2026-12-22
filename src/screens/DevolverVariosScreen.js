// Devolução de vários itens de uma vez (2.8.2, 02/12/2026). Pedido do usuário (print da Devolução com as saídas do
// NILTON): "PRECISO QUE DÊ PARA SELECIONAR MAIS DE 1 ITEM POR VEZ PARA DEVOLUÇÃO".
// Vem da lista "Saíram hoje" (MovimentoScreen, seleção pelo toque longo ou por "Vários"). Cada item marcado vira uma
// linha com a quantidade (já preenchida com o que falta devolver) e quem devolve (quem retirou; quem não é
// administrador/gerente devolve em nome próprio, como na Devolver). Grava item por item pelas mesmas rotas da
// Devolver (ferramenta: /api/mobile/devolver; material: /api/mobile/devolver_material, na unidade do servidor).
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, Keyboard, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';

import TextInput from '../components/UpperTextInput';
import DoneModal from '../components/DoneModal';
import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { resolvePhotoUri } from '../components/StockCountPanel';
import FotoItem from '../components/FotoItem';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';
import { faltaNaQuantidade, parseQuantidade, quantidadeBase, quantidadeTexto, tipoSemServidor } from '../utils/devolucaoConta';
import { agruparSelecionadas, quantidadeInicial, somar, unidadeDoCampo } from '../utils/devolucaoVarios';
import { returnManyMessage } from '../utils/shareWhatsApp';
import { estadoDevolucao, linhaDevolucao, useAssistidaDevolucao } from '../services/assistidaDevolucao';

export default function DevolverVariosScreen({ navigation, route }) {
    const user = route.params?.user || null;
    const [linhas, setLinhas] = useState(() => agruparSelecionadas(route.params?.linhas).map((grupo) => ({
        ...grupo,
        tipo: null,
        quantidade: quantidadeInicial(grupo, null),
        quantidadeDireta: false,
    })));
    const [enviando, setEnviando] = useState(false);
    const [done, setDone] = useState(null);

    const podeEscolher = Boolean(user?.is_admin || user?.is_manager || String(user?.cargo || '').toLowerCase().includes('gerente'));
    const eu = useMemo(() => ({ matricula: String(user?.matricula || '').trim(), nome: String(user?.nome || user?.username || '').trim() }), [user]);

    useLayoutEffect(() => {
        navigation.setOptions({ title: linhas.length === 1 ? 'Devolver 1 item' : `Devolver ${linhas.length} itens` });
    }, [linhas.length, navigation]);

    // O tipo de cada item (ferramenta, unitário, fracionado e a unidade) vem do servidor, como na Devolver; sem
    // resposta, o palpite local pelo item da base do celular (só quantidade inteira).
    useEffect(() => {
        let ativo = true;
        (async () => {
            const tipos = await Promise.all(linhas.map(async (linha) => {
                const remoto = await ApiService.getTipoDevolucao(linha.codigo).catch(() => null);
                if (remoto?.tipo) return remoto;
                const item = await ApiService.buscarItemPorCodigo(linha.codigo).catch(() => null);
                return tipoSemServidor(item || { categoria: linha.ferramenta ? 'Ferramentas' : '', unidade: '' });
            }));
            if (!ativo) return;
            setLinhas((atuais) => atuais.map((linha, indice) => {
                const tipo = tipos[indice] || null;
                return { ...linha, tipo, quantidade: quantidadeInicial(linha, tipo) };
            }));
        })();
        return () => {
            ativo = false;
        };
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    const mudar = useCallback((chave, quantidade) => {
        InactivityService.recordActivity();
        setLinhas((atuais) => atuais.map((linha) => (linha.chave === chave ? { ...linha, quantidade } : linha)));
    }, []);

    const tirar = (chave) => {
        InactivityService.recordActivity();
        const restantes = linhas.filter((linha) => linha.chave !== chave);
        setLinhas(restantes);
        if (!restantes.length) navigation.goBack();
    };

    const carregandoTipos = linhas.some((linha) => !linha.tipo);
    const conta = (linha) => {
        const tipo = linha.tipo || tipoSemServidor(null);
        const valor = parseQuantidade(linha.quantidade, tipo.decimal).valor;
        const quantidadeDireta = Boolean(linha.quantidadeDireta && tipo.tipo === 'fracionado' && tipo.conteudo > 0);
        return { tipo, valor, falta: faltaNaQuantidade(tipo, valor), quantidadeDireta };
    };
    const devolvedor = (linha) => (podeEscolher && linha.matricula ? { matricula: linha.matricula, nome: linha.nome || linha.matricula } : eu);

    // 2.11.5: a devolução aparece ao vivo no painel do site, uma faixa por quem devolve (services/assistidaDevolucao.js).
    const noPainel = new Map();
    linhas.forEach((linha) => {
        const quem = devolvedor(linha);
        if (!quem.matricula) return;
        const { tipo, valor, falta, quantidadeDireta } = conta(linha);
        if (!noPainel.has(quem.matricula)) noPainel.set(quem.matricula, { ...quem, itens: [] });
        noPainel.get(quem.matricula).itens.push(linhaDevolucao({
            id: linha.chave,
            codigo: linha.codigo,
            descricao: linha.descricao,
            unidade: tipo.unidade,
            quantidade: linha.tipo && !falta ? quantidadeBase(tipo, valor, quantidadeDireta) : 0,
            foto_url: linha.foto_url,
        }));
    });
    const devolucaoNoPainel = useAssistidaDevolucao(estadoDevolucao([...noPainel.values()]));

    const enviar = async (lista) => {
        setEnviando(true);
        InactivityService.recordActivity();
        const feitos = [];
        const falhas = [];
        try {
            for (const linha of lista) {
                const { tipo, valor, quantidadeDireta } = conta(linha);
                const quem = devolvedor(linha);
                const payload = { codigo: linha.codigo, quantidade: quantidadeBase(tipo, valor, quantidadeDireta), matricula_devolvedor: quem.matricula };
                let resultado;
                try {
                    resultado = tipo.tipo === 'ferramenta'
                        ? await ApiService.registrarDevolucaoFerramenta(payload)
                        : await ApiService.devolverMaterial({ ...payload, unidade: tipo.unidade });
                } catch (erro) {
                    resultado = { success: false, message: erro?.message || 'falhou' };
                }
                if (resultado?.success) {
                    feitos.push({ linha, quem, texto: quantidadeTexto(tipo, valor, 'unidade', quantidadeDireta) });
                } else {
                    falhas.push(`${linha.descricao}: ${resultado?.message || 'falhou'}`);
                }
            }
        } finally {
            setEnviando(false);
        }
        const chavesFeitas = new Set(feitos.map((feito) => feito.linha.chave));
        setLinhas((atuais) => atuais.filter((linha) => !chavesFeitas.has(linha.chave)));
        if (falhas.length) {
            Alert.alert('Devolução', `${feitos.length} devolvido(s) e ${falhas.length} com falha.\n\n${falhas.slice(0, 4).join('\n')}`);
        }
        if (!feitos.length) return;
        if (!falhas.length) devolucaoNoPainel();

        const porPessoa = new Map();
        feitos.forEach(({ linha, quem, texto }) => {
            const nome = quem.nome || quem.matricula;
            if (!porPessoa.has(nome)) porPessoa.set(nome, []);
            porPessoa.get(nome).push({ codigo: linha.codigo, descricao: linha.descricao, quantidade: texto, ferramenta: linha.tipo?.tipo === 'ferramenta' });
        });
        const fotos = feitos.map(({ linha }) => resolvePhotoUri(linha)).filter(Boolean);
        setDone({
            title: feitos.length === 1 ? 'Devolução registrada' : `${feitos.length} devoluções registradas`,
            itemName: feitos.length === 1 ? feitos[0].linha.descricao : [...porPessoa.keys()].join(', '),
            summary: feitos.map(({ linha, texto }) => `${linha.descricao}: ${texto}`).join('\n'),
            photoUri: fotos[0] || null,
            photoUris: fotos,
            message: returnManyMessage({
                grupos: [...porPessoa.entries()].map(([devolvidoPor, items]) => ({ devolvidoPor, items })),
                registradoPor: user?.nome,
            }),
            onFinish: () => {
                setDone(null);
                if (!falhas.length) navigation.goBack();
            },
        });
    };

    const confirmar = () => {
        Keyboard.dismiss();
        if (carregandoTipos || enviando || !linhas.length) return;
        const faltando = linhas.filter((linha) => conta(linha).falta);
        if (faltando.length) {
            Alert.alert('Quantidade', faltando.map((linha) => `${linha.descricao}: ${conta(linha).falta.toLowerCase()}`).join('\n'));
            return;
        }
        const resumo = linhas.map((linha) => {
            const { tipo, valor, quantidadeDireta } = conta(linha);
            return `${quantidadeTexto(tipo, valor, 'unidade', quantidadeDireta)} · ${linha.descricao}`;
        }).join('\n');
        Alert.alert(linhas.length === 1 ? 'Devolver 1 item?' : `Devolver ${linhas.length} itens?`, resumo, [
            { text: 'Cancelar', style: 'cancel' },
            { text: 'Devolver', onPress: () => enviar(linhas) },
        ]);
    };

    return (
        <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
            <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
                {linhas.map((linha) => {
                    const foto = resolvePhotoUri(linha);
                    const quem = devolvedor(linha);
                    const { falta } = conta(linha);
                    return (
                        <View key={linha.chave} style={[styles.linha, linha.tipo && falta ? styles.linhaFalta : null]}>
                            <View style={styles.topo}>
                                <FotoItem uri={foto} style={styles.foto} icone={linha.ferramenta ? '🔧' : '📦'} />
                                <View style={styles.texto}>
                                    <Text style={styles.nome} numberOfLines={2}>{linha.descricao}</Text>
                                    <Text style={styles.quem} numberOfLines={1}>{quem.nome || quem.matricula}</Text>
                                </View>
                                <TouchableOpacity onPress={() => tirar(linha.chave)} style={styles.tirar} hitSlop={10} accessibilityLabel="Tirar da devolução">
                                    <Text style={styles.tirarTexto}>✕</Text>
                                </TouchableOpacity>
                            </View>
                            {linha.tipo?.tipo === 'fracionado' && linha.tipo.conteudo > 0 ? (
                                <>
                                    <Text style={styles.rotuloQtd}>Quantidade devolvida</Text>
                                    <View style={styles.modosQtd}>
                                        {[false, true].map((direta) => (
                                            <TouchableOpacity
                                                key={String(direta)}
                                                style={[styles.modoQtd, Boolean(linha.quantidadeDireta) === direta && styles.modoQtdAtivo]}
                                                onPress={() => {
                                                    InactivityService.recordActivity();
                                                    setLinhas((atuais) => atuais.map((atual) => (
                                                        atual.chave === linha.chave
                                                            ? { ...atual, quantidade: '', quantidadeDireta: direta }
                                                            : atual
                                                    )));
                                                }}
                                            >
                                                <Text style={[styles.modoQtdTexto, Boolean(linha.quantidadeDireta) === direta && styles.modoQtdTextoAtivo]}>
                                                    {direta ? `Informar em ${linha.tipo.unidade_curta}` : 'Frações da embalagem'}
                                                </Text>
                                            </TouchableOpacity>
                                        ))}
                                    </View>
                                </>
                            ) : null}
                            <View style={styles.qtdLinha}>
                                <TouchableOpacity style={styles.passo} onPress={() => mudar(linha.chave, somar(linha.quantidade, -1))} disabled={!linha.tipo}>
                                    <Text style={styles.passoTexto}>−</Text>
                                </TouchableOpacity>
                                <TextInput
                                    style={styles.qtd}
                                    value={linha.quantidade}
                                    onChangeText={(texto) => mudar(linha.chave, parseQuantidade(texto, Boolean(linha.tipo?.decimal)).texto)}
                                    keyboardType={linha.tipo?.decimal ? 'decimal-pad' : 'number-pad'}
                                    editable={Boolean(linha.tipo)}
                                    selectTextOnFocus
                                />
                                <TouchableOpacity style={styles.passo} onPress={() => mudar(linha.chave, somar(linha.quantidade, 1))} disabled={!linha.tipo}>
                                    <Text style={styles.passoTexto}>+</Text>
                                </TouchableOpacity>
                                {linha.tipo ? <Text style={styles.unidade}>{unidadeDoCampo(linha.tipo, linha.quantidadeDireta)}</Text> : <ActivityIndicator size="small" color={heroPalette.primary} />}
                                {linha.pendente > 0 && linha.tipo?.tipo !== 'fracionado' ? (
                                    <TouchableOpacity onPress={() => mudar(linha.chave, quantidadeInicial(linha, linha.tipo))} style={styles.tudo}>
                                        <Text style={styles.tudoTexto}>de {String(Number(linha.pendente.toFixed(3))).replace('.', ',')}</Text>
                                    </TouchableOpacity>
                                ) : null}
                            </View>
                        </View>
                    );
                })}
            </ScrollView>
            <View style={styles.rodape}>
                <TouchableOpacity
                    style={[styles.botao, (carregandoTipos || enviando || !linhas.length) && styles.botaoOff]}
                    onPress={confirmar}
                    disabled={carregandoTipos || enviando || !linhas.length}
                    activeOpacity={0.85}
                >
                    {enviando ? <ActivityIndicator color={heroPalette.bg} /> : (
                        <Text style={styles.botaoTexto}>{linhas.length === 1 ? 'Devolver 1 item' : `Devolver ${linhas.length} itens`}</Text>
                    )}
                </TouchableOpacity>
            </View>
            <DoneModal done={done} />
        </KeyboardAvoidingView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 110 },
    linha: { backgroundColor: heroPalette.panel, borderRadius: 14, padding: 12, marginBottom: 10, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    linhaFalta: { borderColor: '#f59e0b' },
    topo: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    foto: { width: 52, height: 52, borderRadius: 10, backgroundColor: '#fff' },
    semFoto: { alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.border },
    semFotoIcone: { fontSize: 24 },
    texto: { flex: 1 },
    nome: { color: heroPalette.text, fontSize: 15, fontWeight: '800' },
    quem: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    rotuloQtd: { color: heroPalette.text, fontSize: 13, fontWeight: '700', marginTop: 10 },
    modosQtd: { flexDirection: 'row', gap: 8, marginTop: 8 },
    modoQtd: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 8, paddingVertical: 8, borderRadius: 10, borderWidth: 1, borderColor: heroPalette.border },
    modoQtdAtivo: { backgroundColor: heroPalette.primary, borderColor: heroPalette.primary },
    modoQtdTexto: { color: heroPalette.textMuted, fontSize: 12, fontWeight: '700', textAlign: 'center' },
    modoQtdTextoAtivo: { color: heroPalette.bg },
    tirar: { paddingHorizontal: 6, paddingVertical: 4 },
    tirarTexto: { color: heroPalette.textMuted, fontSize: 18, fontWeight: '800' },
    qtdLinha: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 10 },
    passo: { width: 44, height: 44, borderRadius: 12, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.border },
    passoTexto: { color: heroPalette.text, fontSize: 22, fontWeight: '800' },
    qtd: { width: 86, height: 44, borderRadius: 12, backgroundColor: '#fff', color: '#0f172a', textAlign: 'center', fontSize: 18, fontWeight: '800' },
    unidade: { color: heroPalette.primary, fontSize: 15, fontWeight: '800' },
    tudo: { marginLeft: 'auto', paddingHorizontal: 10, paddingVertical: 6, borderRadius: 10, borderWidth: 1, borderColor: heroPalette.border },
    tudoTexto: { color: heroPalette.textMuted, fontSize: 13, fontWeight: '700' },
    rodape: { position: 'absolute', left: 0, right: 0, bottom: 0, padding: 16, backgroundColor: heroPalette.bg, borderTopWidth: 1, borderTopColor: heroPalette.border },
    botao: { height: 54, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.primaryStrong },
    botaoOff: { opacity: 0.5 },
    botaoTexto: { color: heroPalette.bg, fontSize: 17, fontWeight: '800' },
});
