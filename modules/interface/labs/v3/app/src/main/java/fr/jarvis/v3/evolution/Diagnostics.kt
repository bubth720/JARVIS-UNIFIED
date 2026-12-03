package fr.jarvis.v3.evolution

/**
 * EVOL-AUTO-01 — offline diagnosis of the local telemetry: summary → anomalies → PROPOSALS for human review → report.
 *
 * DIAGNOSTIC ONLY. Nothing here executes, schedules, patches, installs, changes a setting, a permission, a model or a
 * threshold. [Proposal.mayExecute] is a constant `false` (not a constructor parameter): no caller, model output or
 * document can turn a proposal into an action. Thresholds below only DESCRIBE what is anomalous; they never relax or
 * change any protection of the application (native limits, 90 s deadline, thermal and memory guards stay as they are).
 */
data class Summary(
    val events: Int, val turns: Int, val cancelled: Int, val errors: Map<ErrorCode, Int>,
    val firstTokenP50: Long?, val firstTokenP95: Long?, val totalP50: Long?, val totalP95: Long?,
    val pssFirstKb: Long?, val pssLastKb: Long?, val maxThermal: Int?, val minBatteryPct: Int?, val minFreeStorageMb: Long?,
    val crashes: Int, val loadRefusals: Int,
)

enum class Severity { INFO, WARNING, CRITICAL }

data class Anomaly(val code: String, val severity: Severity, val evidence: String)

data class Proposal(
    val code: String, val symptom: String, val evidence: String, val hypothesis: String,
    val proposedChange: String, val test: String, val rollback: String, val risk: String, val confidence: Double,
) {
    /** Never executable (EVOLUTION stays diagnostic; sandbox not qualified). */
    val mayExecute: Boolean get() = false
    val state: String get() = "PROPOSED_FOR_HUMAN_REVIEW"
    init { require(confidence in 0.0..1.0) }
}

object Diagnostics {
    const val VERSION = 1
    /** Descriptive limits (see the issue #37 and FINAL-02 evidence). */
    const val FIRST_TOKEN_P95_MS = 30_000L
    const val TOTAL_P95_MS = 80_000L          // close to the protected 90 s per-turn deadline (unchanged)
    const val PSS_GROWTH_KB = 40L * 1024      // same order as audit h4
    const val CANCEL_RATE = 0.30
    const val ERROR_RATE = 0.10
    const val STORAGE_MB = 500L
    const val BATTERY_PCT = 15
    const val THERMAL_MODERATE = 2            // PowerManager.THERMAL_STATUS_MODERATE

    fun percentile(values: List<Long>, p: Double): Long? = ranked(values.sorted(), p)

    private fun ranked(sorted: List<Long>, p: Double): Long? =
        if (sorted.isEmpty()) null else sorted[Math.ceil(p * sorted.size).toInt().coerceIn(1, sorted.size) - 1]

    private fun percentiles(values: List<Long>, mode: DiagnosticAggregation, onSort: (() -> Unit)?): Pair<Long?, Long?> {
        if (values.isEmpty()) return null to null
        onSort?.invoke()
        val sorted = values.sorted()
        val p50 = ranked(sorted, 0.5)
        val p95 = if (mode == DiagnosticAggregation.SINGLE_SORT) ranked(sorted, 0.95) else {
            onSort?.invoke()
            percentile(values, 0.95)
        }
        return p50 to p95
    }

    fun summarize(events: List<TelemetryEvent>): Summary = summarize(events, DiagnosticAggregation.BASELINE)

    internal fun summarize(events: List<TelemetryEvent>, mode: DiagnosticAggregation, onSort: (() -> Unit)? = null): Summary {
        val turns = events.filter { it.kind in setOf(EventKind.TURN_OK, EventKind.TURN_CANCELLED, EventKind.TURN_ERROR) }
        val ok = turns.filter { it.kind == EventKind.TURN_OK }
        val pss = events.mapNotNull { it.pssKb }
        val (firstP50, firstP95) = percentiles(ok.mapNotNull { it.firstTokenMs }, mode, onSort)
        val (totalP50, totalP95) = percentiles(ok.mapNotNull { it.totalMs }, mode, onSort)
        return Summary(events.size, turns.size, turns.count { it.kind == EventKind.TURN_CANCELLED },
            events.filter { it.error != ErrorCode.NONE }.groupingBy { it.error }.eachCount(),
            firstP50, firstP95, totalP50, totalP95,
            pss.firstOrNull(), pss.lastOrNull(), events.mapNotNull { it.thermal }.maxOrNull(),
            events.mapNotNull { it.batteryPct }.minOrNull(), events.mapNotNull { it.freeStorageMb }.minOrNull(),
            events.count { it.kind == EventKind.APP_CRASH }, events.count { it.kind == EventKind.LOAD_REFUSED })
    }

    /** Missing measurements are never read as "fine": a rule with no data reports nothing and NO_DATA is explicit. */
    fun detect(s: Summary): List<Anomaly> {
        val out = mutableListOf<Anomaly>()
        if (s.turns == 0) out += Anomaly("NO_DATA", Severity.INFO, "aucun tour enregistré : rien ne peut être conclu")
        s.firstTokenP95?.takeIf { it > FIRST_TOKEN_P95_MS }?.let { out += Anomaly("SLOW_FIRST_TOKEN", Severity.WARNING, "1er texte p95 = $it ms > $FIRST_TOKEN_P95_MS ms") }
        s.totalP95?.takeIf { it > TOTAL_P95_MS }?.let { out += Anomaly("NEAR_TURN_DEADLINE", Severity.WARNING, "durée p95 = $it ms > $TOTAL_P95_MS ms (délai protégé : 90 s)") }
        s.errors[ErrorCode.NATIVE_STOPPED]?.let { out += Anomaly("TURN_DEADLINE_HIT", Severity.CRITICAL, "$it tour(s) arrêté(s) par le délai protégé") }
        if (s.turns > 0) {
            val errs = s.errors.filterKeys { it != ErrorCode.NATIVE_STOPPED }.values.sum()
            if (errs.toDouble() / s.turns > ERROR_RATE) out += Anomaly("ERROR_RATE", Severity.WARNING, "$errs erreur(s) sur ${s.turns} tours")
            if (s.cancelled.toDouble() / s.turns > CANCEL_RATE) out += Anomaly("CANCEL_RATE", Severity.INFO, "${s.cancelled} annulation(s) sur ${s.turns} tours")
        }
        if (s.pssFirstKb != null && s.pssLastKb != null && s.pssLastKb - s.pssFirstKb > PSS_GROWTH_KB)
            out += Anomaly("MEMORY_GROWTH", Severity.WARNING, "PSS ${s.pssFirstKb shr 10} → ${s.pssLastKb shr 10} Mio")
        s.maxThermal?.takeIf { it >= THERMAL_MODERATE }?.let { out += Anomaly("THERMAL", Severity.WARNING, "état thermique max = $it") }
        s.minFreeStorageMb?.takeIf { it < STORAGE_MB }?.let { out += Anomaly("LOW_STORAGE", Severity.WARNING, "stockage libre min = $it Mio") }
        s.minBatteryPct?.takeIf { it < BATTERY_PCT }?.let { out += Anomaly("LOW_BATTERY", Severity.INFO, "batterie min = $it %") }
        if (s.crashes > 0) out += Anomaly("APP_CRASH", Severity.CRITICAL, "${s.crashes} arrêt(s) inattendu(s)")
        if (s.loadRefusals > 0) out += Anomaly("LOAD_REFUSED", Severity.INFO, "${s.loadRefusals} chargement(s) refusé(s) par les protections")
        return out
    }

    fun propose(a: List<Anomaly>): List<Proposal> = a.mapNotNull { x ->
        when (x.code) {
            "SLOW_FIRST_TOKEN" -> Proposal(x.code, "Premier texte lent", x.evidence, "Prompt long ou profil trop lourd pour l'appareil",
                "Mesurer le prompt (jetons d'entrée) et comparer ÉCO / PERFORMANCE sur le banc de 44 scénarios", "Banc FR 44 + 1er jeton p50/p95 avant/après",
                "Revenir au profil précédent", "Qualité de réponse si le prompt est réduit", 0.5)
            "NEAR_TURN_DEADLINE", "TURN_DEADLINE_HIT" -> Proposal(x.code, "Tours proches ou au-delà du délai protégé", x.evidence,
                "Débit trop faible pour le modèle choisi", "Repasser en ÉCO ou en PERFORMANCE ; ne jamais allonger le délai de 90 s",
                "Étude ModelStudyTest à paramètres identiques", "Profil ÉCO (0.6B)", "Qualité moindre en ÉCO", 0.6)
            "MEMORY_GROWTH" -> Proposal(x.code, "Mémoire en hausse", x.evidence, "Fuite ou cache non borné",
                "Rejouer l'audit h4 et m sur émulateur, comparer au dernier SHA vert", "Audits h4 / m API 29 et 35", "Dernière APK qualifiée", "Faux positif dû au bruit PSS", 0.4)
            "ERROR_RATE" -> Proposal(x.code, "Erreurs fréquentes", x.evidence, "Composant défaillant (codes listés)",
                "Reproduire le code d'erreur dominant en test instrumenté", "Campagne V3 API 29/35", "Dernière APK qualifiée", "Aucun en lecture seule", 0.4)
            "THERMAL" -> Proposal(x.code, "Chauffe", x.evidence, "Charge soutenue", "Conserver la protection : ÉCO seul au-delà de MODÉRÉ (déjà appliqué)",
                "Protocole téléphone A10 / B4", "—", "—", 0.5)
            "APP_CRASH" -> Proposal(x.code, "Arrêt inattendu", x.evidence, "Exception non gérée", "Collecter la trace localement avec accord, puis reproduire",
                "Test instrumenté de non-régression", "Dernière APK qualifiée", "La trace peut contenir du contexte : export volontaire seulement", 0.3)
            "LOW_STORAGE" -> Proposal(x.code, "Stockage faible", x.evidence, "Modèles et journal volumineux", "Proposer à l'utilisateur de libérer de l'espace",
                "Audit t_storageFull", "—", "—", 0.6)
            else -> null
        }
    }

    /** Readable French report: numbers and codes only (never conversation text). */
    fun report(s: Summary, a: List<Anomaly>, p: List<Proposal>): String = buildString {
        appendLine("JARVIS — diagnostic local (EVOLUTION, lecture seule, v$VERSION)")
        appendLine("Événements : ${s.events} · tours : ${s.turns} · annulés : ${s.cancelled} · arrêts inattendus : ${s.crashes}")
        appendLine("1er texte p50/p95 : ${s.firstTokenP50 ?: "—"} / ${s.firstTokenP95 ?: "—"} ms · durée p50/p95 : ${s.totalP50 ?: "—"} / ${s.totalP95 ?: "—"} ms")
        appendLine("Erreurs : " + (s.errors.entries.joinToString { "${it.key}=${it.value}" }.ifEmpty { "aucune" }))
        appendLine(if (a.isEmpty()) "Aucune anomalie détectée." else "Anomalies :")
        a.forEach { appendLine(" - [${it.severity}] ${it.code} : ${it.evidence}") }
        p.forEach { appendLine(" → Proposition ${it.code} (confiance ${"%.0f".format(it.confidence * 100)} %, non exécutable) : ${it.proposedChange}") }
        appendLine("Aucune action n'est appliquée automatiquement.")
    }
}

/** Low-frequency, battery/thermal-aware gate: diagnosis only when the device can afford it. */
object DiagnosticGate {
    const val MIN_INTERVAL_MS = 6L * 3600 * 1000
    fun mayRun(nowMs: Long, lastRunMs: Long?, charging: Boolean, batteryPct: Int?, thermal: Int?): Boolean =
        blockReason(nowMs, lastRunMs, charging, batteryPct, thermal) == null

    /** Why a diagnosis may not run now (null = allowed). Unknown thermal or battery state = not allowed. */
    fun blockReason(nowMs: Long, lastRunMs: Long?, charging: Boolean, batteryPct: Int?, thermal: Int?): String? = when {
        lastRunMs != null && nowMs - lastRunMs < MIN_INTERVAL_MS -> "dernière analyse il y a moins de 6 h"
        thermal == null -> "état thermique inconnu"
        thermal >= Diagnostics.THERMAL_MODERATE -> "appareil chaud (état thermique $thermal)"
        !charging && batteryPct == null -> "niveau de batterie inconnu"
        !charging && batteryPct!! < 30 -> "batterie à $batteryPct % (30 % minimum hors charge)"
        else -> null
    }
}

/** Future interfaces (EVOL-AUTO-03/04). Only the not-qualified implementations exist; nothing can run a proposal. */
enum class SandboxVerdict { SANDBOX_NOT_QUALIFIED }
interface IsolatedTestRunner { fun evaluate(p: Proposal): SandboxVerdict }
object NotQualifiedSandbox : IsolatedTestRunner { override fun evaluate(p: Proposal) = SandboxVerdict.SANDBOX_NOT_QUALIFIED }
/** A rollback is only DESCRIBED (last qualified APK by SHA-256); installing it remains an owner action. */
data class RollbackPlan(val lastQualifiedApkSha256: String, val note: String = "Réinstallation manuelle par le propriétaire uniquement") {
    init { require(lastQualifiedApkSha256.matches(Regex("[0-9a-f]{64}"))) }
}
