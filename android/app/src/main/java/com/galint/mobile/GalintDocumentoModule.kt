package com.galint.mobile

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import androidx.core.content.IntentCompat
import com.facebook.react.bridge.ActivityEventListener
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.WritableArray
import com.facebook.react.bridge.WritableMap
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult
import java.io.File

/**
 * Documento da NF no app (2.9.0, 02/12/2026). Pedido do usuário: "quero também que o apk possa pegar o pdf no android e
 * enviar para LER NF ... tem como usarmos o mesmo mecanismo dos app que transformam imagens em pdf e digitaliza-os no
 * nosso apk?".
 * - escolher(): o seletor de arquivos do Android (PDF ou foto: Downloads, WhatsApp, Drive...);
 * - digitalizar(): o scanner de documentos do Google (ML Kit, o mesmo do "Digitalizar" do Google Drive): acha as
 *   bordas, corta, endireita, melhora e gera o PDF, com várias páginas; roda no celular e precisa do Google Play;
 * - compartilhado(): o arquivo que chegou por "Compartilhar → GALINT" ou "Abrir com GALINT" e ainda não foi usado.
 * - escolherPdfs() (2.9.9, Upload NFs pelo app): o mesmo seletor, só PDF, marcando vários; devolve a lista (vazia se
 *   cancelou). Pedido do usuário: "coloca o upload NFs no apk!".
 * Cada um copia o arquivo para o cache do app e devolve { uri: "file://...", nome, tipo, tamanho } ou null (cancelado).
 */
class GalintDocumentoModule(private val context: ReactApplicationContext) : ReactContextBaseJavaModule(context), ActivityEventListener {

    private var pendente: Promise? = null
    private var compartilhadoPendente: Intent? = null
    private var inicialLido = false

    init {
        context.addActivityEventListener(this)
    }

    override fun getName(): String = "GalintDocumento"

    @ReactMethod
    fun escolher(promise: Promise) {
        val activity = context.currentActivity
        if (activity == null) {
            promise.reject("sem_tela", "Abra o app e tente de novo.")
            return
        }
        pendente?.resolve(null)
        pendente = promise
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/pdf", "image/jpeg", "image/png", "image/webp"))
        }
        try {
            activity.startActivityForResult(intent, ESCOLHER)
        } catch (erro: ActivityNotFoundException) {
            pendente = null
            promise.reject("sem_arquivos", "Este celular não abriu o seletor de arquivos.", erro)
        }
    }

    @ReactMethod
    fun escolherPdfs(promise: Promise) {
        val activity = context.currentActivity
        if (activity == null) {
            promise.reject("sem_tela", "Abra o app e tente de novo.")
            return
        }
        pendente?.resolve(null)
        pendente = promise
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/pdf"
            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        }
        try {
            activity.startActivityForResult(intent, ESCOLHER_PDFS)
        } catch (erro: ActivityNotFoundException) {
            pendente = null
            promise.reject("sem_arquivos", "Este celular não abriu o seletor de arquivos.", erro)
        }
    }

    @ReactMethod
    fun digitalizar(promise: Promise) {
        val activity = context.currentActivity
        if (activity == null) {
            promise.reject("sem_tela", "Abra o app e tente de novo.")
            return
        }
        pendente?.resolve(null)
        pendente = promise
        val opcoes = GmsDocumentScannerOptions.Builder()
            .setGalleryImportAllowed(true)
            .setPageLimit(10)
            .setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_PDF)
            .setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_FULL)
            .build()
        GmsDocumentScanning.getClient(opcoes).getStartScanIntent(activity)
            .addOnSuccessListener { sender ->
                try {
                    activity.startIntentSenderForResult(sender, DIGITALIZAR, null, 0, 0, 0)
                } catch (erro: Exception) {
                    pendente = null
                    promise.reject("sem_scanner", "Não deu para abrir o scanner de documentos.", erro)
                }
            }
            .addOnFailureListener { erro ->
                pendente = null
                promise.reject("sem_scanner", "O scanner do Google não está disponível neste celular (precisa do Google Play atualizado).", erro)
            }
    }

    @ReactMethod
    fun compartilhado(promise: Promise) {
        var intent = compartilhadoPendente
        compartilhadoPendente = null
        if (intent == null && !inicialLido) {
            inicialLido = true
            val atual = context.currentActivity?.intent
            if (atual != null && ehCompartilhamento(atual)) {
                intent = Intent(atual)
                // usado: ao voltar para o app, o mesmo arquivo não abre de novo
                atual.action = Intent.ACTION_MAIN
                atual.removeExtra(Intent.EXTRA_STREAM)
                atual.data = null
            }
        }
        val uri = intent?.let { uriDoCompartilhamento(it) }
        if (uri == null) {
            promise.resolve(null)
            return
        }
        try {
            promise.resolve(copiar(uri, intent.type, null))
        } catch (erro: Exception) {
            promise.reject("arquivo", "Não deu para abrir o arquivo compartilhado.", erro)
        }
    }

    override fun onActivityResult(activity: Activity, requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode != ESCOLHER && requestCode != DIGITALIZAR && requestCode != ESCOLHER_PDFS) return
        val promise = pendente ?: return
        pendente = null
        if (resultCode != Activity.RESULT_OK || data == null) {
            promise.resolve(if (requestCode == ESCOLHER_PDFS) Arguments.createArray() else null)
            return
        }
        try {
            if (requestCode == ESCOLHER_PDFS) {
                promise.resolve(copiarVarios(data))
            } else if (requestCode == ESCOLHER) {
                val uri = data.data
                promise.resolve(if (uri != null) copiar(uri, null, null) else null)
            } else {
                val pdf = GmsDocumentScanningResult.fromActivityResultIntent(data)?.pdf
                if (pdf == null) {
                    promise.resolve(null)
                } else {
                    val mapa = copiar(pdf.uri, "application/pdf", "NF digitalizada.pdf")
                    mapa.putInt("paginas", pdf.pageCount)
                    promise.resolve(mapa)
                }
            }
        } catch (erro: Exception) {
            promise.reject("arquivo", "Não deu para abrir o arquivo.", erro)
        }
    }

    override fun onNewIntent(intent: Intent) {
        if (ehCompartilhamento(intent)) compartilhadoPendente = Intent(intent)
    }

    private fun ehCompartilhamento(intent: Intent): Boolean {
        val tipo = intent.type ?: ""
        val tipoAceito = tipo == "application/pdf" || tipo.startsWith("image/")
        return when (intent.action) {
            Intent.ACTION_SEND -> tipoAceito && uriDoCompartilhamento(intent) != null
            Intent.ACTION_VIEW -> tipoAceito && intent.data != null
            else -> false
        }
    }

    private fun uriDoCompartilhamento(intent: Intent): Uri? = when (intent.action) {
        Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
        Intent.ACTION_VIEW -> intent.data
        else -> null
    }

    // Vários PDFs marcados (clipData) ou um só (data).
    private fun copiarVarios(data: Intent): WritableArray {
        val uris = mutableListOf<Uri>()
        val clip = data.clipData
        if (clip != null) {
            for (i in 0 until clip.itemCount) clip.getItemAt(i).uri?.let { uris.add(it) }
        } else {
            data.data?.let { uris.add(it) }
        }
        val lista = Arguments.createArray()
        uris.distinct().forEach { uri -> lista.pushMap(copiar(uri, "application/pdf", null)) }
        return lista
    }

    private fun copiar(uri: Uri, tipoSugerido: String?, nomeFixo: String?): WritableMap {
        val resolver = context.contentResolver
        val tipo = resolver.getType(uri) ?: tipoSugerido ?: "application/octet-stream"
        var nome = nomeFixo ?: runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) cursor.getString(0) else null
            }
        }.getOrNull() ?: uri.lastPathSegment ?: "arquivo"
        nome = nome.substringAfterLast('/').replace(Regex("[\\\\:*?\"<>|]"), "_").ifBlank { "arquivo" }
        val extensao = when {
            tipo == "application/pdf" -> ".pdf"
            tipo == "image/png" -> ".png"
            tipo == "image/webp" -> ".webp"
            tipo.startsWith("image/") -> ".jpg"
            else -> ""
        }
        if (extensao.isNotEmpty() && !nome.lowercase().endsWith(extensao) && !(extensao == ".jpg" && nome.lowercase().endsWith(".jpeg"))) {
            nome += extensao
        }
        val pasta = File(context.cacheDir, "nf").apply { mkdirs() }
        val limite = System.currentTimeMillis() - 24L * 60 * 60 * 1000
        pasta.listFiles()?.filter { it.lastModified() < limite }?.forEach { it.delete() } // cópias de ontem
        val destino = File(pasta, "${System.currentTimeMillis()}-$nome")
        val entrada = resolver.openInputStream(uri) ?: throw IllegalStateException("arquivo vazio")
        entrada.use { origem -> destino.outputStream().use { origem.copyTo(it) } }
        return Arguments.createMap().apply {
            putString("uri", Uri.fromFile(destino).toString())
            putString("nome", nome)
            putString("tipo", tipo)
            putDouble("tamanho", destino.length().toDouble())
        }
    }

    companion object {
        private const val ESCOLHER = 4531
        private const val DIGITALIZAR = 4532
        private const val ESCOLHER_PDFS = 4533
    }
}
