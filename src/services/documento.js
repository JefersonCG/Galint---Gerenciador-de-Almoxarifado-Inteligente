// PDF ou foto da NF no app (2.9.0, 02/12/2026), pelo módulo nativo GalintDocumento
// (android/app/src/main/java/com/galint/mobile/GalintDocumentoModule.kt):
// - escolher(): seletor de arquivos do Android (PDF ou foto);
// - digitalizar(): scanner de documentos do Google (ML Kit): bordas, corte, várias páginas, PDF;
// - compartilhado(): o que chegou por "Compartilhar → GALINT" e ainda não foi aberto.
// Todos devolvem { uri: 'file://...', nome, tipo, tamanho } ou null (cancelado / nada compartilhado).
import { NativeModules } from 'react-native';

const nativo = () => NativeModules?.GalintDocumento || null;

export const documentoDisponivel = () => Boolean(nativo());

export async function escolherDocumento() {
    const modulo = nativo();
    if (!modulo) throw new Error('Atualize o app para escolher o PDF.');
    return modulo.escolher();
}

export async function digitalizarDocumento() {
    const modulo = nativo();
    if (!modulo) throw new Error('Atualize o app para digitalizar.');
    return modulo.digitalizar();
}

export async function documentoCompartilhado() {
    const modulo = nativo();
    if (!modulo) return null;
    try {
        return await modulo.compartilhado();
    } catch (erro) {
        return null;
    }
}
