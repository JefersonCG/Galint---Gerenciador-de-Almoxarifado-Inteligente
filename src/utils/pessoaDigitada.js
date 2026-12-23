// Devolução pelo nome do colaborador (2.12.0, 23/12/2026). Pedido do usuário: "quando digitarmos o nome do
// colaborador vai aparecer a lista de todos os itens que ele retirou, de todos do dia e dos dias anteriores, com a
// opção de selecionar para entrar na lista de devolução, e assim dá uma devolução unica do colaborador".
// Contas separadas da tela (MovimentoScreen), para serem testadas no Node.

const semAcento = (texto) => String(texto || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const palavras = (texto) => semAcento(texto).split(/[^a-z0-9]+/).filter(Boolean);

// Quem combina com o que foi digitado: cada palavra digitada é o começo de uma palavra do nome ("FAB" → FABRÍCIO,
// "JUL CES" → JÚLIO CESAR). Ao contrário da voz (buscaFalada), aqui não há palavra parecida: "FIO 2,5" não vira
// pessoa porque "2" não começa nome nenhum, e a busca do material segue. Pelo menos 3 letras.
export function pessoasPeloTexto(pessoas, texto, limite = 4) {
    const digitadas = palavras(texto);
    if (!digitadas.length || digitadas.join('').length < 3 || !Array.isArray(pessoas)) return [];
    return pessoas
        .filter((pessoa) => {
            const doNome = palavras(pessoa?.nome);
            return doNome.length > 0 && digitadas.every((digitada) => doNome.some((parte) => parte.startsWith(digitada)));
        })
        .slice(0, limite);
}

const iso = (data) => `${data.getFullYear()}-${String(data.getMonth() + 1).padStart(2, '0')}-${String(data.getDate()).padStart(2, '0')}`;

// "2026-12-23" → HOJE, ONTEM ou 21/12/2026 (o separador de dias da lista do colaborador).
export function rotuloDoDia(data, agora = new Date()) {
    const texto = String(data || '');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(texto)) return '';
    if (texto === iso(agora)) return 'HOJE';
    const ontem = new Date(agora);
    ontem.setDate(agora.getDate() - 1);
    if (texto === iso(ontem)) return 'ONTEM';
    const [ano, mes, dia] = texto.split('-');
    return `${dia}/${mes}/${ano}`;
}
