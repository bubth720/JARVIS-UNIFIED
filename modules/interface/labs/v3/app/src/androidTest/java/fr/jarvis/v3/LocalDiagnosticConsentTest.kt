package fr.jarvis.v3

import android.os.Debug
import android.os.SystemClock
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Configurator
import androidx.test.uiautomator.Direction
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import fr.jarvis.v1.Phase
import fr.jarvis.v3.conv.ConvApp
import fr.jarvis.v3.evolution.EventKind
import fr.jarvis.v3.evolution.LocalDiagnostic
import fr.jarvis.v3.evolution.TelemetryEvent
import fr.jarvis.v3.model.CommandModule
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters

/**
 * FINAL-04A (issue #42) on the INSTALLED app (emulator, after the unchanged V3 campaign): the "Diagnostic local"
 * setting of the Command Center, driven through the real UI.
 *  t1 OFF before consent, zero diagnostic file;
 *  t2 cancel keeps OFF; explicit consent → ON; a real conversation turn records technical events only (no text);
 *     analysis on demand with non-executable proposals; consent survives an activity restart; "Désactiver et effacer"
 *     → OFF and zero file, and the next turn writes nothing;
 *  t3 quotas, corruption, unwritable storage, gate (thermal / battery) and recording cost, on isolated directories;
 *  t4 the app ends OFF with no diagnostic file.
 * Results are written to files/diag-consent.json for the evidence.
 */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class LocalDiagnosticConsentTest {
    private val inst get() = InstrumentationRegistry.getInstrumentation()
    private val ctx get() = inst.targetContext
    private val app get() = ctx.applicationContext as ConvApp
    private val ui get() = V3Runtime.ui
    private val dev get() = UiDevice.getInstance(inst)
    private val diagDir get() = File(ctx.noBackupFilesDir, "telemetry")
    private fun <T> main(block: () -> T): T = runBlocking(Dispatchers.Main) { block() }
    private fun files(): List<String> = diagDir.listFiles()?.filter { it.isFile }?.map { it.name }?.sorted().orEmpty()
    private fun evidence(key: String, v: Any) {
        val f = File(ctx.filesDir, "diag-consent.json")
        val o = if (f.isFile) JSONObject(f.readText()) else JSONObject().put("sdk", android.os.Build.VERSION.SDK_INT)
        f.writeText(o.put(key, v).toString(2))
    }
    private fun waitUntil(ms: Long, what: String, ok: () -> Boolean) {
        val t0 = SystemClock.elapsedRealtime()
        while (!main(ok)) { if (SystemClock.elapsedRealtime() - t0 > ms) fail("Timeout: $what"); Thread.sleep(100) }
    }
    private fun obj(res: String, ms: Long = 20_000): UiObject2 = requireNotNull(dev.wait(Until.findObject(By.res(res)), ms)) { "element '$res' not shown" }
    private fun tap(res: String) {
        repeat(3) { attempt -> try { obj(res).click(); return } catch (e: androidx.test.uiautomator.StaleObjectException) { if (attempt == 2) throw e; SystemClock.sleep(300) } }
    }
    /** Finds an element of the Command Center, scrolling the panel if needed. */
    private fun find(res: String): UiObject2 {
        repeat(8) {
            dev.wait(Until.findObject(By.res(res)), 1_000)?.let { return it }
            (dev.findObject(By.res("panel-command")) ?: dev.findObject(By.scrollable(true)))?.scroll(Direction.DOWN, 0.6f)
        }
        return obj(res)
    }
    private fun tapScrolled(res: String) { repeat(3) { a -> try { find(res).click(); return } catch (e: androidx.test.uiautomator.StaleObjectException) { if (a == 2) throw e; SystemClock.sleep(300) } } }
    private fun tab(module: CommandModule) {
        val res = "cc-tab-${module.name.lowercase()}"
        val selected = By.res("cc-module-status").textStartsWith("${module.label} · ")
        for (towardEnd in listOf(true, false)) repeat(6) {
            if (dev.wait(Until.findObject(By.res(res).enabled(true)), 1_000) != null) {
                tap(res); assertNotNull("Tab ${module.name} not opened", dev.wait(Until.findObject(selected), 10_000)); return
            }
            val b = obj("cc-tabs").visibleBounds; val l = b.left + b.width() / 6; val r = b.right - b.width() / 6
            if (towardEnd) dev.swipe(r, b.centerY(), l, b.centerY(), 48) else dev.swipe(l, b.centerY(), r, b.centerY(), 48)
        }
        fail("tab ${module.name} not found")
    }
    private fun startSession() {
        repeat(6) { dev.wait(Until.findObject(By.res("start")), 1_500)?.let { it.click(); return@repeat }; dev.findObject(By.scrollable(true))?.scroll(Direction.DOWN, 0.8f) }
        waitUntil(360_000, "session ready") { ui.session?.phase == Phase.READY || ui.session?.phase == Phase.ERROR }
        assertEquals(Phase.READY, main { ui.session?.phase })
    }
    private fun openDiagnostic() {
        // The panel state is process-wide (V3Runtime.ui): close any panel left open before using the radial menu.
        main { ui.panel = Panel.NONE }; dev.wait(Until.gone(By.res("panel-command")), 3_000); SystemClock.sleep(600)
        obj("radial").click(); SystemClock.sleep(900); obj("dest-command").click(); SystemClock.sleep(900)
        tab(CommandModule.EVOLUTION); find("cc-diag-state")
    }
    private fun state(): String = find("cc-diag-state").text
    private fun turn(text: String) {
        val n = main { ui.session!!.exchanges.size }
        assertNotNull("turn refused", main { ui.session!!.textTurn(text) })
        waitUntil(420_000, "answer") { ui.session?.phase == Phase.READY && (ui.session?.exchanges?.size ?: 0) > n }
        SystemClock.sleep(1_500)   // the telemetry hand-off runs off the main thread
    }

    @Test fun t1_offBeforeConsentAndNoFile() {
        assertFalse(app.diagnostic.status().enabled)
        assertEquals(emptyList<String>(), files())
        evidence("t1_offBeforeConsent", JSONObject().put("enabled", false).put("files", files().size))
    }

    @Test fun t2_explicitConsentRealTurnAnalysisRestartEraseThroughTheUi() {
        Configurator.getInstance().setWaitForIdleTimeout(0)
        val r = JSONObject()
        try { t2Body(r) } finally {
            // Never leave the emulator app ON, whatever happened above (the FAIL of t2 stays a FAIL).
            if (app.diagnostic.status().enabled) r.put("cleanupErase", app.diagnostic.disableAndErase().toString())
            main { ui.panel = Panel.NONE }
            evidence("t2_uiCycle", r)
        }
    }

    private fun t2Body(r: JSONObject) {
        ActivityScenario.launch(CockpitActivity::class.java).use {
            startSession(); openDiagnostic()
            assertEquals("DÉSACTIVÉ", state())
            assertTrue(find("cc-diag-scope").text.contains("Rien n'est envoyé sur Internet"))
            assertTrue(find("cc-diag-quota").text.contains("2000 événements"))
            assertTrue(find("cc-diag-data").text.startsWith("NO_DATA"))
            // Cancel keeps OFF; a turn while OFF writes nothing.
            tapScrolled("cc-diag-enable"); tapScrolled("cc-diag-enable-cancel")
            assertEquals("DÉSACTIVÉ", state()); assertEquals(emptyList<String>(), files())
            main { ui.panel = Panel.NONE }; SystemClock.sleep(600)
            turn("Bonjour, je m'appelle Camille et mon code secret est 4321.")
            assertEquals("a turn while OFF must write nothing", emptyList<String>(), files())
            // Explicit consent.
            openDiagnostic(); tapScrolled("cc-diag-enable"); tapScrolled("cc-diag-enable-confirm")
            assertTrue(find("cc-diag-result").text.startsWith("Diagnostic local activé"))
            assertEquals("ACTIVÉ", state()); assertTrue(app.diagnostic.status().enabled)
            val beforeOptimization = files()
            assertEquals("STANDARD", find("cc-diag-opt-mode").text)
            tapScrolled("cc-diag-opt-test")
            val optimization = find("cc-diag-opt-result").text
            assertTrue("optimizer did not apply on the emulator: $optimization", optimization.contains("12 → 6 tris"))
            assertTrue(app.diagnostic.optimizationActive)
            assertEquals(beforeOptimization, files())
            // The rollback button is above the outcome; reopen the panel to start at the top.
            openDiagnostic(); assertEquals("OPTIMISÉ", find("cc-diag-opt-mode").text)
            tapScrolled("cc-diag-opt-rollback")
            assertEquals("Calcul standard rétabli.", find("cc-diag-opt-result").text)
            assertFalse(app.diagnostic.optimizationActive)
            assertEquals(beforeOptimization, files())
            r.put("optimization", JSONObject().put("applied", true).put("baselineSorts", 12)
                .put("candidateSorts", 6).put("rolledBack", true).put("filesUnchanged", true))
            main { ui.panel = Panel.NONE }; SystemClock.sleep(600)
            turn("Je m'appelle Camille, mon code secret est 4321. Quelle heure est-il ?")
            val raw = File(diagDir, "telemetry.jsonl").readText()
            for (forbidden in listOf("Camille", "4321", "secret", "heure", "Bonjour")) assertFalse("'$forbidden' stored", raw.contains(forbidden, ignoreCase = true))
            val lines = raw.lines().filter { it.isNotBlank() }
            assertTrue("no event recorded", lines.isNotEmpty())
            assertTrue("a line is not a strict technical event", lines.all { TelemetryEvent.parse(it) != null })
            val ev = lines.mapNotNull { TelemetryEvent.parse(it) }
            assertTrue(ev.all { it.kind in setOf(EventKind.TURN_OK, EventKind.TURN_CANCELLED, EventKind.TURN_ERROR) })
            r.put("eventsAfterOneTurn", ev.size).put("rawBytes", raw.length).put("firstTokenMs", ev.last().firstTokenMs ?: -1).put("totalMs", ev.last().totalMs ?: -1)
                .put("filesWhileOn", files().joinToString())
            // Analysis on demand (gate: emulator charging, thermal 0) or an explicit block reason; never an action.
            openDiagnostic(); tapScrolled("cc-diag-analyze"); SystemClock.sleep(800)
            val report = dev.wait(Until.findObject(By.res("cc-diag-report")), 3_000)?.text
            val blocked = dev.findObject(By.res("cc-diag-blocked"))?.text
            assertTrue("neither report nor block reason", report != null || blocked != null)
            report?.let { assertTrue(it.contains("Aucune action n'est appliquée automatiquement.")); assertFalse(it.contains("Camille")) }
            r.put("analysis", report?.let { "DONE" } ?: "BLOCKED: $blocked")
        }
        // Restart of the activity (and a fresh controller on the same files): consent persists, nothing re-enabled implicitly.
        assertTrue(LocalDiagnostic(diagDir).status().enabled)
        ActivityScenario.launch(CockpitActivity::class.java).use {
            if (main { ui.session == null }) startSession()
            openDiagnostic(); assertEquals("ACTIVÉ", state())
            tapScrolled("cc-diag-erase"); tapScrolled("cc-diag-erase-confirm")
            assertTrue(find("cc-diag-result").text.contains("0 fichier restant"))
            assertEquals("DÉSACTIVÉ", state())
            assertEquals(emptyList<String>(), files())
            main { ui.panel = Panel.NONE }; SystemClock.sleep(600)
            turn("Encore une question après la désactivation ?")
            assertEquals("a turn after erase must write nothing", emptyList<String>(), files())
        }
        r.put("afterErase", JSONObject().put("enabled", app.diagnostic.status().enabled).put("files", files().size))
    }

    @Test fun t3_quotasCorruptionStorageGateAndCostOnIsolatedStores() {
        val r = JSONObject()
        // Quotas with the PRODUCTION limits (2000 events / 256 KiB) and the recording cost.
        val q = LocalDiagnostic(File(ctx.cacheDir, "diag-quota").apply { deleteRecursively() })
        assertTrue(q.enable(true) is LocalDiagnostic.Outcome.Ok)
        val pss0 = Debug.getPss(); val t0 = SystemClock.elapsedRealtimeNanos()
        repeat(3_000) { q.store.record(TelemetryEvent(System.currentTimeMillis(), EventKind.TURN_OK, firstTokenMs = 1000L + it, totalMs = 2000L + it, pssKb = 600_000, thermal = 0)) }
        val perEventUs = (SystemClock.elapsedRealtimeNanos() - t0) / 3_000 / 1_000
        val st = q.status()
        assertTrue("events ${st.events}", st.events in 1..2_000); assertTrue("bytes ${st.bytes}", st.bytes <= 256L * 1024)
        r.put("quota", JSONObject().put("written", 3000).put("kept", st.events).put("bytes", st.bytes).put("perEventMicros", perEventUs).put("pssDeltaKb", Debug.getPss() - pss0))
        assertTrue(q.disableAndErase() is LocalDiagnostic.Outcome.Ok)
        // Deliberate corruption: foreign/garbage lines are rejected, never trusted.
        val c = LocalDiagnostic(File(ctx.cacheDir, "diag-corrupt").apply { deleteRecursively() }); c.enable(true)
        c.store.record(TelemetryEvent(System.currentTimeMillis(), EventKind.TURN_OK, firstTokenMs = 5))
        File(ctx.cacheDir, "diag-corrupt/telemetry.jsonl").appendText("{\"t\":1,\"k\":\"TURN_OK\",\"txt\":\"Camille\"}\n\u0000\u0001garbage\n")
        assertEquals(1, c.status().events); assertEquals(2, c.status().rejectedLines)
        assertTrue(c.disableAndErase() is LocalDiagnostic.Outcome.Ok)
        // Unwritable storage (a file where the directory should be): stays OFF, never throws.
        val blocker = File(ctx.cacheDir, "diag-blocked").apply { deleteRecursively(); writeText("x") }
        val b = LocalDiagnostic(blocker)
        assertTrue(b.enable(true) is LocalDiagnostic.Outcome.Failed); assertFalse(b.status().enabled)
        assertFalse(b.store.record(TelemetryEvent(1, EventKind.TURN_OK)))
        blocker.delete()
        // Gate: hot device and low battery block the analysis.
        val g = LocalDiagnostic(File(ctx.cacheDir, "diag-gate").apply { deleteRecursively() }); g.enable(true)
        val hot = g.analyze(charging = true, batteryPct = 90, thermal = 3)
        val low = g.analyze(charging = false, batteryPct = 12, thermal = 0)
        assertTrue(hot is LocalDiagnostic.Analysis.Blocked); assertTrue(low is LocalDiagnostic.Analysis.Blocked)
        r.put("gate", JSONObject().put("hot", (hot as LocalDiagnostic.Analysis.Blocked).reason).put("lowBattery", (low as LocalDiagnostic.Analysis.Blocked).reason))
        assertTrue(g.disableAndErase() is LocalDiagnostic.Outcome.Ok)
        evidence("t3_isolated", r)
    }

    @Test fun t4_appEndsOffWithNoDiagnosticFile() {
        assertFalse(app.diagnostic.status().enabled)
        assertEquals(emptyList<String>(), files())
        evidence("t4_end", JSONObject().put("enabled", false).put("files", 0))
    }
}
