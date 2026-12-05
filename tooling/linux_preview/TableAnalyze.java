package fr.jarvis.services.pilot;

import fr.jarvis.services.finalization.StructuredAnalyst;
import fr.jarvis.services.finalization.TableService;
import fr.jarvis.services.modules.data.Data;
import fr.jarvis.services.modules.documents.Documents;
import fr.jarvis.services.modules.guard.Guard;
import fr.jarvis.services.shared.api.Contracts.Failure;
import fr.jarvis.services.shared.tasks.Task;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** Deterministic read-only calculations on one operator-selected table; no model or network. */
public final class TableAnalyze {
  private static final int MAX_LABEL = 120;
  private static final int MAX_GROUPS = 100;

  private TableAnalyze() {}

  public static Map<String, Object> run(
      Path root, String filename, String operation, String column, String groupColumn)
      throws IOException {
    boolean grouped = "group-sum".equals(operation);
    if ((!grouped && !"stats".equals(operation)) || grouped != (groupColumn != null))
      throw new Failure("USAGE");
    if (!validLabel(column) || grouped && (!validLabel(groupColumn) || column.equals(groupColumn)))
      throw new Failure("INVALID_COLUMN");

    Task task = new Task(25000);
    byte[] raw = PdfFind.readSelected(root, filename, "(?i:csv|json)", Documents.MAX_BYTES);
    String content;
    try {
      content = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(raw)).toString();
    } catch (CharacterCodingException e) {
      throw new Failure("INVALID_UTF8");
    }
    if (content.startsWith("\uFEFF")) content = content.substring(1);
    String format = filename.toLowerCase(Locale.ROOT).endsWith(".json") ? "json" : "csv";
    TableService tables = new TableService();
    Data.Table table;
    try {
      table = tables.convert(content, format, "csv");
    } catch (IllegalStateException e) {
      throw new Failure("INVALID_TABLE");
    }
    task.check();
    if (!table.columns.contains(column) || grouped && !table.columns.contains(groupColumn))
      throw new Failure("UNKNOWN_COLUMN");
    if (table.rows.isEmpty()) throw new Failure("EMPTY_DATA");

    var schema = Map.of(column, new TableService.Column(TableService.Type.DECIMAL, ""));
    var report = new LinkedHashMap<String, Object>();
    report.put("status", "ok");
    report.put("file", filename);
    report.put("source_sha256", Guard.digest(raw));
    report.put("operation", operation);
    report.put("column", column);
    report.put("row_count", table.rows.size());
    if (grouped) {
      tables.validate(table, schema, task);
      int groupIndex = table.columns.indexOf(groupColumn);
      Set<String> groups = new HashSet<>();
      for (var row : table.rows) {
        task.check();
        String group = row.get(groupIndex);
        if (!validLabel(group)) throw new Failure("INVALID_GROUP_LABEL");
        if (groups.add(group) && groups.size() > MAX_GROUPS) throw new Failure("TOO_MANY_GROUPS");
      }
      report.put("group_column", groupColumn);
      report.put("groups", table.aggregate(groupColumn, column));
    } else {
      report.put("statistics", new StructuredAnalyst().analyze(table, schema, task).get("columns"));
    }
    task.check();
    return report;
  }

  private static boolean validLabel(String label) {
    return label != null
        && !label.isBlank()
        && label.length() <= MAX_LABEL
        && label.codePoints().noneMatch(c -> Character.isISOControl(c)
            || Character.getType(c) == Character.SURROGATE
            || Character.getType(c) == Character.FORMAT);
  }
}
