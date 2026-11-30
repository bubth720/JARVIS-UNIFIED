package fr.jarvis.v3

import android.content.pm.PackageManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.jarvis.v3.conv.ConvApp
import fr.jarvis.v3.evolution.EventKind
import fr.jarvis.v3.evolution.TelemetryEvent
import fr.jarvis.v3.evolution.TelemetryStore
import java.io.File
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

/**
 * EVOL-AUTO-01 on the real app (emulator), run AFTER the unchanged V3 qualification campaign:
 *  - the telemetry of the installed app is OFF and has written nothing during the whole campaign;
 *  - the app still requests no network permission;
 *  - an ON / OFF cycle on a SEPARATE test directory (never the app's own store, never enabled for the app) records,
 *    stays bounded, and deletes everything.
 */
@RunWith(AndroidJUnit4::class)
class TelemetryDefaultTest {
    private val ctx get() = InstrumentationRegistry.getInstrumentation().targetContext
    private val app get() = ctx.applicationContext as ConvApp

    @Test fun t1_offByDefaultAndNothingWrittenDuringTheCampaign() {
        assertFalse(app.telemetry.enabled)
        val dir = File(ctx.noBackupFilesDir, "telemetry")
        assertFalse("telemetry file written while OFF", File(dir, "telemetry.jsonl").exists())
        assertFalse("consent present without owner action", File(dir, "consent").exists())
        assertEquals(0, app.telemetry.read().first.size)
    }

    @Test fun t2_noNetworkPermission() {
        val info = ctx.packageManager.getPackageInfo(ctx.packageName, PackageManager.GET_PERMISSIONS)
        val requested = info.requestedPermissions.orEmpty().toList()
        assertFalse(requested.toString(), requested.any { it.endsWith(".INTERNET") || it.endsWith("ACCESS_NETWORK_STATE") })
    }

    @Test fun t3_onOffCycleOnAnIsolatedStoreIsBoundedAndDeletes() {
        val dir = File(ctx.cacheDir, "telemetry-test").apply { deleteRecursively() }
        val s = TelemetryStore(dir, maxEvents = 40, maxBytes = 4096)
        assertFalse(s.record(TelemetryEvent(1, EventKind.TURN_OK)))
        s.enable()
        repeat(300) { s.record(TelemetryEvent(System.currentTimeMillis(), EventKind.TURN_OK, firstTokenMs = 10L + it, totalMs = 20L + it)) }
        assertTrue(File(dir, "telemetry.jsonl").length() <= 4096)
        assertTrue(s.read().first.size in 1..40)
        assertTrue(s.disable())
        assertFalse(File(dir, "telemetry.jsonl").exists())
        assertFalse(app.telemetry.enabled)          // the app store was never touched
        dir.deleteRecursively()
    }
}
