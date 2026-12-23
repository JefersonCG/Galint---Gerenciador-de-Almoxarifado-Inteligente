// Devolução de vários itens de uma vez (2.8.2, 02/12/2026). Pedido do usuário (print da Devolução com as saídas do
// NILTON): "PRECISO QUE DÊ PARA SELECIONAR MAIS DE 1 ITEM POR VEZ PARA DEVOLUÇÃO". Contas separadas da tela
// (DevolverVariosScreen), para serem testadas no Node.
import { nomeEmbalagem } from './devolucaoConta';

// Saídas marcadas na lista da Devolução -> uma devolução por item e por pessoa. Duas saídas do mesmo item pela mesma
// pessoa viram uma linha só. 2.12.0 (23/12/2026, lista do colaborador em todos os dias): o que falta devolver é a
// soma das saídas MARCADAS (pendente_saida, do servidor); antes era o pendente_quantidade, a soma de todas as saídas
// da lista daquele item, e marcar só a de hoje traria também o que ficou da semana passada. Servidor sem
// pendente_saida: segue o pendente_quantidade.
const numero = (valor) => (valor == null || valor === '' || !Number.isFinite(Number(valor)) ? null : Number(valor));

export function agruparSelecionadas(linhas) {
    const grupos = new Map();
    (Array.isArray(linhas) ? linhas : []).forEach((linha) => {
        const codigo = String(linha?.codigo || '').trim();
        if (!codigo) return;
        const chave = `${codigo}|${String(linha?.matricula || '').trim()}`;
        const daSaida = numero(linha?.pendente_saida);
        const atual = grupos.get(chave);
        if (atual) {
            atual.saidas += 1;
            atual.somaSaidas = atual.somaSaidas == null || daSaida == null ? null : atual.somaSaidas + daSaida;
            return;
        }
        grupos.set(chave, {
            chave,
            codigo,
            descricao: String(linha?.descricao || codigo),
            matricula: String(linha?.matricula || '').trim(),
            nome: String(linha?.nome || '').trim(),
            ferramenta: Boolean(linha?.ferramenta),
            foto_url: linha?.foto_url || null,
            pendente: numero(linha?.pendente_quantidade),
            somaSaidas: daSaida,
            saidas: 1,
        });
    });
    return [...grupos.values()].map(({ somaSaidas, ...grupo }) => (
        somaSaidas == null ? grupo : { ...grupo, pendente: Number(somaSaidas.toFixed(3)) }
    ));
}

// Quantidade que já vem no campo, na unidade em que a pessoa digita: o que falta devolver. Ferramenta sem essa
// informação (servidor antigo): uma por saída. Lata (fracionado com embalagem, digitado em latas) e material sem a
// informação: campo vazio, a pessoa digita (melhor do que devolver a mais sem querer).
export function quantidadeInicial(grupo, tipo) {
    const pendente = grupo?.pendente;
    if (tipo?.tipo === 'ferramenta' || (!tipo && grupo?.ferramenta)) {
        const q = pendente > 0 ? pendente : (grupo?.saidas || 1);
        return String(Math.max(1, Math.round(q)));
    }
    if (!(pendente > 0)) return '';
    if (tipo?.tipo === 'fracionado' && tipo.conteudo > 0) return '';
    if (!tipo?.decimal && !Number.isInteger(pendente)) return '';
    return String(Number(pendente.toFixed(3))).replace('.', ',');
}

// Unidade ao lado do campo: "un", "L", "latas"...
export function unidadeDoCampo(tipo, quantidadeDireta = false) {
    if (tipo?.tipo === 'fracionado' && tipo.conteudo > 0 && quantidadeDireta) return tipo.unidade_curta || '';
    if (tipo?.tipo === 'fracionado' && tipo.conteudo > 0) return nomeEmbalagem(tipo.embalagem, 2);
    if (tipo?.tipo === 'fracionado') return tipo.unidade_curta || '';
    return 'un';
}

// − e +: passo de 1, sem passar de zero; o texto volta com vírgula.
export function somar(texto, passo) {
    const atual = Number(String(texto ?? '').replace(',', '.'));
    const novo = Math.max(0, (Number.isFinite(atual) ? atual : 0) + passo);
    return novo > 0 ? String(Number(novo.toFixed(3))).replace('.', ',') : '';
}
