// Contas da Fila de saída (2.4.0, 25/11/2026), separadas da tela para serem testadas no Node.
// Item com embalagem sai na embalagem ou na unidade base; a rota /api/mobile/retirar_multipla recebe a
// quantidade na unidade base (o saldo do GALINT), como o site mostra: "3 pacotes = 3000 unidades".
import { factorFromItem, unitLabel } from './provaReal';

export const fmt = (value) => Number(value).toLocaleString('pt-BR', { maximumFractionDigits: 3 });

export const isTool = (categoria) => String(categoria || '').toLowerCase().includes('ferrament');

// 2.12.1 (24/12/2026): em que a retirada sai, escolhido no Editar item do site ('embalagem', 'unidade' ou '' = os
// dois). Pedido do usuário, com os prints da Retirada e os botões riscados: "quero que remova os botões marcados com X
// vermelho. estão retirando errado" (saco de lixo e papel toalha só em pacote, papel higiênico só em unidade).
export function saiEmDoItem(item) {
    const valor = String(item?.sai_em || '').trim().toLowerCase();
    return valor === 'embalagem' || valor === 'unidade' ? valor : '';
}

// Os modos que a tela oferece: ['embalagem', 'base'], só um deles, ou ['base'] no item sem embalagem.
export function modosPermitidos(linha) {
    if (!(linha?.fator > 0)) return ['base'];
    if (linha.saiEm === 'embalagem') return ['embalagem'];
    if (linha.saiEm === 'unidade') return ['base'];
    return ['embalagem', 'base'];
}

// O que a fila guarda de cada item: o suficiente para mostrar, conferir o saldo e mandar.
export function snapshot(item) {
    const embalagem = factorFromItem(item);
    return {
        codigo: String(item?.id || item?.codigo_barras || item?.codigo || '').trim(),
        descricao: String(item?.descricao || item?.nome || 'Item').trim(),
        categoria: item?.categoria || '',
        unidade: embalagem.baseUnit || item?.unidade || 'Unidade',
        embalagem: embalagem.packaged ? embalagem.docUnit : '',
        fator: embalagem.packaged ? embalagem.factor : 0,
        saiEm: embalagem.packaged ? saiEmDoItem(item) : '',
        saldo: Number(item?.quantidade ?? item?.saldo ?? 0) || 0,
        foto_url: item?.foto_url || null,
    };
}

export const baseQty = (linha) => (linha.modo === 'embalagem' && linha.fator > 0 ? linha.quantidade * linha.fator : linha.quantidade);

export function qtyText(linha) {
    const q = linha.quantidade;
    if (linha.modo === 'embalagem' && linha.fator > 0) {
        const base = baseQty(linha);
        return `${fmt(q)} ${unitLabel(linha.embalagem, q)} = ${fmt(base)} ${unitLabel(linha.unidade, base)}`;
    }
    return `${fmt(q)} ${unitLabel(linha.unidade, q)}`;
}

// 2.11.3 (17/12/2026): item em quilo ou litro sai no avulso pelo próprio app. Pedido do usuário: "se preciso
// retirar 1/2 balde de cloro eu digito 5 que é 5kg pois o balde é de 10kg". A linha vai com unidade_fracionada e
// a rota grava como Saída Fracionada, do mesmo jeito que a tela do site. '' = item que não é peso nem volume.
const QUILO = ['quilo', 'quilos', 'kg', 'kgs', 'quilograma', 'quilogramas'];
const LITRO = ['litro', 'litros', 'l', 'lt', 'lts'];

export function unidadeFracionada(linha) {
    const unidade = String(linha?.unidade || '').trim().toLowerCase();
    if (QUILO.includes(unidade)) return 'kg';
    if (LITRO.includes(unidade)) return 'litro';
    return '';
}

// Peso ou volume: pode sair em pedaço (5 kg do balde de 10 kg). Antes do 2.11.3 isso só existia no site.
export function pesoOuVolume(linha) {
    return Boolean(unidadeFracionada(linha));
}

// Quando a linha precisa ir marcada como fracionada: peso/volume que NÃO sai em embalagem completa — é a mesma
// conta do servidor (_is_full_package_exit). 5 kg de um balde de 10 kg é inteiro, mas não é um balde: sem a marca
// o servidor recusa com "Materiais em kg/L no fluxo comum só podem sair por embalagem completa".
export function precisaFracionado(linha) {
    if (!pesoOuVolume(linha) || linha.modo === 'embalagem') return false;
    const base = baseQty(linha);
    if (!(base > 0)) return false;
    if (linha.fator > 0) return Math.abs(base / linha.fator - Math.round(base / linha.fator)) > 1e-6;
    return !Number.isInteger(base);
}

// A rota só aceita número inteiro na unidade base; metro, quilo e litro aceitam fração.
export function baseQtyAccepted(linha) {
    const base = baseQty(linha);
    if (Number.isInteger(base)) return true;
    if (String(linha.unidade || '').trim().toLowerCase() === 'metro') return true;
    return linha.modo !== 'embalagem' && pesoOuVolume(linha);
}

// 2.6.1: quantidade dita no comando de voz ("retirada lâmpada kian 6 unidades", "cimento 2 sacos") na linha do item.
// { quantidade, modo }; { fracionada: true } para "2 e meio" (a Retirada do app só tira inteiro); null quando a
// unidade dita não serve para o item ("2 litros" de tinta que só sai em lata inteira) ou nada foi dito.
// 2.6.2: sem unidade dita ("5 papel toalhas") num item com embalagem (pacote com 1.000), `perguntar: true`: a tela
// pergunta "5 pacotes ou 5 unidades?".
export function quantidadeDaFala(linha, quantidade, modo) {
    const q = Number(quantidade);
    if (quantidade == null || !(q > 0)) return null;
    // 2.11.3: "dois litros e meio" de um item em litro/quilo sai no avulso; nos demais segue só inteiro.
    if (!Number.isInteger(q)) return pesoOuVolume(linha) ? { quantidade: q, modo: 'base' } : { fracionada: true };
    if (!(linha?.fator > 0)) return { quantidade: q, modo: 'base' };
    // 2.12.1: item que sai só na embalagem ou só na unidade não pergunta; o modo que não vale volta null.
    if (linha.saiEm === 'embalagem') return modo === 'base' ? null : { quantidade: q, modo: 'embalagem' };
    if (linha.saiEm === 'unidade') return modo === 'embalagem' ? null : { quantidade: q, modo: 'base' };
    if (modo === 'embalagem') return { quantidade: q, modo: 'embalagem' };
    // "2 litros" de tinta em lata de 3,6 L: desde o 2.11.3 isso sai pelo app, no avulso.
    if (pesoOuVolume(linha)) return modo === 'base' ? { quantidade: q, modo: 'base' } : { quantidade: q, modo: 'embalagem' };
    return { quantidade: q, modo: 'base', perguntar: modo == null };
}

// '' | 'Estoque zera com esta saída' | 'Saldo insuficiente: ...' — soma o mesmo item em toda a fila.
export function stockWarning(pedido, saldo, unidade) {
    if (!(pedido > 0)) return '';
    if (pedido > saldo + 1e-6) return `Saldo insuficiente: tem ${fmt(saldo)} ${unitLabel(unidade, saldo)}`;
    if (Math.abs(pedido - saldo) < 1e-6) return 'Estoque zera com esta saída';
    return '';
}
