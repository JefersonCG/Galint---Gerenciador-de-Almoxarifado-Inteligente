// Avisos. 2.8.0 (pedido do usuário em 01/12/2026): "o card da saída, da retirada, da devolução tem que ter um
// ícone de compartilhar, porque caso alguém não consiga ver ou fique muito tempo sem verificar, eu vou lá, coloco
// a data, pesquiso o dia e a hora da saída de tal material e recompartilho no WhatsApp". Por isso:
// - botão Compartilhar em todo aviso de saída, retirada (inclusive custódia permanente) e devolução: o servidor
//   monta o conteúdo dos registros (/notifications/inbox/<id>/compartilhar), com a data e a hora do movimento;
// - barra de data: escolhe o dia (◀ ▶ para o dia anterior/seguinte) e a busca acha o material ou o colaborador.
import React, { useCallback, useMemo, useState } from 'react';
import { useFocusEffect } from '@react-navigation/native';
import {
    ActivityIndicator,
    Alert,
    FlatList,
    ImageBackground,
    Platform,
    RefreshControl,
    StyleSheet,
    Text,
    TextInput,
    TouchableOpacity,
    View,
} from 'react-native';
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker';

import ApiService from '../services/api';
import { emitNotifyInboxChanged, subscribeNotifyInboxChanged } from '../services/notifyEvents';
import { avisoMessage, shareOnWhatsApp } from '../utils/shareWhatsApp';

const SHAREABLE_KINDS = ['withdrawal', 'withdrawal_batch', 'permanent_custody'];

// Saída, retirada ou devolução: os avisos que podem ser compartilhados de novo.
function isShareable(item) {
    const payload = item?.payload || {};
    const kind = String(payload.kind || '').toLowerCase();
    if (SHAREABLE_KINDS.includes(kind)) return true;
    if (kind === 'inventory_event') {
        const tipo = String(payload.tipo || payload?.visual?.movement?.tipo || '').toLowerCase();
        return tipo.includes('devolucao');
    }
    return false;
}

function absoluteUrl(raw) {
    const value = String(raw || '').trim();
    if (!value) return null;
    const base = ApiService.baseURL || '';
    if (/^https?:\/\//i.test(value)) return value;
    if (!base) return null;
    if (value.startsWith('/')) return `${base}${value}`;
    return `${base}/static/${value.replace(/^\/+/, '')}`;
}

const dois = (numero) => String(numero).padStart(2, '0');
const isoDate = (date) => `${date.getFullYear()}-${dois(date.getMonth() + 1)}-${dois(date.getDate())}`;
const fromIso = (iso) => {
    const [ano, mes, dia] = String(iso || '').split('-').map(Number);
    return ano ? new Date(ano, mes - 1, dia) : new Date();
};
const dateLabel = (iso) => {
    const date = fromIso(iso);
    return `${dois(date.getDate())}/${dois(date.getMonth() + 1)}/${date.getFullYear()}`;
};
const shiftDay = (iso, dias) => {
    const date = fromIso(iso);
    date.setDate(date.getDate() + dias);
    return isoDate(date);
};

function normalize(value) {
    return String(value || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}

// Texto em que a busca procura: título, corpo, item, colaborador, local, quem retirou e quem devolveu.
function searchableText(item) {
    const visual = resolveVisualPayload(item);
    const gallery = Array.isArray(visual?.gallery) ? visual.gallery.map((entry) => entry?.descricao).join(' ') : '';
    return normalize([
        item?.title, item?.body, visual?.item?.descricao, visual?.item?.codigo, visual?.actor?.nome, visual?.actor?.matricula,
        visual?.context?.local_servico, visual?.context?.retirado_por, visual?.context?.devolvido_por, gallery,
    ].filter(Boolean).join(' '));
}

function resolveVisualPayload(item) {
    const payload = item?.payload || {};
    if (payload && typeof payload === 'object' && payload.visual && typeof payload.visual === 'object') {
        return payload.visual;
    }
    return payload && typeof payload === 'object' ? payload : {};
}

function resolvePhotoUrl(item) {
    const visual = resolveVisualPayload(item);
    const visualItem = visual?.item || {};
    const media = item?.payload?.media || {};
    const rawPhotoUrl = media?.url || visualItem?.foto_url || visualItem?.foto_path || null;
    if (!rawPhotoUrl) return null;

    const configuredBaseURL = ApiService.baseURL || '';
    if (/^https?:\/\//i.test(rawPhotoUrl)) {
        try {
            const candidate = new URL(rawPhotoUrl);
            if (configuredBaseURL) {
                const base = new URL(configuredBaseURL);
                if (['127.0.0.1', 'localhost', '0.0.0.0'].includes(candidate.hostname)) {
                    candidate.protocol = base.protocol;
                    candidate.hostname = base.hostname;
                    candidate.port = base.port;
                    return candidate.toString();
                }
            }
        } catch (error) {
            return rawPhotoUrl;
        }
        return rawPhotoUrl;
    }

    if (!configuredBaseURL) return null;
    if (String(rawPhotoUrl).startsWith('/static/')) return `${configuredBaseURL}${rawPhotoUrl}`;
    if (String(rawPhotoUrl).startsWith('static/')) return `${configuredBaseURL}/${rawPhotoUrl}`;
    return `${configuredBaseURL}/static/${String(rawPhotoUrl).replace(/^\/+/, '')}`;
}

function resolveGalleryPhotos(item) {
    const visual = resolveVisualPayload(item);
    const gallery = Array.isArray(visual?.gallery) ? visual.gallery : [];
    const configuredBaseURL = ApiService.baseURL || '';
    return gallery
        .map((entry, index) => {
            const rawPhotoUrl = entry?.foto_url || entry?.foto_path || null;
            if (!rawPhotoUrl) return null;

            let uri = String(rawPhotoUrl);
            if (!/^https?:\/\//i.test(uri)) {
                if (!configuredBaseURL) return null;
                if (uri.startsWith('/static/')) uri = `${configuredBaseURL}${uri}`;
                else if (uri.startsWith('static/')) uri = `${configuredBaseURL}/${uri}`;
                else uri = `${configuredBaseURL}/static/${uri.replace(/^\/+/, '')}`;
            }

            return {
                key: `${entry?.codigo || 'gallery'}-${index}`,
                uri,
                descricao: entry?.descricao || 'Item',
            };
        })
        .filter(Boolean)
        .slice(0, 4);
}

// Mesma limpeza do servidor (operation_visual_payload.human_observation), para os avisos que já
// estavam guardados: "UNIDADE=UNIDADE;QTD_ORIGINAL=1" some e o texto de auditoria da conferência
// vira "Conferência física: 5 → 4" (pedido do usuário em 21/11/2026).
function cleanObservation(value) {
    const raw = String(value || '').trim();
    if (!raw) return null;
    const adjustment = raw.match(/^\s*Ajuste administrativo de saldo \[([^\]]*)\]:\s*exibido\s+(-?[\d.,]+)\s*->\s*(-?[\d.,]+)/i);
    if (adjustment) {
        const label = /contagem f/i.test(adjustment[1]) ? 'Conferência física' : 'Ajuste de saldo';
        return `${label}: ${adjustment[2].replace('.', ',')} → ${adjustment[3].replace('.', ',')}`;
    }
    const kept = raw.split(';').map((part) => part.trim()).filter((part) => part && !/^[A-Z][A-Z0-9_]{2,}\s*=/.test(part));
    return kept.length ? kept.join('; ') : null;
}

const CATEGORY_LABELS = {
    withdrawal: 'Saída',
    inventory: 'Estoque',
    stock: 'Entrada',
    item: 'Cadastro',
    tool: 'Ferramenta',
    tools: 'Ferramenta',
    general: 'Aviso',
};

function formatDate(value) {
    if (!value) return '-';
    try {
        return new Date(value).toLocaleString('pt-BR');
    } catch (error) {
        return value;
    }
}

function NotificationCard({ item, onMarkRead, onShare, sharing }) {
    const visual = resolveVisualPayload(item);
    const visualItem = visual?.item || {};
    const movement = visual?.movement || {};
    const actor = visual?.actor || {};
    const context = visual?.context || {};
    const categoryKey = String(item?.category || 'general').trim().toLowerCase();
    const categoryLabel = CATEGORY_LABELS[categoryKey] || categoryKey.replace(/_/g, ' ');
    const observacao = cleanObservation(context?.observacao);
    const photoUrl = resolvePhotoUrl(item);
    const isUnread = item?.status === 'unread';
    const [photoFailed, setPhotoFailed] = useState(false);
    const showPhoto = Boolean(photoUrl) && !photoFailed;
    const galleryPhotos = resolveGalleryPhotos(item);
    const hasVisualDetails = Boolean(
        visualItem?.descricao ||
        movement?.quantidade_display ||
        actor?.nome ||
        actor?.matricula ||
        context?.local_servico ||
        observacao ||
        context?.retirado_por ||
        context?.devolvido_por
    );

    return (
        <TouchableOpacity
            activeOpacity={0.9}
            style={[styles.card, isUnread && styles.cardUnread]}
            onPress={() => isUnread && onMarkRead(item)}
        >
            <View style={styles.cardHeader}>
                <View style={styles.badgeWrap}>
                    <Text style={styles.badge}>{categoryLabel}</Text>
                    {isUnread ? <Text style={styles.unreadDot}>Novo</Text> : null}
                </View>
                <Text style={styles.dateText}>{formatDate(item?.created_at)}</Text>
            </View>

            <Text style={styles.title}>{item?.title || 'Notificação'}</Text>
            <Text style={styles.body}>{item?.body || ''}</Text>

            {showPhoto ? (
                <ImageBackground
                    source={{ uri: photoUrl }}
                    style={styles.photo}
                    imageStyle={styles.photoImage}
                    resizeMode="cover"
                    onError={() => setPhotoFailed(true)}
                >
                    <View style={styles.photoOverlay}>
                        <Text style={styles.photoBadge}>{visual?.kind_label || 'Operação'}</Text>
                        <Text style={styles.photoTitle} numberOfLines={2}>
                            {visualItem?.descricao || item?.title || 'Movimento operacional'}
                        </Text>
                        {movement?.quantidade_display ? (
                            <Text style={styles.photoMeta}>{movement.quantidade_display}</Text>
                        ) : null}
                    </View>
                </ImageBackground>
            ) : null}

            {galleryPhotos.length > 1 ? (
                <View style={styles.galleryRow}>
                    {galleryPhotos.map((photo) => (
                        <ImageBackground
                            key={photo.key}
                            source={{ uri: photo.uri }}
                            style={styles.galleryThumb}
                            imageStyle={styles.galleryThumbImage}
                        />
                    ))}
                </View>
            ) : null}

            {hasVisualDetails ? (
                <View style={styles.visualPanel}>
                    <Text style={styles.visualTitle}>{visual?.kind_label || 'Operação'}</Text>
                    {visualItem?.descricao ? <Text style={styles.visualLine}>Item: {visualItem.descricao}</Text> : null}
                    {movement?.quantidade_display ? <Text style={styles.visualLine}>Quantidade: {movement.quantidade_display}</Text> : null}
                    {actor?.nome || actor?.matricula ? (
                        <Text style={styles.visualLine}>Colaborador: {actor.nome || actor.matricula}</Text>
                    ) : null}
                    {context?.retirado_por ? <Text style={styles.visualLine}>Retirado por: {context.retirado_por}</Text> : null}
                    {context?.devolvido_por ? <Text style={styles.visualLine}>Devolvido por: {context.devolvido_por}</Text> : null}
                    {context?.local_servico ? <Text style={styles.visualLine}>Local: {context.local_servico}</Text> : null}
                    {observacao ? <Text style={styles.visualLine}>Obs.: {observacao}</Text> : null}
                </View>
            ) : null}

            {isShareable(item) ? (
                <View style={styles.shareRow}>
                    <TouchableOpacity
                        style={[styles.shareButton, sharing && styles.shareButtonBusy]}
                        onPress={() => onShare(item)}
                        disabled={sharing}
                        accessibilityRole="button"
                        accessibilityLabel="Compartilhar no WhatsApp"
                    >
                        {sharing ? <ActivityIndicator size="small" color="#ffffff" /> : <Text style={styles.shareIcon}>⤴</Text>}
                        <Text style={styles.shareText}>Compartilhar</Text>
                    </TouchableOpacity>
                </View>
            ) : null}
        </TouchableOpacity>
    );
}

export default function NotificationsScreen() {
    const [items, setItems] = useState([]);
    const [unreadCount, setUnreadCount] = useState(0);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState('');
    // 2.8.0: dia escolhido ('AAAA-MM-DD'; vazio = os mais recentes), busca e o aviso sendo compartilhado.
    const [dia, setDia] = useState('');
    const [busca, setBusca] = useState('');
    const [sharingId, setSharingId] = useState(null);
    const [iosPicker, setIosPicker] = useState(false);

    const loadInbox = useCallback(async ({ refresh = false, silent = false } = {}) => {
        if (refresh) setRefreshing(true);
        else if (!silent) setLoading(true);

        const result = dia ? await ApiService.getNotifyInbox(1, 100, dia) : await ApiService.getNotifyInbox();
        if (result?.success) {
            setItems(Array.isArray(result.items) ? result.items : []);
            setError('');
            // 2.5.0 (pedido do usuário em 26/11/2026): abriu os Avisos, estão lidos, sem esperar "Marcar todos";
            // a faixa de avisos novos sai da tela inicial. O "Novo" fica nos que chegaram desde a última visita.
            if (Number(result.unread_count || 0) > 0) {
                const marcado = await ApiService.markAllNotifyRead();
                if (marcado?.success) emitNotifyInboxChanged({ reason: 'mark-all-read', unreadCount: 0 });
            }
            setUnreadCount(0);
        } else {
            setError(result?.message || 'Falha ao carregar notificações');
        }

        if (refresh) setRefreshing(false);
        if (!silent) setLoading(false);
    }, [dia]);

    const escolherDia = useCallback(() => {
        if (Platform.OS !== 'android') {
            setIosPicker(true);
            return;
        }
        DateTimePickerAndroid.open({
            value: dia ? fromIso(dia) : new Date(),
            mode: 'date',
            maximumDate: new Date(),
            onChange: (event, date) => {
                if (event?.type === 'set' && date) setDia(isoDate(date));
            },
        });
    }, [dia]);

    const handleShare = useCallback(async (item) => {
        if (!item?.id || sharingId) return;
        setSharingId(item.id);
        try {
            const conteudo = await ApiService.getNotifyShare(item.id);
            if (!conteudo?.success) {
                Alert.alert('Compartilhar', conteudo?.message || 'Não foi possível montar o compartilhamento.');
                return;
            }
            const fotos = (Array.isArray(conteudo.fotos) ? conteudo.fotos : []).map(absoluteUrl).filter(Boolean);
            const enviado = await shareOnWhatsApp(avisoMessage(conteudo), fotos[0] || null, fotos);
            if (!enviado) Alert.alert('Compartilhar', 'Não foi possível abrir o WhatsApp.');
        } finally {
            setSharingId(null);
        }
    }, [sharingId]);

    const visiveis = useMemo(() => {
        const termo = normalize(busca).trim();
        if (!termo) return items;
        const partes = termo.split(/\s+/);
        return items.filter((item) => {
            const texto = searchableText(item);
            return partes.every((parte) => texto.includes(parte));
        });
    }, [items, busca]);

    useFocusEffect(
        useCallback(() => {
            loadInbox();

            const intervalId = setInterval(() => {
                loadInbox({ silent: true });
            }, 12000);

            const unsubscribeNotify = subscribeNotifyInboxChanged((payload) => {
                if (payload?.reason === 'mark-read' || payload?.reason === 'mark-all-read') {
                    return;
                }
                loadInbox({ silent: true });
            });

            return () => {
                clearInterval(intervalId);
                unsubscribeNotify();
            };
        }, [loadInbox])
    );

    const handleMarkRead = async (item) => {
        if (!item?.id) return;
        const result = await ApiService.markNotifyRead(item.id);
        if (result?.success) {
            setItems((current) => current.map((entry) => (entry.id === item.id ? { ...entry, status: 'read' } : entry)));
            setUnreadCount((current) => {
                const nextValue = Math.max(0, current - 1);
                emitNotifyInboxChanged({ reason: 'mark-read', messageId: item.id, unreadCount: nextValue });
                return nextValue;
            });
        }
    };

    if (loading && items.length === 0) {
        return (
            <View style={styles.stateContainer}>
                <ActivityIndicator size="large" color="#2563eb" />
                <Text style={styles.stateText}>Carregando notificações...</Text>
            </View>
        );
    }

    const hoje = isoDate(new Date());

    return (
        <View style={styles.container}>
            <View style={styles.filterBar}>
                <View style={styles.dateRow}>
                    {dia ? (
                        <TouchableOpacity style={styles.dateArrow} onPress={() => setDia(shiftDay(dia, -1))} accessibilityLabel="Dia anterior">
                            <Text style={styles.dateArrowText}>◀</Text>
                        </TouchableOpacity>
                    ) : null}
                    <TouchableOpacity style={[styles.dateChip, dia ? styles.dateChipActive : null]} onPress={escolherDia}>
                        <Text style={[styles.dateChipText, dia ? styles.dateChipTextActive : null]}>📅 {dia ? dateLabel(dia) : 'Escolher dia'}</Text>
                    </TouchableOpacity>
                    {dia ? (
                        <TouchableOpacity
                            style={[styles.dateArrow, dia >= hoje && styles.dateArrowOff]}
                            onPress={() => dia < hoje && setDia(shiftDay(dia, 1))}
                            disabled={dia >= hoje}
                            accessibilityLabel="Dia seguinte"
                        >
                            <Text style={styles.dateArrowText}>▶</Text>
                        </TouchableOpacity>
                    ) : null}
                    {dia ? (
                        <TouchableOpacity style={styles.dateClear} onPress={() => setDia('')} accessibilityLabel="Voltar aos mais recentes">
                            <Text style={styles.dateClearText}>×</Text>
                        </TouchableOpacity>
                    ) : null}
                </View>
                <TextInput
                    style={styles.searchInput}
                    value={busca}
                    onChangeText={setBusca}
                    placeholder="Buscar material ou colaborador"
                    placeholderTextColor="#94a3b8"
                    autoCapitalize="characters"
                    returnKeyType="search"
                />
                {dia ? (
                    <Text style={styles.filterInfo}>
                        {visiveis.length} {visiveis.length === 1 ? 'aviso' : 'avisos'} em {dateLabel(dia)}
                    </Text>
                ) : null}
                {iosPicker ? (
                    <DateTimePicker
                        value={dia ? fromIso(dia) : new Date()}
                        mode="date"
                        maximumDate={new Date()}
                        onChange={(event, date) => {
                            setIosPicker(false);
                            if (event?.type === 'set' && date) setDia(isoDate(date));
                        }}
                    />
                ) : null}
            </View>
            {error ? <Text style={styles.errorText}>{error}</Text> : null}
            <FlatList
                data={visiveis}
                keyExtractor={(item) => String(item.id)}
                renderItem={({ item }) => (
                    <NotificationCard item={item} onMarkRead={handleMarkRead} onShare={handleShare} sharing={sharingId === item.id} />
                )}
                contentContainerStyle={visiveis.length === 0 ? styles.emptyList : styles.listContent}
                refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => loadInbox({ refresh: true })} />}
                keyboardShouldPersistTaps="handled"
                ListEmptyComponent={
                    <View style={styles.stateContainer}>
                        <Text style={styles.emptyTitle}>{busca || dia ? 'Nada encontrado' : 'Nenhum aviso'}</Text>
                        {dia ? <Text style={styles.stateText}>Sem avisos em {dateLabel(dia)}{busca ? ' com essa busca' : ''}.</Text> : null}
                    </View>
                }
            />
        </View>
    );
}

const styles = StyleSheet.create({
    container: {
        flex: 1,
        backgroundColor: '#eef4ff',
    },
    summaryBar: {
        paddingHorizontal: 16,
        paddingTop: 16,
        paddingBottom: 8,
        flexDirection: 'row',
        alignItems: 'center',
        justifyContent: 'space-between',
    },
    summaryLabel: {
        fontSize: 13,
        fontWeight: '700',
        color: '#1e3a8a',
        textTransform: 'uppercase',
    },
    markAllButton: {
        marginHorizontal: 16,
        marginBottom: 4,
        paddingVertical: 10,
        borderRadius: 12,
        backgroundColor: '#1e3a8a',
        alignItems: 'center',
    },
    markAllText: {
        color: '#ffffff',
        fontSize: 14,
        fontWeight: '800',
    },
    summaryValue: {
        fontSize: 13,
        fontWeight: '700',
        color: '#0f172a',
    },
    listContent: {
        padding: 16,
        gap: 12,
    },
    emptyList: {
        flexGrow: 1,
        justifyContent: 'center',
        padding: 24,
    },
    stateContainer: {
        flex: 1,
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
    },
    stateText: {
        marginTop: 12,
        fontSize: 14,
        color: '#64748b',
        textAlign: 'center',
    },
    emptyTitle: {
        fontSize: 20,
        fontWeight: '700',
        color: '#0f172a',
    },
    errorText: {
        margin: 16,
        padding: 12,
        borderRadius: 12,
        backgroundColor: '#fee2e2',
        color: '#991b1b',
        fontWeight: '600',
    },
    card: {
        backgroundColor: '#ffffff',
        borderRadius: 18,
        padding: 16,
        borderWidth: 1,
        borderColor: '#dbe7ff',
        shadowColor: '#0f172a',
        shadowOffset: { width: 0, height: 8 },
        shadowOpacity: 0.06,
        shadowRadius: 18,
        elevation: 4,
    },
    cardUnread: {
        borderColor: '#2563eb',
        backgroundColor: '#f8fbff',
    },
    cardHeader: {
        flexDirection: 'row',
        justifyContent: 'space-between',
        alignItems: 'center',
        marginBottom: 10,
        gap: 8,
    },
    badgeWrap: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 8,
    },
    badge: {
        paddingHorizontal: 10,
        paddingVertical: 5,
        borderRadius: 999,
        backgroundColor: '#dbeafe',
        color: '#1d4ed8',
        fontSize: 12,
        fontWeight: '700',
        textTransform: 'uppercase',
    },
    unreadDot: {
        color: '#2563eb',
        fontWeight: '800',
        fontSize: 12,
    },
    dateText: {
        color: '#64748b',
        fontSize: 12,
    },
    title: {
        fontSize: 18,
        fontWeight: '800',
        color: '#0f172a',
        marginBottom: 6,
    },
    body: {
        fontSize: 14,
        color: '#334155',
        lineHeight: 20,
    },
    photo: {
        width: '100%',
        height: 190,
        borderRadius: 16,
        marginTop: 14,
        overflow: 'hidden',
        justifyContent: 'flex-end',
        backgroundColor: '#dbe4f3',
    },
    photoImage: {
        borderRadius: 16,
    },
    photoOverlay: {
        padding: 14,
        backgroundColor: 'rgba(15, 23, 42, 0.45)',
    },
    photoBadge: {
        alignSelf: 'flex-start',
        paddingHorizontal: 10,
        paddingVertical: 5,
        borderRadius: 999,
        backgroundColor: 'rgba(255,255,255,0.14)',
        color: '#ffffff',
        fontSize: 11,
        fontWeight: '800',
        textTransform: 'uppercase',
        marginBottom: 8,
    },
    photoTitle: {
        color: '#ffffff',
        fontSize: 17,
        fontWeight: '800',
        marginBottom: 4,
    },
    photoMeta: {
        color: 'rgba(255,255,255,0.88)',
        fontSize: 13,
        fontWeight: '600',
    },
    photoPlaceholder: {
        marginTop: 14,
        borderRadius: 16,
        minHeight: 160,
        borderWidth: 1,
        borderColor: '#dbe7ff',
        backgroundColor: '#eff5ff',
        alignItems: 'center',
        justifyContent: 'center',
        paddingHorizontal: 24,
        paddingVertical: 20,
    },
    photoPlaceholderIcon: {
        fontSize: 28,
        marginBottom: 10,
    },
    photoPlaceholderTitle: {
        fontSize: 15,
        fontWeight: '800',
        color: '#1e3a8a',
        marginBottom: 6,
        textAlign: 'center',
    },
    photoPlaceholderText: {
        fontSize: 13,
        color: '#475569',
        textAlign: 'center',
        lineHeight: 18,
    },
    galleryRow: {
        flexDirection: 'row',
        gap: 8,
        marginTop: 12,
    },
    galleryThumb: {
        width: 58,
        height: 58,
        borderRadius: 14,
        overflow: 'hidden',
    },
    galleryThumbImage: {
        borderRadius: 14,
    },
    visualPanel: {
        marginTop: 14,
        borderRadius: 14,
        padding: 12,
        backgroundColor: '#f8fafc',
        borderWidth: 1,
        borderColor: '#e2e8f0',
    },
    visualTitle: {
        fontSize: 13,
        fontWeight: '800',
        color: '#1d4ed8',
        marginBottom: 8,
        textTransform: 'uppercase',
    },
    visualLine: {
        fontSize: 13,
        color: '#334155',
        marginBottom: 4,
    },
    // 2.8.0: barra de data e busca, e o botão de compartilhar do cartão.
    filterBar: {
        paddingHorizontal: 16,
        paddingTop: 12,
        paddingBottom: 4,
        gap: 8,
    },
    dateRow: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 8,
    },
    dateChip: {
        flex: 1,
        paddingVertical: 10,
        paddingHorizontal: 14,
        borderRadius: 12,
        borderWidth: 1,
        borderColor: '#cbd5e1',
        backgroundColor: '#ffffff',
    },
    dateChipActive: {
        borderColor: '#2563eb',
        backgroundColor: '#eff6ff',
    },
    dateChipText: {
        fontSize: 15,
        fontWeight: '700',
        color: '#334155',
        textAlign: 'center',
    },
    dateChipTextActive: {
        color: '#1d4ed8',
    },
    dateArrow: {
        width: 44,
        height: 44,
        borderRadius: 12,
        borderWidth: 1,
        borderColor: '#cbd5e1',
        backgroundColor: '#ffffff',
        alignItems: 'center',
        justifyContent: 'center',
    },
    dateArrowOff: {
        opacity: 0.35,
    },
    dateArrowText: {
        fontSize: 16,
        color: '#1d4ed8',
    },
    dateClear: {
        width: 44,
        height: 44,
        borderRadius: 12,
        backgroundColor: '#e2e8f0',
        alignItems: 'center',
        justifyContent: 'center',
    },
    dateClearText: {
        fontSize: 22,
        fontWeight: '700',
        color: '#475569',
        lineHeight: 24,
    },
    searchInput: {
        paddingVertical: 10,
        paddingHorizontal: 14,
        borderRadius: 12,
        borderWidth: 1,
        borderColor: '#cbd5e1',
        backgroundColor: '#ffffff',
        fontSize: 15,
        color: '#0f172a',
    },
    filterInfo: {
        fontSize: 13,
        fontWeight: '700',
        color: '#1e3a8a',
    },
    shareRow: {
        marginTop: 12,
        flexDirection: 'row',
        justifyContent: 'flex-end',
    },
    shareButton: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 8,
        paddingVertical: 9,
        paddingHorizontal: 16,
        borderRadius: 999,
        backgroundColor: '#25D366',
    },
    shareButtonBusy: {
        opacity: 0.7,
    },
    shareIcon: {
        fontSize: 16,
        fontWeight: '800',
        color: '#ffffff',
    },
    shareText: {
        fontSize: 14,
        fontWeight: '800',
        color: '#ffffff',
    },
});