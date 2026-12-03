// Ler NF pelo app (2.9.0, 02/12/2026). Pedido do usuário: "que a conferência do apk possa ler, identificar e cadastrar
// NF via chave de acesso. preciso disso bem estruturado e de uso simples e preciso. quero também que o apk possa pegar
// o pdf no android e enviar para LER NF e o LER NF já rode e confira e retorne os itens contidos na NF ... tem como
// usarmos o mesmo mecanismo dos app que transformam imagens em pdf e digitaliza-os". Sem certificado A1 (resposta dele):
// os itens vêm do PDF/foto lido pelo Ler NF do servidor, não da SEFAZ.
// Caminho: chave (conferência) → PDF (escolher, digitalizar ou compartilhado) → leitura → conferir → Cadastrar →
// itens novos no pré-cadastro → fotos (PreCadastrados). params: { chave, arquivo, leituraId }.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';

import TextInput from '../components/UpperTextInput';
import ApiService from '../services/api';
import InactivityService from '../services/inactivityService';
import { digitalizarDocumento, escolherDocumento } from '../services/documento';
import { heroPalette, heroSoftShadow } from '../theme/heroTheme';

const ESPERA_MS = 2500;
const brl = (valor) => (valor == null ? '' : Number(valor).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }));
const num = (valor) => (valor == null ? '' : String(Number(Number(valor).toFixed(4))).replace('.', ','));
const lerNumero = (texto) => {
    const bruto = String(texto ?? '').trim();
    const limpo = bruto.includes(',') ? bruto.replace(/\./g, '').replace(',', '.') : bruto;
    const valor = Number(limpo);
    return limpo && Number.isFinite(valor) ? valor : null;
};
const dataBr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '');
const dataIso = (br) => {
    const m = String(br || '').match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
    return m ? `${m[3]}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}` : null;
};

export default function LerNFScreen({ navigation, route }) {
    const chaveLida = route.params?.chave || null;
    const [chave, setChave] = useState(chaveLida ? { carregando: true } : null);
    const [etapa, setEtapa] = useState('inicio'); // inicio | enviando | lendo | conferir | feito | parado
    const [leitura, setLeitura] = useState(null);
    const [mensagem, setMensagem] = useState('');
    const [linhas, setLinhas] = useState([]);
    const [emissao, setEmissao] = useState('');
    const [aberta, setAberta] = useState(null); // n da linha com o destino aberto
    const [feito, setFeito] = useState(null);
    const [gravando, setGravando] = useState(false);
    const leituraId = useRef(route.params?.leituraId || null);
    const ativo = useRef(true);

    useEffect(() => () => { ativo.current = false; }, []);

    const acompanhar = useCallback(async (id) => {
        leituraId.current = id;
        setEtapa('lendo');
        while (ativo.current && leituraId.current === id) {
            const resposta = await ApiService.nfLeitura(id);
            if (!ativo.current || leituraId.current !== id) return;
            if (!resposta?.success) {
                setMensagem(resposta?.message || 'Sem resposta do servidor.');
                setEtapa('parado');
                return;
            }
            const dados = resposta.data;
            setLeitura(dados);
            if (dados.status === 'lida') {
                setLinhas((dados.itens || []).map((item) => ({
                    ...item,
                    incluir: !item.lancado,
                    qtd: num(item.quantidade),
                    unitario: num(item.valor_unitario),
                })));
                setEmissao(dataBr(dados.cabecalho?.data_emissao));
                setEtapa('conferir');
                return;
            }
            if (dados.status !== 'lendo') {
                setMensagem(dados.mensagem || (dados.status === 'lancada' ? 'Esta NF já foi lançada.' : 'Não deu para ler o arquivo.'));
                setEtapa('parado');
                return;
            }
            await new Promise((pronto) => setTimeout(pronto, ESPERA_MS));
        }
    }, []);

    const enviar = useCallback(async (arquivo) => {
        if (!arquivo?.uri) return;
        InactivityService.recordActivity();
        setEtapa('enviando');
        setMensagem('');
        const resposta = await ApiService.nfEnviar(arquivo);
        if (!ativo.current) return;
        const ids = resposta?.data?.leituras || [];
        if (!resposta?.success || !ids.length) {
            setMensagem(resposta?.message || 'Não deu para enviar o arquivo.');
            setEtapa('parado');
            return;
        }
        if (ids.length > 1) Alert.alert('Ler NF', `O PDF tem ${ids.length} NFs: abrindo a primeira. As outras ficam no Ler NF do site.`);
        acompanhar(ids[0]);
    }, [acompanhar]);

    // Chave lida na conferência: quem emitiu, se já consta e se o Ler NF já tem a leitura dela.
    useEffect(() => {
        if (!chaveLida) return;
        (async () => {
            const resposta = await ApiService.nfChave(chaveLida);
            if (!ativo.current) return;
            if (!resposta?.success) {
                setChave({ erro: resposta?.message || 'Não deu para conferir a chave.' });
                return;
            }
            setChave(resposta.data);
            if (resposta.data?.leitura?.id && !route.params?.arquivo) acompanhar(resposta.data.leitura.id);
        })();
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    // Arquivo compartilhado para o GALINT ou leitura já existente: começa sozinho.
    useEffect(() => {
        if (route.params?.arquivo) enviar(route.params.arquivo);
        else if (route.params?.leituraId) acompanhar(route.params.leituraId);
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    const pegar = useCallback(async (modo) => {
        try {
            const arquivo = modo === 'digitalizar' ? await digitalizarDocumento() : await escolherDocumento();
            if (arquivo) enviar(arquivo);
        } catch (erro) {
            Alert.alert('Ler NF', erro?.message || 'Não deu para abrir.');
        }
    }, [enviar]);

    // 2.9.3: o atalho "Digitalizar NF" do menu circular abre o scanner direto.
    useEffect(() => {
        if (route.params?.acao === 'digitalizar' && !route.params?.arquivo && !route.params?.leituraId && !chaveLida) pegar('digitalizar');
    }, []); // eslint-disable-line react-hooks/exhaustive-deps

    const mudar = (n, campo, valor) => setLinhas((atuais) => atuais.map((linha) => (linha.n === n ? { ...linha, [campo]: valor } : linha)));

    const marcadas = linhas.filter((linha) => linha.incluir && !linha.lancado);
    const novos = marcadas.filter((linha) => linha.acao === 'novo').length;

    const cadastrar = () => {
        if (!marcadas.length) {
            Alert.alert('Ler NF', 'Marque ao menos um item.');
            return;
        }
        const semQtd = marcadas.find((linha) => !(lerNumero(linha.qtd) > 0));
        if (semQtd) {
            Alert.alert('Quantidade', `Item ${semQtd.n}: informe a quantidade.`);
            return;
        }
        if (!dataIso(emissao)) {
            Alert.alert('Emissão', 'Informe a data de emissão (DD/MM/AAAA).');
            return;
        }
        const resumo = `${marcadas.length} ${marcadas.length === 1 ? 'item' : 'itens'}${novos ? ` · ${novos} no pré-cadastro` : ''}`;
        Alert.alert(`NF ${leitura?.cabecalho?.numero || ''}`, resumo, [
            { text: 'Cancelar', style: 'cancel' },
            { text: 'Cadastrar', onPress: gravar },
        ]);
    };

    const gravar = async () => {
        setGravando(true);
        InactivityService.recordActivity();
        const resposta = await ApiService.nfLancar(leituraId.current, {
            data_emissao: dataIso(emissao),
            linhas: linhas.map((linha) => ({
                n: linha.n,
                incluir: Boolean(linha.incluir && !linha.lancado),
                acao: linha.acao,
                quantidade: lerNumero(linha.qtd),
                valor_unitario: lerNumero(linha.unitario),
            })),
        });
        setGravando(false);
        if (!resposta?.success) {
            Alert.alert('Ler NF', resposta?.message || 'Não deu para cadastrar.');
            return;
        }
        setFeito(resposta.data);
        setEtapa('feito');
    };

    const descartar = () => {
        Alert.alert('Descartar leitura?', null, [
            { text: 'Cancelar', style: 'cancel' },
            {
                text: 'Descartar',
                style: 'destructive',
                onPress: async () => {
                    await ApiService.nfDescartar(leituraId.current);
                    navigation.goBack();
                },
            },
        ]);
    };

    const cab = leitura?.cabecalho || {};
    const chaveDiferente = chaveLida && cab.chave && cab.chave !== chaveLida;

    return (
        <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
            <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
                {chave ? (
                    <View style={styles.cartao}>
                        {chave.carregando ? <ActivityIndicator color={heroPalette.primary} /> : chave.erro ? (
                            <Text style={styles.erro}>{chave.erro}</Text>
                        ) : (
                            <>
                                <Text style={styles.forn} numberOfLines={2}>{chave.fornecedor || chave.cnpj}</Text>
                                <Text style={styles.linhaInfo}>{`${chave.modelo === '65' ? 'NFC-e' : 'NF'} ${chave.numero} · série ${chave.serie} · ${String(chave.ano_mes || '').split('-').reverse().join('/')}`}</Text>
                                {chave.fornecedor ? <Text style={styles.linhaSuave}>{chave.cnpj}</Text> : null}
                                {chave.ja_consta ? (
                                    <Text style={styles.alerta}>{`Já consta: ${chave.ja_consta.tipo} ${chave.ja_consta.numero}${chave.ja_consta.data ? ` · ${dataBr(chave.ja_consta.data)}` : ''}`}</Text>
                                ) : null}
                            </>
                        )}
                    </View>
                ) : null}

                {etapa === 'inicio' && !(chave?.ja_consta?.tem_arquivo) ? (
                    <>
                        <TouchableOpacity style={[styles.acao, styles.acaoPrincipal]} onPress={() => pegar('digitalizar')} activeOpacity={0.85}>
                            <Text style={styles.acaoIcone}>📷</Text>
                            <Text style={[styles.acaoTexto, styles.acaoTextoPrincipal]}>Digitalizar a NF</Text>
                        </TouchableOpacity>
                        <TouchableOpacity style={styles.acao} onPress={() => pegar('escolher')} activeOpacity={0.85}>
                            <Text style={styles.acaoIcone}>📄</Text>
                            <Text style={styles.acaoTexto}>Escolher PDF ou foto</Text>
                        </TouchableOpacity>
                    </>
                ) : null}

                {etapa === 'enviando' || etapa === 'lendo' ? (
                    <View style={styles.espera}>
                        <ActivityIndicator size="large" color={heroPalette.primary} />
                        <Text style={styles.esperaTexto}>{etapa === 'enviando' ? 'Enviando…' : `Lendo a NF…${leitura?.fila > 1 ? ` (${leitura.fila}º na fila)` : ''}`}</Text>
                    </View>
                ) : null}

                {etapa === 'parado' ? (
                    <View style={styles.cartao}>
                        <Text style={styles.erro}>{mensagem}</Text>
                        <View style={styles.linhaBotoes}>
                            {leitura?.status === 'erro' ? (
                                <TouchableOpacity style={styles.botaoSec} onPress={descartar}><Text style={styles.botaoSecTexto}>Descartar</Text></TouchableOpacity>
                            ) : null}
                            <TouchableOpacity style={styles.botaoSec} onPress={() => { setEtapa('inicio'); setMensagem(''); setLeitura(null); }}>
                                <Text style={styles.botaoSecTexto}>Outro arquivo</Text>
                            </TouchableOpacity>
                        </View>
                    </View>
                ) : null}

                {etapa === 'conferir' ? (
                    <>
                        <View style={styles.cartao}>
                            <Text style={styles.forn} numberOfLines={2}>{cab.emitente || cab.cnpj || 'Fornecedor'}</Text>
                            <Text style={styles.linhaInfo}>{`NF ${cab.numero || '—'}${cab.serie ? ` · série ${cab.serie}` : ''}${cab.valor_total ? ` · ${brl(cab.valor_total)}` : ''}`}</Text>
                            {cab.chave ? <Text style={styles.chave} selectable>{cab.chave}</Text> : <Text style={styles.alerta}>Chave não encontrada no arquivo</Text>}
                            {chaveDiferente ? <Text style={styles.alerta}>A chave do arquivo é diferente da chave lida</Text> : null}
                            <View style={styles.campoLinha}>
                                <Text style={styles.rotulo}>Emissão</Text>
                                <TextInput style={styles.campoData} value={emissao} onChangeText={setEmissao} placeholder="DD/MM/AAAA" placeholderTextColor="#94a3b8" keyboardType="numbers-and-punctuation" />
                            </View>
                        </View>

                        {linhas.map((linha) => {
                            const destino = linha.acao === 'novo' ? null : linha.sugestoes.find((s) => s.codigo === linha.acao);
                            return (
                                <View key={linha.n} style={[styles.item, !linha.incluir && styles.itemFora]}>
                                    <TouchableOpacity style={styles.itemTopo} onPress={() => !linha.lancado && mudar(linha.n, 'incluir', !linha.incluir)} activeOpacity={0.8}>
                                        <View style={[styles.caixa, linha.incluir && styles.caixaMarcada]}>
                                            {linha.incluir ? <Text style={styles.caixaVisto}>✓</Text> : null}
                                        </View>
                                        <Text style={styles.itemNome} numberOfLines={3}>{linha.descricao}</Text>
                                    </TouchableOpacity>
                                    {linha.lancado ? <Text style={styles.linhaSuave}>Já lançado</Text> : (
                                        <>
                                            <View style={styles.valores}>
                                                <TextInput style={styles.campoQtd} value={linha.qtd} onChangeText={(texto) => mudar(linha.n, 'qtd', texto)} keyboardType="decimal-pad" selectTextOnFocus />
                                                <Text style={styles.unidade}>{linha.unidade}</Text>
                                                <Text style={styles.vezes}>×</Text>
                                                <TextInput style={styles.campoValor} value={linha.unitario} onChangeText={(texto) => mudar(linha.n, 'unitario', texto)} keyboardType="decimal-pad" selectTextOnFocus />
                                            </View>
                                            <TouchableOpacity style={[styles.destino, destino ? styles.destinoItem : styles.destinoNovo]} onPress={() => setAberta(aberta === linha.n ? null : linha.n)} activeOpacity={0.85}>
                                                <Text style={styles.destinoTexto} numberOfLines={2}>{destino ? `→ ${destino.descricao}` : '＋ Novo (pré-cadastro)'}</Text>
                                            </TouchableOpacity>
                                            {aberta === linha.n ? (
                                                <View style={styles.opcoes}>
                                                    {linha.sugestoes.map((s) => (
                                                        <TouchableOpacity key={s.codigo} style={styles.opcao} onPress={() => { mudar(linha.n, 'acao', s.codigo); setAberta(null); }}>
                                                            <Text style={[styles.opcaoTexto, linha.acao === s.codigo && styles.opcaoAtiva]} numberOfLines={2}>{`→ ${s.descricao}`}</Text>
                                                            <Text style={styles.linhaSuave}>{[s.marca, s.codigo].filter(Boolean).join(' · ')}</Text>
                                                        </TouchableOpacity>
                                                    ))}
                                                    <TouchableOpacity style={styles.opcao} onPress={() => { mudar(linha.n, 'acao', 'novo'); setAberta(null); }}>
                                                        <Text style={[styles.opcaoTexto, linha.acao === 'novo' && styles.opcaoAtiva]}>＋ Novo (pré-cadastro)</Text>
                                                    </TouchableOpacity>
                                                </View>
                                            ) : null}
                                        </>
                                    )}
                                </View>
                            );
                        })}
                        <TouchableOpacity onPress={descartar} style={styles.descartar}><Text style={styles.descartarTexto}>Descartar leitura</Text></TouchableOpacity>
                    </>
                ) : null}

                {etapa === 'feito' && feito ? (
                    <View style={styles.cartao}>
                        <Text style={styles.forn}>{`NF ${feito.numero} cadastrada`}</Text>
                        {feito.novos.length ? <Text style={styles.linhaInfo}>{`${feito.novos.length} no pré-cadastro`}</Text> : null}
                        {feito.existentes.length ? <Text style={styles.linhaInfo}>{`${feito.existentes.length} com entrada no estoque`}</Text> : null}
                        {feito.documentados.length ? <Text style={styles.linhaInfo}>{`${feito.documentados.length} já no estoque (documentados)`}</Text> : null}
                        {feito.avisos.map((aviso) => <Text key={aviso} style={styles.alerta}>{aviso}</Text>)}
                        {feito.novos.length ? (
                            <TouchableOpacity style={[styles.acao, styles.acaoPrincipal, styles.acaoNoCartao]} onPress={() => navigation.replace('PreCadastrados', { codigos: feito.novos })} activeOpacity={0.85}>
                                <Text style={styles.acaoIcone}>📷</Text>
                                <Text style={[styles.acaoTexto, styles.acaoTextoPrincipal]}>Fotos dos novos</Text>
                            </TouchableOpacity>
                        ) : null}
                        <TouchableOpacity style={styles.botaoSec} onPress={() => navigation.goBack()}><Text style={styles.botaoSecTexto}>Concluir</Text></TouchableOpacity>
                    </View>
                ) : null}
            </ScrollView>

            {etapa === 'conferir' ? (
                <View style={styles.rodape}>
                    <TouchableOpacity style={[styles.botao, (gravando || !marcadas.length) && styles.botaoOff]} onPress={cadastrar} disabled={gravando || !marcadas.length} activeOpacity={0.85}>
                        {gravando ? <ActivityIndicator color={heroPalette.bg} /> : (
                            <Text style={styles.botaoTexto}>{`Cadastrar ${marcadas.length} ${marcadas.length === 1 ? 'item' : 'itens'}`}</Text>
                        )}
                    </TouchableOpacity>
                </View>
            ) : null}
        </KeyboardAvoidingView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: heroPalette.bg },
    content: { padding: 16, paddingBottom: 120 },
    cartao: { backgroundColor: heroPalette.panel, borderRadius: 16, padding: 14, marginBottom: 12, borderWidth: 1, borderColor: heroPalette.border, ...heroSoftShadow },
    forn: { color: heroPalette.text, fontSize: 17, fontWeight: '800' },
    linhaInfo: { color: heroPalette.textSoft, fontSize: 14, fontWeight: '700', marginTop: 4 },
    linhaSuave: { color: heroPalette.textMuted, fontSize: 12, marginTop: 2 },
    chave: { color: heroPalette.primary, fontSize: 12, marginTop: 6, fontFamily: Platform.OS === 'android' ? 'monospace' : 'Courier' },
    alerta: { color: heroPalette.warning, fontSize: 13, fontWeight: '800', marginTop: 6 },
    erro: { color: heroPalette.danger, fontSize: 14, fontWeight: '700' },
    acao: { flexDirection: 'row', alignItems: 'center', gap: 14, backgroundColor: heroPalette.panel, borderRadius: 18, padding: 16, borderWidth: 1, borderColor: heroPalette.border, marginBottom: 12, ...heroSoftShadow },
    acaoPrincipal: { backgroundColor: heroPalette.primaryStrong, borderColor: heroPalette.primaryStrong },
    acaoNoCartao: { marginTop: 12, marginBottom: 8 },
    acaoIcone: { fontSize: 26 },
    acaoTexto: { color: heroPalette.text, fontSize: 17, fontWeight: '800' },
    acaoTextoPrincipal: { color: heroPalette.bg },
    espera: { alignItems: 'center', paddingVertical: 40, gap: 14 },
    esperaTexto: { color: heroPalette.textSoft, fontSize: 16, fontWeight: '800' },
    linhaBotoes: { flexDirection: 'row', gap: 10, marginTop: 12 },
    botaoSec: { paddingHorizontal: 16, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: heroPalette.border, alignItems: 'center', marginTop: 4 },
    botaoSecTexto: { color: heroPalette.textSoft, fontSize: 15, fontWeight: '800' },
    campoLinha: { flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 10 },
    rotulo: { color: heroPalette.textMuted, fontSize: 13, fontWeight: '700' },
    campoData: { flex: 1, height: 42, borderRadius: 10, backgroundColor: '#fff', color: '#0f172a', paddingHorizontal: 12, fontSize: 16, fontWeight: '700' },
    item: { backgroundColor: heroPalette.panel, borderRadius: 14, padding: 12, marginBottom: 10, borderWidth: 1, borderColor: heroPalette.border },
    itemFora: { opacity: 0.5 },
    itemTopo: { flexDirection: 'row', alignItems: 'center', gap: 10 },
    itemNome: { flex: 1, color: heroPalette.text, fontSize: 14, fontWeight: '800' },
    caixa: { width: 26, height: 26, borderRadius: 7, borderWidth: 2, borderColor: heroPalette.border, alignItems: 'center', justifyContent: 'center' },
    caixaMarcada: { backgroundColor: heroPalette.primary, borderColor: heroPalette.primary },
    caixaVisto: { color: heroPalette.bg, fontSize: 15, fontWeight: '900' },
    valores: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 10 },
    campoQtd: { width: 84, height: 42, borderRadius: 10, backgroundColor: '#fff', color: '#0f172a', textAlign: 'center', fontSize: 16, fontWeight: '800' },
    unidade: { color: heroPalette.primary, fontSize: 14, fontWeight: '800' },
    vezes: { color: heroPalette.textMuted, fontSize: 16 },
    campoValor: { flex: 1, height: 42, borderRadius: 10, backgroundColor: '#fff', color: '#0f172a', textAlign: 'right', paddingHorizontal: 10, fontSize: 16, fontWeight: '800' },
    destino: { marginTop: 10, paddingHorizontal: 12, paddingVertical: 9, borderRadius: 10, borderWidth: 1 },
    destinoItem: { borderColor: heroPalette.success },
    destinoNovo: { borderColor: heroPalette.warning, borderStyle: 'dashed' },
    destinoTexto: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '800' },
    opcoes: { marginTop: 6, borderRadius: 10, borderWidth: 1, borderColor: heroPalette.border, overflow: 'hidden' },
    opcao: { paddingHorizontal: 12, paddingVertical: 9, borderBottomWidth: 1, borderBottomColor: heroPalette.border },
    opcaoTexto: { color: heroPalette.textSoft, fontSize: 13, fontWeight: '700' },
    opcaoAtiva: { color: heroPalette.primary, fontWeight: '900' },
    descartar: { alignSelf: 'center', paddingVertical: 12 },
    descartarTexto: { color: heroPalette.danger, fontSize: 14, fontWeight: '800' },
    rodape: { position: 'absolute', left: 0, right: 0, bottom: 0, padding: 16, backgroundColor: heroPalette.bg, borderTopWidth: 1, borderTopColor: heroPalette.border },
    botao: { height: 54, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.primaryStrong },
    botaoOff: { opacity: 0.5 },
    botaoTexto: { color: heroPalette.bg, fontSize: 17, fontWeight: '800' },
});
