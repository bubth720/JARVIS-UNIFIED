package fr.jarvis.services.pilot;

import com.google.gson.Gson;
import fr.jarvis.services.finalization.ConsultationService;
import fr.jarvis.services.finalization.DocumentService;
import fr.jarvis.services.modules.documents.Documents;
import fr.jarvis.services.platform.PdfBoxText;
import fr.jarvis.services.shared.api.Contracts.Failure;
import fr.jarvis.services.shared.tasks.Task;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** One-shot local invocation by the operator. Never a remote or model-issued file grant. */
public final class PdfFind {
  private PdfFind() {}

  public static void main(String[] args) {
    try {
      if (args.length < 2 || args.length > 3) throw new Failure("USAGE");
      byte[] raw = System.in.readNBytes(513);
      if (raw.length > 512) throw new Failure("INVALID_QUERY");
      String query = StandardCharsets.UTF_8.newDecoder()
          .decode(java.nio.ByteBuffer.wrap(raw)).toString().strip();
      if (query.isEmpty() || query.codePoints().anyMatch(Character::isISOControl))
        throw new Failure("INVALID_QUERY");

      Path root = Path.of(args[0]).toAbsolutePath().normalize();
      if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS) || !root.equals(root.toRealPath()))
        throw new Failure("UNSAFE_PATH");
      List<Map<String, Object>> results = new ArrayList<>();
      Set<String> seen = new HashSet<>();
      DocumentService docs = new DocumentService(new PdfBoxText());
      ConsultationService.SelectedFilesSearch search = new ConsultationService.SelectedFilesSearch();
      Task task = new Task(25000);
      for (int i = 1; i < args.length; i++) {
        String name = args[i];
        if (!name.matches("[\\p{L}\\p{N}][\\p{L}\\p{N} ._()\\-]{0,190}\\.[pP][dD][fF]")
            || !seen.add(name)) throw new Failure("UNSAFE_PATH");
        Path path = root.resolve(name);
        if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS))
          throw new Failure("UNSAFE_PATH");
        if (Files.size(path) > Documents.MAX_BYTES) throw new Failure("INPUT_TOO_LARGE");
        byte[] file;
        try (InputStream stream = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)) {
          file = stream.readNBytes(Documents.MAX_BYTES + 1);
        }
        if (file.length > Documents.MAX_BYTES) throw new Failure("INPUT_TOO_LARGE");
        var pages = docs.read(name, file, task);
        for (var hit : search.search(query, pages, task)) {
          var match = new LinkedHashMap<String, Object>();
          match.put("file", hit.name);
          match.put("page", hit.page);
          match.put("source_sha256", hit.sourceSha256);
          match.put("quote", hit.quote);
          results.add(match);
        }
      }
      System.out.println(new Gson().toJson(Map.of(
          "status", results.isEmpty() ? "no_match" : "ok", "matches", results)));
    } catch (Failure e) {
      System.err.println("JARVIS PDF : " + e.getMessage());
      System.exit(2);
    } catch (Exception e) {
      System.err.println("JARVIS PDF : READ_ERROR");
      System.exit(2);
    }
  }
}
