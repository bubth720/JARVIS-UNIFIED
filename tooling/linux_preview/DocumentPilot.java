package fr.jarvis.services.pilot;

import fr.jarvis.services.finalization.DocumentService;
import fr.jarvis.services.modules.documents.Documents;
import fr.jarvis.services.modules.guard.Guard;
import fr.jarvis.services.platform.PdfBoxText;
import fr.jarvis.services.shared.api.Contracts.Failure;
import fr.jarvis.services.shared.tasks.Task;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipInputStream;
import java.io.ByteArrayOutputStream;
import java.util.Set;
import javax.xml.stream.XMLInputFactory;
import javax.xml.stream.XMLStreamConstants;
import javax.xml.stream.XMLStreamException;

/** Read-only, bounded text previews; never executes or writes document content. */
public final class DocumentPilot {
  private static final int MAX_EXCERPT_CODE_POINTS = 320;
  private static final int MAX_ZIP_ENTRIES = 128;
  private static final int MAX_ZIP_EXPANDED_BYTES = 4 * Documents.MAX_BYTES;

  private static final Set<String> UNSUPPORTED_MARKUP = Set.of(
      "del", "delText", "ins", "moveFrom", "moveTo", "instrText", "fldSimple",
      "fldChar", "vanish", "webHidden", "altChunk", "AlternateContent");

  private DocumentPilot() {}

  public static Map<String, Object> run(Path root, String filename) throws IOException {
    Task task = new Task(25000);
    byte[] raw = PdfFind.readSelected(root, filename, "(?i:pdf|docx|txt|md|csv)", Documents.MAX_BYTES);
    String format = filename.substring(filename.lastIndexOf('.') + 1).toLowerCase(java.util.Locale.ROOT);
    if ("docx".equals(format)) checkDocxExpansion(raw, task);
    var pages = new DocumentService(new PdfBoxText()).read(filename, raw, task);
    var previews = new ArrayList<Map<String, Object>>();
    for (var page : pages) {
      task.check();
      int points = page.text.codePointCount(0, page.text.length());
      int excerptEnd = page.text.offsetByCodePoints(0, Math.min(points, MAX_EXCERPT_CODE_POINTS));
      var preview = new LinkedHashMap<String, Object>();
      preview.put("page", page.page);
      preview.put("text_sha256", page.textSha256);
      preview.put("text_code_points", points);
      preview.put("excerpt_truncated", excerptEnd < page.text.length());
      preview.put("excerpt", page.text.substring(0, excerptEnd));
      previews.add(preview);
    }

    var report = new LinkedHashMap<String, Object>();
    report.put("status", "ok");
    report.put("file", filename);
    report.put("format", format);
    report.put("source_sha256", Guard.digest(raw));
    report.put("source_bytes", raw.length);
    report.put("paginated", "pdf".equals(format));
    report.put("pages", previews);
    return report;
  }

  private static void checkDocxExpansion(byte[] raw, Task task) {
    try (var zip = new ZipInputStream(new ByteArrayInputStream(raw))) {
      int total = 0, entries = 0;
      boolean documentSeen = false;
      byte[] buffer = new byte[8192];
      for (var entry = zip.getNextEntry(); entry != null; entry = zip.getNextEntry()) {
        task.check();
        if (++entries > MAX_ZIP_ENTRIES) throw new Failure("INPUT_TOO_LARGE");
        boolean document = "word/document.xml".equals(entry.getName());
        if (document && (documentSeen || entry.isDirectory())) throw new Failure("INVALID_DOCX");
        if (document) documentSeen = true;
        int part = 0;
        var xml = document ? new ByteArrayOutputStream() : null;
        for (int n = zip.read(buffer); n != -1; n = zip.read(buffer)) {
          task.check();
          total += n;
          part += n;
          if (total > MAX_ZIP_EXPANDED_BYTES || document && part > Documents.MAX_BYTES)
            throw new Failure("INPUT_TOO_LARGE");
          if (xml != null) xml.write(buffer, 0, n);
        }
        if (xml != null) checkVisibleSubset(xml.toByteArray(), task);
      }
      if (!documentSeen) throw new Failure("INVALID_DOCX");
    } catch (IOException e) {
      throw new Failure("INVALID_DOCX");
    }
  }

  private static void checkVisibleSubset(byte[] xml, Task task) {
    // Refuse rather than returning potentially hidden revisions or field data as visible text.
    try {
      var factory = XMLInputFactory.newFactory();
      factory.setProperty(XMLInputFactory.SUPPORT_DTD, false);
      factory.setProperty(XMLInputFactory.IS_SUPPORTING_EXTERNAL_ENTITIES, false);
      factory.setXMLResolver((p, s, b, n) -> {
        throw new XMLStreamException("EXTERNAL_ENTITY_FORBIDDEN");
      });
      var reader = factory.createXMLStreamReader(new ByteArrayInputStream(xml));
      try {
        while (reader.hasNext()) {
          task.check();
          int event = reader.next();
          if (event == XMLStreamConstants.DTD || event == XMLStreamConstants.ENTITY_REFERENCE)
            throw new Failure("INVALID_DOCX");
          if (event == XMLStreamConstants.START_ELEMENT && UNSUPPORTED_MARKUP.contains(reader.getLocalName()))
            throw new Failure("DOCX_COMPLEX_MARKUP");
        }
      } finally {
        reader.close();
      }
    } catch (IllegalArgumentException | XMLStreamException e) {
      throw new Failure("INVALID_DOCX");
    }
  }

}
