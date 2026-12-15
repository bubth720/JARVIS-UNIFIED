package fr.jarvis.v3.conv

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import android.os.ParcelFileDescriptor
import android.os.PowerManager
import android.os.StatFs
import com.stark.jarvislocal.v1b.SourceDescriptor
import com.stark.jarvislocal.v1b.VerifiedModel
import fr.jarvis.llm.a02.SealedNativeBridge
import fr.jarvis.v1.VoiceAssets
import fr.jarvis.v3.evolution.ErrorCode
import fr.jarvis.v3.evolution.LocalDiagnostic
import fr.jarvis.v3.evolution.ModelTag
import fr.jarvis.v3.evolution.TelemetryEvent
import fr.jarvis.v3.evolution.TelemetryStore
import java.io.File
import kotlinx.coroutines.*

/**
 * CONVERSATION-01 application, derived from [fr.jarvis.v1.V1App] (unchanged): one session and ONE native
 * engine per process, resources verified before any load, same model (Qwen3-0.6B, SHA-verified) and same
 * protections. Adds the local conversation journal, the persona the owner chose, and resume.
 */
class ConvApp : Application() {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    val assets by lazy { VoiceAssets(filesDir) { StatFs(filesDir.path).availableBytes } }
    /** App-private conversation history (never exported; excluded from backup: allowBackup=false). */
    val journal by lazy { ConversationJournal(File(filesDir, "conversations")) }
    val personas by lazy { PersonaStore(getSharedPreferences("persona", Context.MODE_PRIVATE)) }
    /** Local documents (NEXUS), app-private; opened off the main thread on first use. */
    val knowledge by lazy { LocalKnowledge(File(filesDir, "nexus")) }
    /** Durable memories, stored ONLY after explicit confirmation (CORE 5da9838 workflow, noBackupFilesDir). */
    val memory by lazy { ConsentedMemory(this) }
    /** EVOL-AUTO-01: local technical telemetry, OFF until the owner enables it (no network, no permission, no text). */
    val diagnostic by lazy { LocalDiagnostic(File(noBackupFilesDir, "telemetry")) }
    /** The store behind the "Diagnostic local" setting (same object; OFF until explicit consent). */
    val telemetry: TelemetryStore get() = diagnostic.store
    /** NEXT-01: catalog models beyond the V1-imported 0.6B (the 1.7B), verified on import. */
    val models by lazy { ModelStore(File(filesDir, "models")) }
    /** Android beta: an explicit owner choice, never inherited from older study/profile settings. */
    var experimental1p7b: Boolean
        get() = getSharedPreferences("model", Context.MODE_PRIVATE).getBoolean("experimental_1p7b", false)
        set(value) { getSharedPreferences("model", Context.MODE_PRIVATE).edit().putBoolean("experimental_1p7b", value).apply() }

    /** Last decision of the model policy (shown with its reasons; never a silent switch). */
    @Volatile var lastChoice: Choice? = null; private set
    fun modelChoice(): Choice {
        val optIn = experimental1p7b
        return ModelPolicy.chooseForAndroidBeta(DeviceState(memoryBudgetBytes(), lowMemory(), thermal(),
            buildSet { if (assets.llmReady()) add(ModelId.QWEN3_0_6B); if (models.verified(ModelId.QWEN3_1_7B)) add(ModelId.QWEN3_1_7B) }, optIn))
    }
    /** Extensions routed to the knowledge base on import (the model / voice files keep their verified importer). */
    fun isDocument(name: String) = name.substringAfterLast('.', "").lowercase() in setOf("txt", "md", "csv", "tsv", "docx", "xml")
    var session: ConvSession? = null; private set
    companion object { /** Marker for "start a new conversation" after the previous engine is released. */ const val NEW_CONVERSATION = "new" }
    @Volatile var previousReleased = true; private set

    fun thermal(): Int = getSystemService(PowerManager::class.java).currentThermalStatus
    fun lowMemory(): Boolean = ActivityManager.MemoryInfo().also { (getSystemService(ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(it) }.lowMemory
    fun memoryBudgetBytes(): Long {
        val info = ActivityManager.MemoryInfo(); (getSystemService(ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(info)
        return if (info.lowMemory) 0L else (info.availMem - info.threshold).coerceAtLeast(0L)
    }
    fun importFolder() = getExternalFilesDir("import")

    fun missing(): List<String> = buildList { if (!assets.llmReady()) add("Modèle de langage (Qwen3-0.6B-Q4_K_M.gguf)") }
    fun optionalMissing(): List<String> = buildList {
        if (assets.sttFile() == null) add("Reconnaissance vocale (ggml-base-q5_1.bin)")
        if (!assets.ttsPresent()) add("Voix Pocket (pocket-fr-6l-alba.zip)")
    }

    /**
     * Starts a session. [resumeId] = a journal conversation to continue (null = new conversation).
     * The visible exchanges come back, and so does the engine context (last exchanges + stated facts).
     */
    fun startSession(resumeId: String? = null): ConvSession {
        session?.let { if (!it.closed) return it }
        check(previousReleased) { "Libération de la session précédente en cours : réessaie dans un instant" }
        check(missing().isEmpty()) { "Ressources manquantes : " + missing().joinToString() }
        val choice = modelChoice().also { lastChoice = it }
        val profile = checkNotNull(choice.profile) { "Chargement refusé : " + choice.reasons.joinToString(" ; ") }
        val context = ConversationContext(personas.load(), confirmedMemories = { q -> runCatching { memory.recallBlock(q) }.getOrDefault("") })
        // One model only: the previous engine is released before any start (previousReleased above).
        val (file, size, sha) = if (profile.model == ModelId.QWEN3_0_6B) checkNotNull(assets.llm.current()).let { Triple(it.file, it.sizeBytes, it.sha256) }
            else Triple(models.file(profile.model), profile.model.bytes, profile.model.sha256)
        val model = ConvLanguageModel(SealedNativeBridge.get(), VerifiedModel({
            val pfd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            object : SourceDescriptor { override val fd = pfd.fd; override fun close() = pfd.close() }
        }, size, sha), ::memoryBudgetBytes, instruction = context::instructionFor,
            small = profile.model.small, threads = profile.threads, maxContext = profile.context, modelLabel = profile.model.label.substringBefore(" "))
        val resume = resumeId?.let { runCatching { journal.read(it) }.getOrNull() }
        return ConvSession(scope, model, context, journal, assets.sttFile(), assets.ttsDir().takeIf { assets.ttsPresent() }, ::thermal, ::lowMemory, resume,
            knowledge = knowledge, memory = memory,
            // Measurements only (no user text, answer or message). A no-op until the owner enabled telemetry.
            telemetry = { e -> if (telemetry.enabled) telemetry.record(TelemetryEvent.turn(System.currentTimeMillis(), e.interrupted,
                ErrorCode.of(e.error), e.firstTextMs, e.llmMs, if (profile.model == ModelId.QWEN3_1_7B) ModelTag.QWEN3_1_7B else ModelTag.QWEN3_0_6B,
                android.os.Debug.getPss(), thermal())) }).also { session = it; scope.launch(Dispatchers.IO) { runCatching { knowledge.open() } }; it.start() }
    }

    fun closeSession() {
        // A-026 (audit run 43627862972, tests f6/h4): closing an ALREADY closed session used to set previousReleased=false
        // while close() returned at once without its callback -> every later start waited forever ("libération en cours").
        val s = session?.takeIf { !it.closed } ?: return
        previousReleased = false
        s.close { previousReleased = true }
    }

    /** Owner-chosen persona: saved, and applied from the next turn of the running session. */
    fun applyPersona(p: PersonaSettings) { personas.save(p); session?.context?.persona = p }
}

/** Persists the owner's persona parameters (CORE identity profile values), app-private. */
class PersonaStore(private val prefs: android.content.SharedPreferences) {
    fun load(): PersonaSettings = runCatching {
        if (!prefs.contains("profile")) return PersonaSettings.PANDORE
        migrateLegacyName()
        PersonaSettings(prefs.getString("profile", PersonaSettings.PANDORE.profileName)!!, prefs.getInt("frankness", 75), prefs.getInt("humour", 60), prefs.getInt("initiative", 100),
            prefs.getBoolean("tutoiement", true), prefs.getBoolean("elegant", true),
            rendering = PersonaSettings.Rendering.valueOf(prefs.getString("rendering", "COMPACT")!!))
    }.getOrDefault(PersonaSettings.PANDORE)

    /** LEGACY (GENESIS 1.2): a profile saved as "Athéna" becomes "Pandore"; the old value is kept in "profile_legacy". */
    private fun migrateLegacyName() {
        val old = prefs.getString("profile", null) ?: return
        if (old !in PersonaSettings.LEGACY_PANDORE_NAMES) return
        prefs.edit().putString("profile_legacy", old).putString("profile", PersonaSettings.PANDORE.profileName).commit()
    }

    fun save(p: PersonaSettings) {
        prefs.edit().putString("profile", p.profileName).putInt("frankness", p.frankness).putInt("humour", p.humour).putInt("initiative", p.initiative)
            .putBoolean("tutoiement", p.tutoiement).putBoolean("elegant", p.elegant).putString("rendering", p.rendering.name).apply()
    }
}
