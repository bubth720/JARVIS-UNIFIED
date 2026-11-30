package fr.jarvis.v3.evolution

import java.io.File
import java.nio.file.Files
import org.junit.Assert.*
import org.junit.Test

class EvolutionAuto01Test {
    private fun tmp(): File = Files.createTempDirectory("telemetry").toFile()
    private fun ok(t: Long, ft: Long, tt: Long, pss: Long? = null) = TelemetryEvent(t, EventKind.TURN_OK, model = ModelTag.QWEN3_0_6B, firstTokenMs = ft, totalMs = tt, pssKb = pss)

    @Test fun offByDefaultWritesNothing() {
        val d = tmp(); val s = TelemetryStore(d)
        assertFalse(s.enabled)
        assertFalse(s.record(ok(1, 10, 20)))
        assertTrue(d.listFiles().isNullOrEmpty())
        assertEquals(0, s.read().first.size)
    }

    @Test fun enabledRecordsAndDisableDeletesEverything() {
        val d = tmp(); val s = TelemetryStore(d, clock = { 1000 })
        s.enable(); assertTrue(s.record(ok(900, 10, 20)))
        assertEquals(1, s.read().first.size)
        assertTrue(s.disable())
        assertFalse(s.enabled); assertFalse(File(d, "telemetry.jsonl").exists())
        assertFalse(s.record(ok(950, 10, 20)))
    }

    @Test fun noFreeTextCanBeStored() {
        // The event type has no String field at all; an error message becomes a closed code.
        assertTrue(TelemetryEvent::class.java.declaredFields.none { it.type == String::class.java })
        assertEquals(ErrorCode.NATIVE_STOPPED, ErrorCode.of("Calcul natif arrêté"))
        assertEquals(ErrorCode.OTHER, ErrorCode.of("Mon secret: 1234 rue de Paris"))
        val line = TelemetryEvent(5, EventKind.TURN_ERROR, ErrorCode.of("Mon secret: 1234 rue de Paris")).toJson()
        assertFalse(line.contains("secret")); assertFalse(line.contains("Paris"))
    }

    @Test fun strictParserRejectsInjectedOrUnknownContent() {
        val good = ok(7, 1, 2, 3).toJson()
        assertEquals(ok(7, 1, 2, 3), TelemetryEvent.parse(good))
        for (bad in listOf("""{"t":1,"k":"TURN_OK","txt":"bonjour"}""", """{"t":1,"k":"rm -rf /"}""", """{"t":1,"k":"TURN_OK","t":2}""",
            """{"t":1,"k":"NOPE"}""", """{"t":-1,"k":"TURN_OK"}""", "not json", """{"t":1,"k":"TURN_OK","th":99}"""))
            assertNull(bad, TelemetryEvent.parse(bad))
    }

    @Test fun corruptLinesAreCountedNotTrusted() {
        val d = tmp(); val s = TelemetryStore(d, clock = { 100 }); s.enable()
        s.record(ok(50, 1, 2)); File(d, "telemetry.jsonl").appendText("{\"t\":1,\"k\":\"TURN_OK\",\"note\":\"x\"}\n")
        val (ev, rejected) = s.read()
        assertEquals(1, ev.size); assertEquals(1, rejected)
    }

    @Test fun quotasAndRetentionAreEnforced() {
        val d = tmp(); var now = 0L
        val s = TelemetryStore(d, clock = { now }, maxEvents = 50, maxBytes = 4096, retentionMs = 1000)
        s.enable()
        repeat(500) { now = it.toLong(); s.record(ok(now, 10, 20)) }
        assertTrue(File(d, "telemetry.jsonl").length() <= 4096)
        assertTrue(s.read().first.size <= 50)
        now = 10_000
        assertEquals(0, s.read().first.size)   // all older than retention
    }

    @Test fun anomaliesFromFinal02LikeData() {
        val ev = (0 until 20).map { ok(it.toLong(), 46_000, 59_000, 1_263_000L + it * 4_000) } +
            TelemetryEvent(30, EventKind.TURN_ERROR, ErrorCode.NATIVE_STOPPED) + TelemetryEvent(31, EventKind.TURN_CANCELLED)
        val s = Diagnostics.summarize(ev)
        val codes = Diagnostics.detect(s).map { it.code }.toSet()
        assertTrue(codes.containsAll(setOf("SLOW_FIRST_TOKEN", "TURN_DEADLINE_HIT", "MEMORY_GROWTH")))
        assertFalse("NEAR_TURN_DEADLINE" in codes)   // p95 59 s < 80 s
        val p = Diagnostics.propose(Diagnostics.detect(s))
        assertTrue(p.isNotEmpty()); assertTrue(p.all { !it.mayExecute && it.state == "PROPOSED_FOR_HUMAN_REVIEW" })
        assertTrue(p.none { it.proposedChange.contains("allonger") && !it.proposedChange.contains("jamais") })
        val r = Diagnostics.report(s, Diagnostics.detect(s), p)
        assertTrue(r.contains("non exécutable")); assertTrue(r.contains("Aucune action n'est appliquée automatiquement."))
    }

    @Test fun missingDataIsNeverReadAsHealthy() {
        val s = Diagnostics.summarize(emptyList())
        assertEquals(listOf("NO_DATA"), Diagnostics.detect(s).map { it.code })
        assertNull(s.firstTokenP95)
    }

    @Test fun percentilesAreNearestRank() {
        assertEquals(50L, Diagnostics.percentile((1L..100L).toList(), 0.5))
        assertEquals(95L, Diagnostics.percentile((1L..100L).toList(), 0.95))
        assertNull(Diagnostics.percentile(emptyList(), 0.5))
    }

    @Test fun gateRunsRarelyAndOnlyWhenTheDeviceCanAffordIt() {
        val h = 3600_000L
        assertTrue(DiagnosticGate.mayRun(10 * h, null, charging = true, batteryPct = 50, thermal = 0))
        assertFalse(DiagnosticGate.mayRun(10 * h, 9 * h, true, 50, 0))            // < 6 h since last run
        assertFalse(DiagnosticGate.mayRun(10 * h, null, false, 20, 0))            // low battery, not charging
        assertFalse(DiagnosticGate.mayRun(10 * h, null, true, 80, 2))             // thermal MODERATE
        assertFalse(DiagnosticGate.mayRun(10 * h, null, true, 80, null))          // unknown thermal
        assertFalse(DiagnosticGate.mayRun(10 * h, null, false, null, 0))          // unknown battery
    }

    @Test fun sandboxIsNotQualifiedAndRollbackIsOnlyAPlan() {
        val p = Diagnostics.propose(listOf(Anomaly("APP_CRASH", Severity.CRITICAL, "1"))).single()
        assertEquals(SandboxVerdict.SANDBOX_NOT_QUALIFIED, NotQualifiedSandbox.evaluate(p))
        assertEquals(1, SandboxVerdict.entries.size)
        RollbackPlan("da766bec0d74c928fe7b6557cb6c173c89637c2f97573a2064224958aa3ef79f")
        assertThrows(IllegalArgumentException::class.java) { RollbackPlan("not-a-sha") }
    }

    @Test fun proposalHasNoWayToBecomeExecutable() {
        assertTrue(Proposal::class.java.declaredFields.none { it.name == "mayExecute" })   // computed constant, not stored
        assertTrue(Proposal::class.java.constructors.all { c -> c.parameterTypes.none { it == Boolean::class.javaPrimitiveType } })
    }

    @Test fun turnMappingKeepsMeasurementsOnlyAndNeverFakesZero() {
        val c = TelemetryEvent.turn(1, interrupted = true, error = ErrorCode.OTHER, firstTextMs = -1, llmMs = 800, model = ModelTag.QWEN3_0_6B, pssKb = null, thermal = 0)
        assertEquals(EventKind.TURN_CANCELLED, c.kind); assertEquals(ErrorCode.NONE, c.error); assertNull(c.firstTokenMs)
        val e = TelemetryEvent.turn(2, false, ErrorCode.of("Calcul natif arrêté"), 46_000, 90_000, ModelTag.QWEN3_1_7B, 1_263_074, 1)
        assertEquals(EventKind.TURN_ERROR, e.kind); assertEquals(ErrorCode.NATIVE_STOPPED, e.error)
        assertEquals(EventKind.TURN_OK, TelemetryEvent.turn(3, false, ErrorCode.NONE, 10, 20, ModelTag.QWEN3_0_6B, 1, 99).kind)
        assertNull(TelemetryEvent.turn(3, false, ErrorCode.NONE, 10, 20, ModelTag.QWEN3_0_6B, 1, 99).thermal)   // out of range -> absent
    }
}
