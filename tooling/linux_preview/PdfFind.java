package fr.jarvis.services.pilot;

import com.google.gson.Gson;
import fr.jarvis.services.finalization.ConsultationService;
import fr.jarvis.services.finalization.DocumentService;
import fr.jarvis.services.modules.documents.Documents;
import fr.jarvis.services.pipeline.DocumentTextExtractor.Page;
import fr.jarvis.services.platform.PdfBoxText;
import fr.jarvis.services.shared.api.Contracts.Failure;
import fr.jarvis.services.shared.tasks.Task;
import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;

/** One-shot local invocation by the operator. Never a remote or model-issued file grant. */
public final class PdfFind {
  private PdfFind() {}

  private static final Pattern TOTAL_LABEL = Pattern.compile("^\\h*(?:Montant\\h+)?Total\\h+TTC\\b",
      Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
  private static final Pattern EUR_TOTAL = Pattern.compile(
      "^\\h*(?:Montant\\h+)?Total\\h+TTC(?:\\h*[:=]\\h*|\\h+)"
      + "([0-9]{1,12}|[0-9]{1,3}(?:[ \\u00a0\\u202f][0-9]{3}){1,3})"
      + "([,.][0-9]{2})?\\h*(?:EUR|€)\\h*$", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

  static byte[] readSelected(Path root, String name, String suffixRegex, int maxBytes)
      throws IOException {
    if (!name.matches("[\\p{L}\\p{N}][\\p{L}\\p{N} ._()\\-]{0,190}\\." + suffixRegex))
      throw new Failure("UNSAFE_PATH");
    Path path = root.resolve(name);
    if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS))
      throw new Failure("UNSAFE_PATH");
    if (Files.size(path) > maxBytes) throw new Failure("INPUT_TOO_LARGE");
    byte[] data;
    try (InputStream stream = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)) {
      data = stream.readNBytes(maxBytes + 1);
    }
    if (data.length > maxBytes) throw new Failure("INPUT_TOO_LARGE");
    return data;
  }

  private static Path selectedRoot(String name) throws IOException {
    Path root = Path.of(name).toAbsolutePath().normalize();
    if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS) || !root.equals(root.toRealPath()))
      throw new Failure("UNSAFE_PATH");
    return root;
  }

  private static List<Page> pdf(Path root, String name, Task task) throws IOException {
    return new DocumentService(new PdfBoxText()).read(name,
        readSelected(root, name, "(?i:pdf)", Documents.MAX_BYTES), task);
  }

  private static Map<String, Object> match(String file, int page, String sha, String quote) {
    var value = new LinkedHashMap<String, Object>();
    value.put("file", file);
    value.put("page", page);
    value.put("source_sha256", sha);
    value.put("quote", quote);
    return value;
  }

  private static Map<String, Object> find(Path root, List<String> names) throws IOException {
    byte[] raw = System.in.readNBytes(513);
    if (raw.length > 512) throw new Failure("INVALID_QUERY");
    String query = StandardCharsets.UTF_8.newDecoder()
        .decode(java.nio.ByteBuffer.wrap(raw)).toString().strip();
    if (query.isEmpty() || query.codePoints().anyMatch(Character::isISOControl))
      throw new Failure("INVALID_QUERY");

    List<Map<String, Object>> results = new ArrayList<>();
    var search = new ConsultationService.SelectedFilesSearch();
    Task task = new Task(25000);
    for (String name : names) {
      for (var hit : search.search(query, pdf(root, name, task), task)) {
        results.add(match(hit.name, hit.page, hit.sourceSha256, hit.quote));
      }
    }
    return Map.of("status", results.isEmpty() ? "no_match" : "ok", "matches", results);
  }

  private static final class Total {
    final String name;
    int labels;
    BigDecimal amount;
    String sourceSha;
    Map<String, Object> evidence;
    Total(String name) { this.name = name; }

    Map<String, Object> display() {
      if (labels > 1) return Map.of("file", name, "status", "ambiguous_total");
      if (amount == null) return Map.of("file", name, "status",
          labels == 0 ? "missing_total" : "unsupported_total");
      var result = new LinkedHashMap<>(evidence);
      result.put("status", "ok");
      result.put("total_eur", amount.toPlainString());
      return result;
    }

    boolean usable() { return labels == 1 && amount != null; }
  }

  private static Total readTotal(Path root, String name, Task task) throws IOException {
    // Only the explicit total line is evidence, never line items, VAT rates or deposits.
    var total = new Total(name);
    var pages = pdf(root, name, task);
    total.sourceSha = pages.get(0).sourceSha256;
    for (Page page : pages) {
      for (String line : page.text.split("\\R")) {
        task.check();
        if (!TOTAL_LABEL.matcher(line).find()) continue;
        total.labels++;
        if (total.labels > 1) return total;
        var found = EUR_TOTAL.matcher(line);
        if (!found.matches()) continue;
        String integral = found.group(1).replaceAll("\\h", "");
        String fraction = found.group(2) == null ? ".00" : found.group(2).replace(',', '.');
        total.amount = new BigDecimal(integral + fraction);
        total.evidence = match(name, page.page, page.sourceSha256, line.strip());
      }
    }
    return total;
  }

  private static Map<String, Object> compare(Path root, String left, String right) throws IOException {
    Task task = new Task(25000);
    Total a = readTotal(root, left, task), b = readTotal(root, right, task);
    var results = new LinkedHashMap<String, Object>();
    results.put("documents", List.of(a.display(), b.display()));
    if (a.sourceSha.equals(b.sourceSha)) {
      results.put("status", "not_comparable");
      results.put("reason", "duplicate_document");
    } else if (!a.usable() || !b.usable()) {
      results.put("status", "not_comparable");
    } else {
      int order = a.amount.compareTo(b.amount);
      results.put("status", "ok");
      results.put("equal", order == 0);
      if (order != 0) results.put("lower_total_file", order < 0 ? left : right);
      results.put("difference_eur", a.amount.subtract(b.amount).abs().toPlainString());
    }
    return results;
  }

  public static void main(String[] args) {
    try {
      if (args.length < 3) throw new Failure("USAGE");
      String command = args[0];
      Path root = selectedRoot(args[1]);
      Map<String, Object> result;
      if ("table-analyze".equals(command)) {
        if (args.length != 5 && args.length != 6) throw new Failure("USAGE");
        result = TableAnalyze.run(root, args[2], args[3], args[4], args.length == 6 ? args[5] : null);
      } else if ("document-read".equals(command)) {
        if (args.length != 3) throw new Failure("USAGE");
        result = DocumentPilot.run(root, args[2]);
      } else {
        if (args.length > 4) throw new Failure("USAGE");
        List<String> names = Arrays.asList(args).subList(2, args.length);
        if (new HashSet<>(names).size() != names.size()) throw new Failure("UNSAFE_PATH");
        if ("pdf-find".equals(command)) result = find(root, names);
        else if ("quote-compare".equals(command) && names.size() == 2)
          result = compare(root, names.get(0), names.get(1));
        else throw new Failure("USAGE");
      }
      System.out.write((new Gson().toJson(result) + "\n").getBytes(StandardCharsets.UTF_8));
      System.out.flush();
    } catch (Failure e) {
      String tag = args.length == 0 ? "SERVICES" : args[0].equals("table-analyze") ? "TABLE"
          : args[0].equals("document-read") ? "DOCUMENT" : "PDF";
      System.err.println("JARVIS " + tag + " : " + e.code);
      System.exit(2);
    } catch (Exception e) {
      System.err.println("JARVIS SERVICES : READ_ERROR");
      System.exit(2);
    }
  }
}
