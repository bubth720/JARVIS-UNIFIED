package fr.jarvis.v3.evolution

import java.io.File
import java.io.FileOutputStream

/**
 * EVOL-AUTO-01 (issue #37) — strictly local, passive, technical telemetry. OFF by default.
 *
 * Privacy by construction: an event has NO free-text field. Only closed enums and bounded numbers exist, so no
 * conversation text, document, audio, file name or error message can be stored, even by mistake. Errors are mapped to
 * a closed [ErrorCode]; the original message is never kept. No network, no permission, no background service: the
 * store is a small append-only file under noBackupFilesDir, written only when the owner enabled it.
 */
enum class EventKind { TURN_OK, TURN_CANCELLED, TURN_ERROR, MODEL_LOADED, MODEL_RELEASED, LOAD_REFUSED, APP_CRASH, GUARD }

/** Closed error taxonomy (the message itself is never stored). */
enum class ErrorCode { NONE, NATIVE_STOPPED, STREAM_ERROR, EMPTY_ANSWER, TTS_FAILED, STT_FAILED, CORE_REFUSED, THERMAL_GUARD, MEMORY_GUARD, STORAGE_FULL, RELEASE_FAILED, OTHER;
    companion object {
        /** Maps an error message to a code by fixed known markers; the text is discarded right after. */
        fun of(message: String?): ErrorCode = when {
            message == null -> NONE
            message.contains("Calcul natif arrêté") -> NATIVE_STOPPED
            message.contains("STREAM_ERROR") -> STREAM_ERROR
            message.contains("réponse vide") -> EMPTY_ANSWER
            message.startsWith("TTS") || message.contains("Synthèse vocale") -> TTS_FAILED
            message.startsWith("Micro") || message.contains("Reconnaissance") -> STT_FAILED
            message.contains("CORE a refusé") -> CORE_REFUSED
            message.contains("thermique") -> THERMAL_GUARD
            message.contains("mémoire") -> MEMORY_GUARD
            message.contains("ENOSPC") || message.contains("espace") -> STORAGE_FULL
            else -> OTHER
        }
    }
}

/** Models a telemetry event may name (closed: never a path or a user-chosen string). */
enum class ModelTag { QWEN3_0_6B, QWEN3_1_7B, UNKNOWN }

data class TelemetryEvent(
    val tMs: Long,
    val kind: EventKind,
    val error: ErrorCode = ErrorCode.NONE,
    val model: ModelTag = ModelTag.UNKNOWN,
    val firstTokenMs: Long? = null,
    val totalMs: Long? = null,
    val pssKb: Long? = null,
    val thermal: Int? = null,
    val batteryPct: Int? = null,
    val freeStorageMb: Long? = null,
) {
    init {
        require(tMs >= 0)
        firstTokenMs?.let { require(it in 0..MAX_MS) }; totalMs?.let { require(it in 0..MAX_MS) }
        pssKb?.let { require(it in 0..64L * 1024 * 1024) }; thermal?.let { require(it in 0..6) }
        batteryPct?.let { require(it in 0..100) }; freeStorageMb?.let { require(it in 0..16L * 1024 * 1024) }
    }

    /** One JSON line with a closed set of keys; null fields are omitted. */
    fun toJson(): String = buildString {
        append("{\"t\":").append(tMs).append(",\"k\":\"").append(kind.name).append('"')
        if (error != ErrorCode.NONE) append(",\"e\":\"").append(error.name).append('"')
        if (model != ModelTag.UNKNOWN) append(",\"m\":\"").append(model.name).append('"')
        firstTokenMs?.let { append(",\"ft\":").append(it) }; totalMs?.let { append(",\"tt\":").append(it) }
        pssKb?.let { append(",\"pss\":").append(it) }; thermal?.let { append(",\"th\":").append(it) }
        batteryPct?.let { append(",\"bat\":").append(it) }; freeStorageMb?.let { append(",\"st\":").append(it) }
        append('}')
    }

    companion object {
        /**
         * A finished conversation turn, from its MEASUREMENTS only: the user text, the answer and the error message are
         * not parameters (the message is reduced to a closed code before this call). Negative "not measured" values are
         * stored as absent, never as zero.
         */
        fun turn(tMs: Long, interrupted: Boolean, error: ErrorCode, firstTextMs: Long, llmMs: Long, model: ModelTag, pssKb: Long?, thermal: Int?) =
            TelemetryEvent(tMs, when { interrupted -> EventKind.TURN_CANCELLED; error != ErrorCode.NONE -> EventKind.TURN_ERROR; else -> EventKind.TURN_OK },
                if (interrupted) ErrorCode.NONE else error, model, firstTextMs.takeIf { it in 0..MAX_MS }, llmMs.takeIf { it in 0..MAX_MS },
                pssKb?.takeIf { it in 0..64L * 1024 * 1024 }, thermal?.takeIf { it in 0..6 })

        const val MAX_MS = 24L * 3600 * 1000
        private val LINE = Regex("^\\{(\"[a-z]{1,3}\":(\"[A-Z0-9_]{1,32}\"|-?[0-9]{1,15}))(,\"[a-z]{1,3}\":(\"[A-Z0-9_]{1,32}\"|-?[0-9]{1,15}))*\\}$")
        private val FIELD = Regex("\"([a-z]{1,3})\":(\"([A-Z0-9_]{1,32})\"|(-?[0-9]{1,15}))")
        private val KEYS = setOf("t", "k", "e", "m", "ft", "tt", "pss", "th", "bat", "st")

        /** Strict parse: any unknown key, string value outside the enums, or malformed line is rejected (null). */
        fun parse(line: String): TelemetryEvent? = runCatching {
            if (line.length > 400 || !LINE.matches(line)) return null
            val f = HashMap<String, String>()
            for (m in FIELD.findAll(line)) {
                val key = m.groupValues[1]; if (key !in KEYS || key in f) return null
                f[key] = m.groupValues[3].ifEmpty { m.groupValues[4] }
            }
            TelemetryEvent(f.getValue("t").toLong(), EventKind.valueOf(f.getValue("k")),
                f["e"]?.let { ErrorCode.valueOf(it) } ?: ErrorCode.NONE, f["m"]?.let { ModelTag.valueOf(it) } ?: ModelTag.UNKNOWN,
                f["ft"]?.toLong(), f["tt"]?.toLong(), f["pss"]?.toLong(), f["th"]?.toInt(), f["bat"]?.toInt(), f["st"]?.toLong())
        }.getOrNull()
    }
}

/**
 * Append-only local store. Disabled by default: [record] does nothing (no file, no I/O) until [enable] is called by
 * an explicit owner choice. Bounded: at most [maxEvents] events and [maxBytes] bytes, older than [retentionMs]
 * dropped. [deleteAll] removes everything and verifies it on disk.
 */
class TelemetryStore(
    private val dir: File,
    private val clock: () -> Long = System::currentTimeMillis,
    val maxEvents: Int = 2_000,
    val maxBytes: Long = 256L * 1024,
    val retentionMs: Long = 14L * 24 * 3600 * 1000,
) {
    private val file get() = File(dir, "telemetry.jsonl")
    private val consent get() = File(dir, "consent")

    val enabled: Boolean get() = consent.isFile

    /** Owner consent (explicit action only). */
    @Synchronized fun enable() { dir.mkdirs(); consent.writeText("1") }

    /** Consent withdrawn: telemetry stops AND everything recorded is deleted. */
    @Synchronized fun disable(): Boolean { consent.delete(); return deleteAll() }

    @Synchronized fun record(e: TelemetryEvent): Boolean {
        if (!enabled) return false
        return runCatching {
            FileOutputStream(file, true).use { it.write((e.toJson() + "\n").toByteArray(Charsets.US_ASCII)) }
            if (file.length() > maxBytes || lineCount() > maxEvents) compact()
            true
        }.getOrDefault(false)   // telemetry must never disturb a conversation
    }

    /** Valid events inside the retention window, oldest first, plus the number of rejected lines. */
    @Synchronized fun read(): Pair<List<TelemetryEvent>, Int> {
        if (!file.isFile) return emptyList<TelemetryEvent>() to 0
        val now = clock(); var rejected = 0
        val events = file.readLines(Charsets.US_ASCII).mapNotNull { l -> TelemetryEvent.parse(l).also { if (it == null && l.isNotBlank()) rejected++ } }
            .filter { now - it.tMs <= retentionMs }
        return events to rejected
    }

    @Synchronized fun deleteAll(): Boolean { file.delete(); return !file.exists() }

    private fun lineCount() = file.useLines { s -> s.count() }

    /** Keeps the newest events within both quotas (half of each, so compaction stays rare). */
    private fun compact() {
        val keep = read().first.takeLast(maxEvents / 2).map { it.toJson() }.toMutableList()
        while (keep.isNotEmpty() && keep.sumOf { it.length + 1L } > maxBytes / 2) keep.removeAt(0)
        val tmp = File(dir, "telemetry.jsonl.part")
        tmp.writeText(keep.joinToString("") { "$it\n" }, Charsets.US_ASCII)
        if (!tmp.renameTo(file)) { tmp.delete() }
    }
}
