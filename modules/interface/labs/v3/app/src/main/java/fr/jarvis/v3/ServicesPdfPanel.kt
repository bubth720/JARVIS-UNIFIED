package fr.jarvis.v3

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import fr.jarvis.services.android.AndroidPdfText
import fr.jarvis.services.android.DocumentAccess
import fr.jarvis.services.finalization.ConsultationService
import fr.jarvis.services.finalization.DocumentService
import fr.jarvis.services.modules.documents.Documents
import fr.jarvis.services.shared.api.Contracts.Failure
import fr.jarvis.services.shared.tasks.Task
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.runInterruptible

private const val MAX_QUERY = 120
private val localPdfProviders = setOf("com.android.externalstorage.documents", "com.android.providers.downloads.documents")

internal fun searchPdfPassages(context: Context, name: String, bytes: ByteArray, query: String, task: Task): List<ConsultationService.Passage> {
    if (!name.endsWith(".pdf", ignoreCase = true) || query.isBlank() || query.length > MAX_QUERY) throw Failure("INVALID_INPUT")
    return task.heavy {
        PDFBoxResourceLoader.init(context.applicationContext)
        val pages = DocumentService(AndroidPdfText()).read(name, bytes, task)
        ConsultationService.SelectedFilesSearch().search(query.trim(), pages, task)
    }
}

@Composable
fun ServicesPdfPanel(onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var selected by remember { mutableStateOf<Uri?>(null) }
    var query by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Choisis un PDF local contenant du texte (2 Mio maximum, sans OCR).") }
    var passages by remember { mutableStateOf(emptyList<ConsultationService.Passage>()) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val uri = result.data?.data
            selected = uri?.takeIf { it.scheme == "content" && it.authority?.let(localPdfProviders::contains) == true && DocumentsContract.isDocumentUri(context, it) }
            passages = emptyList()
            status = if (selected == null) "Choisis un PDF dans le stockage local du téléphone." else "PDF sélectionné. Saisis un mot ou une expression."
        }
    }
    Pill("Retour aux commandes", "services-pdf-back", onClick = onBack)
    Text("Recherche SERVICES", style = Holo.title)
    Text(status, style = Holo.small, modifier = Modifier.testTag("services-pdf-status"))
    Pill("Choisir un PDF", "services-pdf-picker", enabled = !busy) {
        picker.launch(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/pdf"
            putExtra(Intent.EXTRA_LOCAL_ONLY, true)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        })
    }
    BasicTextField(query, { query = it.take(MAX_QUERY); passages = emptyList() }, singleLine = true, enabled = !busy, textStyle = Holo.body,
        modifier = Modifier.fillMaxWidth().padding(8.dp).testTag("services-pdf-query"),
        decorationBox = { inner -> if (query.isEmpty()) Box { Text("Mot ou expression", style = Holo.small); inner() } else inner() })
    Pill("Rechercher", "services-pdf-search", enabled = !busy && selected != null && query.isNotBlank()) {
        val uri = selected ?: return@Pill
        val term = query.trim()
        busy = true
        passages = emptyList()
        status = "Recherche locale en cours…"
        scope.launch {
            val task = Task(30_000)
            try {
                passages = runInterruptible(Dispatchers.IO) {
                    val doc = DocumentAccess.read(context.contentResolver, uri, Documents.MAX_BYTES, task)
                    searchPdfPassages(context, doc.name, doc.bytes, term, task)
                }
                status = if (passages.isEmpty()) "Aucun passage correspondant." else "${passages.size} passage(s) trouvé(s)."
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = when ((e as? Failure)?.code) {
                    "OCR_REQUIRED" -> "Aucun texte détecté dans le PDF. L’OCR n’est pas disponible."
                    "INPUT_TOO_LARGE" -> "Ce PDF dépasse la limite de 2 Mio."
                    else -> "Impossible de lire ce PDF. Vérifie le fichier, puis réessaie."
                }
            } finally {
                task.cancel()
                busy = false
            }
        }
    }
    for (hit in passages) {
        Text("${hit.name} · page ${hit.page}", style = Holo.label)
        Text(hit.quote, style = Holo.body, modifier = Modifier.padding(bottom = 12.dp))
    }
}
