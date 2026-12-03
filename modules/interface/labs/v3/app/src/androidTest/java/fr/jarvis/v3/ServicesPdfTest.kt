package fr.jarvis.v3

import android.graphics.Paint
import android.graphics.pdf.PdfDocument
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import fr.jarvis.services.shared.tasks.Task
import java.io.ByteArrayOutputStream
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ServicesPdfTest {
    @Test fun selectedPdfReturnsRealPageCitationAndNoInventedPassage() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val out = ByteArrayOutputStream()
        val pdf = PdfDocument()
        try {
            listOf("First page is unrelated.", "The Orion archive uses key DELTA-17.").forEachIndexed { index, text ->
                val page = pdf.startPage(PdfDocument.PageInfo.Builder(360, 240, index + 1).create())
                page.canvas.drawText(text, 20f, 60f, Paint().apply { textSize = 14f })
                pdf.finishPage(page)
            }
            pdf.writeTo(out)
        } finally { pdf.close() }
        val bytes = out.toByteArray()
        val hit = searchPdfPassages(context, "fixture.pdf", bytes, "delta-17", Task(10_000)).single()
        assertEquals(2, hit.page)
        assertEquals("fixture.pdf", hit.name)
        assertTrue(hit.quote.contains("DELTA-17"))
        assertTrue(searchPdfPassages(context, "fixture.pdf", bytes, "missing value", Task(10_000)).isEmpty())
    }
}
