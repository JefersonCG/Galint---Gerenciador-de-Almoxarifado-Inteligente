// Chave de acesso da NF no app (2.9.0, 02/12/2026): a mesma conferência do servidor (nf_ocr.is_valid_access_key e
// services/nf_mobile.extrair_chave), para a conferência reconhecer na hora que o código lido é uma NF.
// Vale o código de barras do DANFE (só a chave), o QR da NFC-e (endereço da SEFAZ com ?p=CHAVE|2|1|...) e a chave
// digitada com espaços. Sem o dígito verificador certo, não é chave.
const UFS = new Set(['11', '12', '13', '14', '15', '16', '17', '21', '22', '23', '24', '25', '26', '27', '28', '29',
    '31', '32', '33', '35', '41', '42', '43', '50', '51', '52', '53']);

export function digitoDaChave(primeiros43) {
    let total = 0;
    let peso = 2;
    for (let i = primeiros43.length - 1; i >= 0; i -= 1) {
        total += Number(primeiros43[i]) * peso;
        peso = peso === 9 ? 2 : peso + 1;
    }
    const resto = total % 11;
    return resto === 0 || resto === 1 ? 0 : 11 - resto;
}

export function chaveValida(chave) {
    if (!/^\d{44}$/.test(String(chave || ''))) return false;
    if (!UFS.has(chave.slice(0, 2))) return false;
    const mes = Number(chave.slice(4, 6));
    if (!(mes >= 1 && mes <= 12)) return false;
    return digitoDaChave(chave.slice(0, 43)) === Number(chave[43]);
}

export function extrairChave(texto) {
    const bruto = String(texto || '');
    const corridas = bruto.match(/\d{44,}/g) || [];
    for (const corrida of corridas) {
        if (corrida.length === 44 && chaveValida(corrida)) return corrida;
    }
    const digitos = bruto.replace(/\D/g, '');
    if (digitos.length >= 44 && digitos.length <= 50) {
        for (let inicio = 0; inicio + 44 <= digitos.length; inicio += 1) {
            const janela = digitos.slice(inicio, inicio + 44);
            if (chaveValida(janela)) return janela;
        }
    }
    return null;
}

// "NF 2475456 · série 1 · 09/2026"
export function descreverChave(chave) {
    if (!chaveValida(chave)) return '';
    const modelo = chave.slice(20, 22) === '65' ? 'NFC-e' : 'NF';
    return `${modelo} ${Number(chave.slice(25, 34))} · série ${Number(chave.slice(22, 25))} · ${chave.slice(4, 6)}/20${chave.slice(2, 4)}`;
}

export function podeLerNF(user) {
    const sim = (valor) => valor === true || valor === 1 || String(valor ?? '').trim() === '1';
    return sim(user?.is_admin) || sim(user?.pode_ajustar_estoque);
}

// 2.9.9: Upload NFs pelo app. Quem lê NF e quem tem "Pode enviar NF" no cadastro (o mesmo do Upload NF do site; o
// login do app manda "pode_enviar_nf" desde o GALINT de 09/12/2026).
export function podeEnviarNF(user) {
    const sim = (valor) => valor === true || valor === 1 || String(valor ?? '').trim() === '1';
    return podeLerNF(user) || sim(user?.pode_enviar_nf);
}
