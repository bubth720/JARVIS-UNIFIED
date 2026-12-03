package fr.jarvis.v3.evolution

import java.io.File

/**
 * FINAL-04A / EVOL-AUTO-01B (issue #42) — the owner-facing "Diagnostic local" setting.
 *
 * Consent is EXPLICIT and LOCAL: the only way to turn telemetry on is [enable] with `ownerConfirmed = true`, called
 * by the confirmation button of the Command Center. Nothing here enables it implicitly: no preference migration, no
 * default, no restart path (the consent file lives in noBackupFilesDir, and allowBackup=false, so a reinstall starts
 * OFF). [disableAndErase] stops recording and deletes every diagnostic file, then verifies the directory on disk.
 * Every failure (full storage, permission, corrupt file) returns a result: it never throws into the conversation.
 * [analyze] runs only when [DiagnosticGate] allows it; its proposals stay non-executable (mayExecute = false).
 */
class LocalDiagnostic(private val dir: File, private val clock: () -> Long = System::currentTimeMillis) {
    val store = TelemetryStore(dir, clock)
    private val lastRunFile get() = File(dir, "last-analysis")
    @Volatile private var aggregation = DiagnosticAggregation.BASELINE

    val optimizationActive: Boolean get() = store.enabled && aggregation == DiagnosticAggregation.SINGLE_SORT

    /** Fixed experiment only; never executes a diagnostic proposal or passes real telemetry to the test. */
    @Synchronized
    fun testAndApplyOptimization(ownerConfirmed: Boolean, charging: Boolean, batteryPct: Int?, thermal: Int?): DiagnosticOptimization.Result {
        if (!ownerConfirmed) return DiagnosticOptimization.Result.Blocked("accord explicite requis")
        if (!store.enabled) return DiagnosticOptimization.Result.Blocked("diagnostic local désactivé")
        DiagnosticGate.blockReason(clock(), null, charging, batteryPct, thermal)?.let {
            return DiagnosticOptimization.Result.Blocked(it)
        }
        if (optimizationActive) return DiagnosticOptimization.Result.Blocked("déjà appliquée pour cette session")
        val verified = DiagnosticOptimization.evaluate()
        if (verified is DiagnosticOptimization.Result.Applied) aggregation = DiagnosticAggregation.SINGLE_SORT
        return verified
    }

    @Synchronized
    fun rollbackOptimization() {
        aggregation = DiagnosticAggregation.BASELINE
    }

    data class Status(val enabled: Boolean, val events: Int, val rejectedLines: Int, val bytes: Long, val lastAnalysisMs: Long?) {
        val noData: Boolean get() = events == 0
    }

    sealed class Outcome {
        data class Ok(val status: Status) : Outcome()
        data class Failed(val reason: String) : Outcome()
    }

    sealed class Analysis {
        data class Blocked(val reason: String) : Analysis()
        data class Done(val summary: Summary, val anomalies: List<Anomaly>, val proposals: List<Proposal>, val report: String) : Analysis()
    }

    fun status(): Status = runCatching {
        val (events, rejected) = store.read()
        Status(store.enabled, events.size, rejected, File(dir, "telemetry.jsonl").takeIf { it.isFile }?.length() ?: 0L,
            lastRunFile.takeIf { it.isFile }?.readText()?.trim()?.toLongOrNull())
    }.getOrElse { Status(store.enabled, 0, 0, 0L, null) }

    /** Turns recording on ONLY with the owner's explicit confirmation. */
    fun enable(ownerConfirmed: Boolean): Outcome {
        if (!ownerConfirmed) return Outcome.Failed("consentement explicite requis")
        return runCatching { store.enable(); check(store.enabled) { "consentement non enregistré" }; Outcome.Ok(status()) }
            .getOrElse { Outcome.Failed("activation impossible : ${it.javaClass.simpleName}") }   // e.g. storage full: stays OFF
    }

    /** Stops recording and erases every diagnostic file; Ok only if nothing remains on disk. */
    @Synchronized
    fun disableAndErase(): Outcome = runCatching {
        rollbackOptimization()
        store.disable()
        lastRunFile.delete()
        File(dir, "telemetry.jsonl.part").delete()
        val left = remaining()
        if (left.isEmpty() && !store.enabled) Outcome.Ok(status()) else Outcome.Failed("fichiers restants : ${left.joinToString()}")
    }.getOrElse { Outcome.Failed("effacement incomplet : ${it.javaClass.simpleName}") }

    /** Diagnostic files still present (the directory itself may stay, empty). */
    fun remaining(): List<String> = dir.listFiles()?.filter { it.isFile }?.map { it.name }?.sorted().orEmpty()

    /** On demand, only when the gate allows it (never while hot, low on battery or too often). */
    fun analyze(charging: Boolean, batteryPct: Int?, thermal: Int?): Analysis {
        if (!store.enabled) return Analysis.Blocked("diagnostic local désactivé")
        val now = clock()
        DiagnosticGate.blockReason(now, status().lastAnalysisMs, charging, batteryPct, thermal)?.let { return Analysis.Blocked(it) }
        val events = runCatching { store.read().first }.getOrDefault(emptyList())
        val summary = if (!optimizationActive) Diagnostics.summarize(events) else try {
            Diagnostics.summarize(events, DiagnosticAggregation.SINGLE_SORT)
        } catch (_: RuntimeException) {
            rollbackOptimization()
            Diagnostics.summarize(events)
        }
        val anomalies = Diagnostics.detect(summary)
        val proposals = Diagnostics.propose(anomalies)
        runCatching { lastRunFile.writeText(now.toString()) }
        return Analysis.Done(summary, anomalies, proposals, Diagnostics.report(summary, anomalies, proposals))
    }
}
