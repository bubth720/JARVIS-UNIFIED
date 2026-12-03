package fr.jarvis.v3.evolution

import java.io.File
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class DiagnosticOptimizationTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun syntheticSandboxPreservesResultsAndHalvesSorts() {
        val result = DiagnosticOptimization.evaluate() as DiagnosticOptimization.Result.Applied
        assertEquals(5, result.scenarios)
        assertEquals(12, result.baselineSorts)
        assertEquals(6, result.candidateSorts)
    }

    @Test fun onlyExplicitConsentAndSafeDeviceStatePermitTheTrial() {
        val dir = folder.newFolder()
        val diagnostic = LocalDiagnostic(dir)
        assertTrue(diagnostic.testAndApplyOptimization(true, true, 80, 0) is DiagnosticOptimization.Result.Blocked)
        assertTrue(diagnostic.remaining().isEmpty())
        assertFalse(diagnostic.optimizationActive)
        assertTrue(diagnostic.enable(true) is LocalDiagnostic.Outcome.Ok)
        val before = diagnostic.remaining()
        assertTrue(diagnostic.testAndApplyOptimization(false, true, 80, 0) is DiagnosticOptimization.Result.Blocked)
        assertTrue(diagnostic.testAndApplyOptimization(true, true, 80, 2) is DiagnosticOptimization.Result.Blocked)
        assertTrue(diagnostic.testAndApplyOptimization(true, true, 80, null) is DiagnosticOptimization.Result.Blocked)
        assertTrue(diagnostic.testAndApplyOptimization(true, false, 29, 0) is DiagnosticOptimization.Result.Blocked)
        assertFalse(diagnostic.optimizationActive)
        assertEquals(before, diagnostic.remaining())
    }

    @Test fun verifiedModeWorksOnReportAndRollsBackWithoutFiles() {
        val dir = folder.newFolder()
        var now = 1_000L
        val diagnostic = LocalDiagnostic(dir) { now }
        assertTrue(diagnostic.enable(true) is LocalDiagnostic.Outcome.Ok)
        diagnostic.store.record(TelemetryEvent(now, EventKind.TURN_OK, firstTokenMs = 7, totalMs = 20))
        val before = fileSnapshot(dir)
        assertTrue(diagnostic.testAndApplyOptimization(true, true, 80, 0) is DiagnosticOptimization.Result.Applied)
        assertTrue(diagnostic.optimizationActive)
        assertEquals(before, fileSnapshot(dir))
        val optimized = diagnostic.analyze(true, 80, 0) as LocalDiagnostic.Analysis.Done
        assertEquals(7L, optimized.summary.firstTokenP95)
        assertFalse(LocalDiagnostic(dir).optimizationActive)
        diagnostic.rollbackOptimization()
        assertFalse(diagnostic.optimizationActive)
        now += DiagnosticGate.MIN_INTERVAL_MS
        val baseline = diagnostic.analyze(true, 80, 0) as LocalDiagnostic.Analysis.Done
        assertEquals(optimized, baseline)
        assertTrue(diagnostic.testAndApplyOptimization(true, true, 80, 0) is DiagnosticOptimization.Result.Applied)
        assertTrue(diagnostic.disableAndErase() is LocalDiagnostic.Outcome.Ok)
        assertFalse(diagnostic.optimizationActive)
        assertTrue(diagnostic.remaining().isEmpty())
    }

    private fun fileSnapshot(dir: File): Map<String, List<Byte>> =
        dir.listFiles().orEmpty().associate { it.name to it.readBytes().toList() }
}
