package fr.jarvis.v3.evolution

internal enum class DiagnosticAggregation { BASELINE, SINGLE_SORT }

/**
 * EVOLUTION pilot: one fixed optimization of local report aggregation, not a general sandbox.
 * Synthetic, bounded inputs only. No file, network, or conversation input. The deterministic work
 * measure is sort invocations, not wall-clock milliseconds or model performance.
 */
object DiagnosticOptimization {
    sealed class Result {
        data class Applied(val scenarios: Int, val baselineSorts: Int, val candidateSorts: Int) : Result()
        data class Blocked(val reason: String) : Result()
    }

    internal fun evaluate(): Result {
        return try {
            var baselineSorts = 0
            var candidateSorts = 0
            val fixtures = syntheticCases()
            for (events in fixtures) {
                val baseline = Diagnostics.summarize(events, DiagnosticAggregation.BASELINE) { baselineSorts++ }
                val candidate = Diagnostics.summarize(events, DiagnosticAggregation.SINGLE_SORT) { candidateSorts++ }
                if (candidate != baseline) return Result.Blocked("résultat différent du calcul de référence")
            }
            if (candidateSorts >= baselineSorts) Result.Blocked("aucune réduction du nombre de tris")
            else Result.Applied(fixtures.size, baselineSorts, candidateSorts)
        } catch (_: RuntimeException) {
            Result.Blocked("vérification locale interrompue ; réglage inchangé")
        }
    }

    private fun syntheticCases(): List<List<TelemetryEvent>> {
        fun ok(i: Int, first: Long?, total: Long?) =
            TelemetryEvent(i.toLong(), EventKind.TURN_OK, firstTokenMs = first, totalMs = total)

        return listOf(
            emptyList(),
            listOf(ok(0, null, null), TelemetryEvent(1, EventKind.TURN_CANCELLED)),
            listOf(ok(0, 0, TelemetryEvent.MAX_MS), TelemetryEvent(1, EventKind.TURN_ERROR, ErrorCode.NATIVE_STOPPED)),
            listOf(ok(0, null, 2), ok(1, 200, null), ok(2, 10, 2), ok(3, 10, 0)),
            List(2_000) { i -> ok(i, ((2_000 - i) % 103).toLong(), ((i * 17) % 151).toLong()) },
        )
    }
}
