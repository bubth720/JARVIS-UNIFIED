package fr.jarvis.v3

import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.jarvis.v1.Phase
import fr.jarvis.v3.conv.ConvApp
import fr.jarvis.v3.conv.ModelId
import fr.jarvis.v3.conv.ModelStore
import fr.jarvis.v3.conv.Profile
import java.io.File
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ExperimentalModelRuntimeTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private fun <T> main(block: () -> T): T {
        var result: Result<T>? = null
        inst.runOnMainSync { result = runCatching(block) }
        return checkNotNull(result).getOrThrow()
    }

    private fun await(label: String, timeoutMs: Long, condition: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + timeoutMs
        while (SystemClock.elapsedRealtime() < deadline) {
            if (main(condition)) return
            SystemClock.sleep(250)
        }
        fail(label)
    }

    @Test fun importedModelAnswersOneTurnOfflineThroughApp() {
        val path = checkNotNull(InstrumentationRegistry.getArguments().getString("modelPath"))
        val app = inst.targetContext.applicationContext as ConvApp
        val id = ModelId.QWEN3_1_7B
        assertTrue("0.6B fixture missing", app.assets.llmReady())
        assertFalse("1.7B must be opt-in", app.experimental1p7b)
        val result = File(path).inputStream().use { app.models.import(id, it, app.filesDir.usableSpace) }
        assertTrue("model import: $result", result is ModelStore.Result.Ok)
        assertTrue(app.models.verified(id))
        try {
            val session = main {
                app.experimental1p7b = true
                val choice = app.modelChoice()
                assertEquals(choice.reasons.joinToString(), Profile.PERFORMANCE, choice.profile)
                app.startSession().also { it.voiceOutputEnabled = false }
            }
            await("1.7B warm-up exceeded its timeout", 300_000) { session.phase == Phase.READY || session.phase == Phase.ERROR }
            assertEquals(main { session.status }, Phase.READY, main { session.phase })
            assertEquals(id, app.lastChoice?.model)
            assertNotNull(main { session.textTurn("Quelle est la capitale de la France ?") })
            await("1.7B turn exceeded its timeout", 240_000) { session.exchanges.isNotEmpty() && (session.phase == Phase.READY || session.phase == Phase.ERROR) }
            val answer = main { session.exchanges.last() }
            assertNull(answer.error)
            assertTrue("expected a nonempty answer", answer.answer.isNotBlank())
        } finally {
            main { app.experimental1p7b = false; app.closeSession() }
            await("1.7B did not release its session", 30_000) { app.previousReleased }
            assertEquals(ModelId.QWEN3_0_6B, main { app.modelChoice().model })
        }
    }
}
