// Foto de item (2.9.9, 09/12/2026). Pedido do usuário, com o print da Retirada mostrando quadrados brancos em PÁ DE
// PICO, PICARETA e BLOCO DE ESPUMA, enquanto NOBREAK e BALDE apareciam: "as fotos dos itens não estão aparecendo, e
// esses itens tem imagem".
// No servidor, as fotos existem, são WebP comuns e chegam inteiras pela rede local e pelo domínio (conferido em 09/12).
// A causa no celular não ficou provada. Por isso a foto não desiste mais na primeira falha:
// 1) o endereço de sempre (a base atual do app);
// 2) o mesmo endereço com ?r= (fura o cache do celular e o da Cloudflare, caso um deles tenha guardado resposta ruim);
// 3) o outro endereço do GALINT (domínio ↔ rede local).
// Enquanto carrega, ou se nada der certo, aparece 📦 (antes ficava o quadrado branco). A falha final vai ao servidor
// (/api/mobile/foto-falhou) com o endereço e o motivo, para a próxima investigação ter o dado.
import React, { useEffect, useMemo, useState } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';

import ApiService from '../services/api';
import { ENDERECO_PUBLICO, ENDERECO_REDE } from '../services/descobrirServidor';
import { heroPalette } from '../theme/heroTheme';

const avisadas = new Set(); // cada endereço que falhou vai ao servidor uma vez por abertura do app

const semBarra = (texto) => String(texto || '').replace(/\/+$/, '');

// Endereços a tentar, em ordem, sem repetir.
export function enderecosDaFoto(uri, base = ApiService.baseURL) {
    const primeiro = String(uri || '').trim();
    if (!primeiro) return [];
    if (!/^https?:\/\//i.test(primeiro)) return [primeiro]; // foto do próprio celular (file://, content://)
    const lista = [primeiro, `${primeiro}${primeiro.includes('?') ? '&' : '?'}r=${Date.now().toString(36)}`];
    const bases = [...new Set([semBarra(base), ENDERECO_PUBLICO, ENDERECO_REDE].filter(Boolean))];
    const daBase = bases.find((b) => primeiro.toLowerCase().startsWith(`${b.toLowerCase()}/`));
    if (daBase) {
        const caminho = primeiro.slice(daBase.length);
        bases.filter((b) => b !== daBase).forEach((outra) => lista.push(`${outra}${caminho}`));
    }
    return [...new Set(lista)];
}

function avisarServidor(uri, erro, tentativas) {
    if (!uri || avisadas.has(uri)) return;
    avisadas.add(uri);
    ApiService.fotoFalhou?.({ url: uri, erro: String(erro || '').slice(0, 300), tentativas, base: ApiService.baseURL })?.catch?.(() => {});
}

// uri: o endereço já montado (resolvePhotoUri) ou null. style: o tamanho e a borda de sempre.
// onFalhou: chamado quando nenhum endereço abriu (a tela pode trocar por "Pôr foto", como antes).
export default function FotoItem({ uri, style, resizeMode = 'cover', icone = '📦', onFalhou }) {
    const tentativas = useMemo(() => enderecosDaFoto(uri), [uri]);
    const [indice, setIndice] = useState(0);
    const [carregou, setCarregou] = useState(false);

    useEffect(() => {
        setIndice(0);
        setCarregou(false);
    }, [uri]);

    const atual = tentativas[indice] || null;
    const largura = Number(StyleSheet.flatten(style)?.width) || 44;
    const tamanhoIcone = Math.max(14, Math.min(40, Math.round(largura * 0.42)));

    const falhou = (evento) => {
        const motivo = evento?.nativeEvent?.error || 'sem motivo';
        if (indice + 1 < tentativas.length) {
            setIndice(indice + 1);
            return;
        }
        setIndice(tentativas.length); // acabou: fica o 📦
        avisarServidor(tentativas[0], motivo, tentativas.length);
        if (onFalhou) onFalhou(motivo);
    };

    return (
        <View style={[style, styles.caixa, carregou && styles.caixaCarregada]}>
            {!carregou ? <Text style={[styles.icone, { fontSize: tamanhoIcone }]}>{icone}</Text> : null}
            {atual ? (
                <Image
                    key={atual}
                    source={{ uri: atual }}
                    style={StyleSheet.absoluteFill}
                    resizeMode={resizeMode}
                    onLoad={() => setCarregou(true)}
                    onError={falhou}
                />
            ) : null}
        </View>
    );
}

const styles = StyleSheet.create({
    caixa: { overflow: 'hidden', alignItems: 'center', justifyContent: 'center', backgroundColor: heroPalette.panelAlt },
    caixaCarregada: { backgroundColor: '#fff' },
    icone: { opacity: 0.85 },
});
