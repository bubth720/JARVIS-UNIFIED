package fr.jarvis.v3.evolution

import java.io.File
import java.nio.file.Files
import org.junit.Assert.*
import org.junit.Test

class LocalDiagnosticTest {
    private fun dir(): File = Files.createTempDirectory("diag").toFile()
    private val h = 3600_000L

    @Test fun offByDefaultAndNoImplicitActivation() {
        val d = dir(); val ld = LocalDiagnostic(d)
        assertFalse(ld.status().enabled); assertTrue(ld.status().noData)
        assertTrue(ld.enable(ownerConfirmed = false) is LocalDiagnostic.Outcome.Failed)
        assertFalse(ld.status().enabled); assertTrue(ld.remaining().isEmpty())
        // A "restart" (new instance on the same directory) keeps OFF.
        assertFalse(LocalDiagnostic(d).status().enabled)
    }

    @Test fun consentPersistsAcrossRestartAndEraseIsVerified() {
        val d = dir(); var now = 10 * h
        val ld = LocalDiagnostic(d) { now }
        assertTrue(ld.enable(true) is LocalDiagnostic.Outcome.Ok)
        ld.store.record(TelemetryEvent(now, EventKind.TURN_OK, firstTokenMs = 10, totalMs = 20))
        val restarted = LocalDiagnostic(d) { now }
        assertTrue(restarted.status().enabled); assertEquals(1, restarted.status().events)
        assertTrue(restarted.analyze(charging = true, batteryPct = 80, thermal = 0) is LocalDiagnostic.Analysis.Done)
        assertNotNull(restarted.status().lastAnalysisMs)
        val o = restarted.disableAndErase()
        assertTrue(o is LocalDiagnostic.Outcome.Ok)
        assertEquals(emptyList<String>(), restarted.remaining())
        assertFalse(LocalDiagnostic(d).status().enabled)
        assertFalse(restarted.store.record(TelemetryEvent(now, EventKind.TURN_OK)))   // nothing written after OFF
        assertEquals(emptyList<String>(), restarted.remaining())
    }

    @Test fun analysisRespectsTheGateAndIsNeverExecutable() {
        val d = dir(); var now = 100 * h
        val ld = LocalDiagnostic(d) { now }
        assertEquals("diagnostic local désactivé", (ld.analyze(true, 90, 0) as LocalDiagnostic.Analysis.Blocked).reason)
        ld.enable(true)
        assertTrue((ld.analyze(true, 90, 2) as LocalDiagnostic.Analysis.Blocked).reason.contains("chaud"))
        assertTrue((ld.analyze(true, 90, null) as LocalDiagnostic.Analysis.Blocked).reason.contains("thermique inconnu"))
        assertTrue((ld.analyze(false, 20, 0) as LocalDiagnostic.Analysis.Blocked).reason.contains("batterie"))
        assertTrue((ld.analyze(false, null, 0) as LocalDiagnostic.Analysis.Blocked).reason.contains("inconnu"))
        val done = ld.analyze(false, 60, 0) as LocalDiagnostic.Analysis.Done
        assertEquals(listOf("NO_DATA"), done.anomalies.map { it.code })   // no data is never "healthy"
        assertTrue((ld.analyze(true, 90, 0) as LocalDiagnostic.Analysis.Blocked).reason.contains("6 h"))
        now += 7 * h
        repeat(5) { ld.store.record(TelemetryEvent(now, EventKind.TURN_ERROR, ErrorCode.NATIVE_STOPPED)) }
        val r = ld.analyze(true, 90, 0) as LocalDiagnostic.Analysis.Done
        assertTrue(r.proposals.isNotEmpty() && r.proposals.all { !it.mayExecute })
        assertTrue(r.report.contains("Aucune action n'est appliquée automatiquement."))
    }

    @Test fun corruptAndForeignLinesAreRejectedNotTrusted() {
        val d = dir(); val ld = LocalDiagnostic(d); ld.enable(true)
        ld.store.record(TelemetryEvent(System.currentTimeMillis(), EventKind.TURN_OK, firstTokenMs = 5))
        File(d, "telemetry.jsonl").appendText("{\"t\":1,\"k\":\"TURN_OK\",\"text\":\"Bonjour Thomas\"}\n\u0000garbage\n")
        val st = ld.status()
        assertEquals(1, st.events); assertEquals(2, st.rejectedLines)
        assertTrue(ld.disableAndErase() is LocalDiagnostic.Outcome.Ok)
    }

    @Test fun storageFailureNeverThrowsAndStaysOff() {
        val parent = dir(); val blocker = File(parent, "telemetry").apply { writeText("not a directory") }
        val ld = LocalDiagnostic(blocker)                 // the directory cannot be created (a file is in the way)
        val o = ld.enable(true)
        assertTrue(o is LocalDiagnostic.Outcome.Failed)
        assertFalse(ld.status().enabled)
        assertFalse(ld.store.record(TelemetryEvent(1, EventKind.TURN_OK)))
        assertTrue(ld.analyze(true, 90, 0) is LocalDiagnostic.Analysis.Blocked)
    }

    @Test fun gateReasonsAreExplicit() {
        assertNull(DiagnosticGate.blockReason(10 * h, null, true, null, 0))
        assertNotNull(DiagnosticGate.blockReason(10 * h, 9 * h, true, 90, 0))
        assertNotNull(DiagnosticGate.blockReason(10 * h, null, false, 29, 0))
        assertNull(DiagnosticGate.blockReason(10 * h, null, false, 30, 1))
        assertNotNull(DiagnosticGate.blockReason(10 * h, null, true, 90, 4))
    }
}
