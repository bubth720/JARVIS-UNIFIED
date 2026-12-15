package fr.jarvis.llm.a02;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.security.MessageDigest;

import static fr.jarvis.llm.a02.LinuxPreview.*;

/** Volatile, one-owner stdin/stdout conversation; no storage or listener. */
public final class LinuxConversation {
    private static final int MAX_PAIRS = 3;
    private static final int MAX_LINES = 32;
    // Service mode (jarvis-linux serve, GENESIS 1.1 lot 2): stateless requests, JSON-framed answers, no line cap.
    private static final boolean SERVE = Boolean.getBoolean("jarvis.chat.serve");
    private record Exchange(String user, String assistant) {}

    public static void main(String[] args) {
        try {
            if (args.length != 3 || !args[2].matches("[0-9a-f]{64}")) throw new IllegalArgumentException();
            Path model = Path.of(args[0]);
            long size = Long.parseLong(args[1]);
            if (size <= 0 || !Files.isRegularFile(model) || Files.size(model) != size) {
                System.err.println("JARVIS : fichier modèle absent ou taille incorrecte.");
                System.exit(1);
            }
            run(model, size, args[2]);
        } catch (Exception | LinkageError rejected) {
            System.err.println("JARVIS : session interrompue (entrée, chargement ou inférence refusés).");
            System.exit(1);
        }
    }

    private static void run(Path model, long size, String sha) throws Exception {
        var input = new BufferedInputStream(System.in);
        var bridge = new SealedNativeBridge();
        long handle = bridge.create();
        if (handle <= 0) throw new IllegalStateException();
        var history = new ArrayDeque<Exchange>(MAX_PAIRS);
        try {
            LinuxPreview.load(bridge, handle, model, size, sha);
            System.err.println("JARVIS_MODEL_LOADED");
            for (int line = 0; SERVE || line < MAX_LINES; line++) {
                String prompt = readLine(input);
                if (prompt == null || prompt.equals("/quit")) break;
                if (prompt.equals("/reset")) {
                    history.clear();
                    System.err.println("JARVIS_HISTORY_RESET");
                    continue;
                }
                if (prompt.isEmpty()) continue;
                if (prompt.indexOf(0) >= 0) throw new IllegalArgumentException();
                if (SERVE) history.clear();      // no conversation state shared between service requests
                if (SERVE && prompt.startsWith("{")) {
                    serveJson(bridge, handle, prompt);
                    continue;
                }
                String answer = generate(bridge, handle, history, prompt);
                if (answer == null) {
                    System.err.println("JARVIS : question trop longue pour le contexte.");
                    if (SERVE) System.out.println("{\"error\":\"too_long\"}");
                    continue;
                }
                if (SERVE) {
                    System.out.println("{\"answer\":" + json(answer) + "}");
                    System.out.flush();
                    continue;
                }
                System.out.println(answer);
                if (history.size() == MAX_PAIRS) history.removeFirst();
                history.addLast(new Exchange(prompt, answer));
            }
        } finally {
            history.clear();
            if (LinuxPreview.tower()) { try { bridge.unloadTower(handle); } finally { bridge.destroyTower(handle); } }
            else { try { bridge.unload(handle); } finally { bridge.destroy(handle); } }
        }
        System.err.println("JARVIS_SESSION_CLOSED");
    }

    static String json(String value) {
        var out = new StringBuilder("\"");
        for (char c : value.toCharArray()) {
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if (c < 0x20) out.append(String.format("\\u%04x", (int) c));
                    else out.append(c);
                }
            }
        }
        return out.append('"').toString();
    }

    private static String readLine(InputStream input) throws Exception {
        var data = new ByteArrayOutputStream();
        int b;
        while ((b = input.read()) != -1 && b != '\n') {
            if (data.size() >= (SERVE ? 4 * MAX_INPUT_BYTES : MAX_INPUT_BYTES)) throw new IllegalArgumentException();
            data.write(b);
        }
        if (b == -1 && data.size() == 0) return null;
        return decode(data.toByteArray());
    }

    private static String decode(byte[] data) throws Exception {
        return StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(data)).toString().strip();
    }

    private static String generate(SealedNativeBridge bridge, long handle, ArrayDeque<Exchange> history, String prompt) throws Exception {
        byte[] system = utf8(SYSTEM);
        LinuxPreview.begin(bridge, handle);
        for (int skip = 0; skip <= history.size(); skip++) {
            List<byte[]> roles = new ArrayList<>();
            List<byte[]> texts = new ArrayList<>();
            int index = 0;
            for (Exchange exchange : history) {
                if (index++ < skip) continue;
                roles.add(utf8("user"));
                roles.add(utf8("assistant"));
                texts.add(utf8(exchange.user()));
                texts.add(utf8(exchange.assistant()));
            }
            roles.add(utf8("user"));
            texts.add(utf8(prompt));
            byte[][] roleArray = roles.toArray(byte[][]::new);
            byte[][] textArray = texts.toArray(byte[][]::new);
            int tokens = bridge.countTurnsTokens(handle, system, roleArray, textArray);
            if (tokens > 0 && tokens + output() + 32 <= context()) {
                // A02 clears its KV memory each generation (phone profile); Java supplies only selected turns.
                String answer = decode(LinuxPreview.complete(bridge, handle, roleArray, textArray, output(), system));
                if (answer.isEmpty()) throw new IllegalStateException();
                return answer;
            }
        }
        return null;
    }

    // ------------------------------------------------------------------ GENESIS 1.2: JSON requests and streaming
    // One request per line: {"prompt": "...", "system": "...", "stream": true, "max_tokens": 256}. "system" is the
    // subordinate instruction (Pandore's), placed under A02's fixed rules; it grants no permission. With "stream",
    // each text chunk is written as {"delta": "..."} as soon as A02 produces it, then the final line follows:
    // {"answer": "...", "first_token_ms": t, "chunks": n, "prompt_tokens": p, "cached_tokens": c}.
    static final class LineSink {
        final StringBuilder text = new StringBuilder();
        final boolean stream; final long start;
        long firstNanos = -1; int chunks = 0, terminal = -1, promptTokens = 0;
        LineSink(boolean stream, long start) { this.stream = stream; this.start = start; }
        public boolean onNativePrepared(byte[] rendered, byte[] template, int inputTokens) {
            promptTokens = inputTokens; return inputTokens > 0 && rendered.length > 0;
        }
        public int onNativeEvent(byte[] binding, int kind, int sequence, byte[] bytes, int sampled, long firstTokenNanos, int clock) {
            if (kind == 1) {
                String piece = new String(bytes, StandardCharsets.UTF_8);
                if (firstNanos < 0) firstNanos = System.nanoTime();
                chunks++;
                text.append(piece);
                if (stream) { System.out.println("{\"delta\":" + json(piece) + "}"); System.out.flush(); }
            } else if (kind >= 2) terminal = kind;
            return 0;
        }
    }

    static void serveJson(SealedNativeBridge bridge, long handle, String line) throws Exception {
        Map<String, Object> request;
        try { request = parseObject(line); } catch (IllegalArgumentException bad) { reply("{\"error\":\"bad_request\"}"); return; }
        Object p = request.get("prompt"), sys = request.getOrDefault("system", SYSTEM), st = request.getOrDefault("stream", false),
            mt = request.getOrDefault("max_tokens", (long) output());
        if (!(p instanceof String prompt) || prompt.isBlank() || !(sys instanceof String system) || !(st instanceof Boolean stream)
            || !(mt instanceof Long max) || max < 1 || max > output() || utf8(system).length > 8192) {
            reply("{\"error\":\"bad_request\"}"); return;
        }
        byte[] sysBytes = utf8(system);
        byte[][] roles = {utf8("user")}, texts = {utf8(prompt)};
        LinuxPreview.begin(bridge, handle);
        int tokens = bridge.countTurnsTokens(handle, sysBytes, roles, texts);
        if (tokens <= 0 || tokens + max + 32 > context()) { reply("{\"error\":\"too_long\"}"); return; }
        long start = System.nanoTime();
        var sink = new LineSink(stream, start);
        byte[] binding = utf8(HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(utf8(prompt))));
        LinuxPreview.begin(bridge, handle);
        int terminal = LinuxPreview.tower()
            ? bridge.generateStreamTurnsTower(handle, sysBytes, roles, texts, max.intValue(), context(), binding, sink)
            : bridge.generateStreamTurns(handle, sysBytes, roles, texts, max.intValue(), context(), binding, sink);
        if (terminal != 2 || sink.text.toString().isBlank()) { reply("{\"error\":\"generation_failed\"}"); return; }
        int cached = LinuxPreview.tower() ? bridge.cachedTokens(handle) : 0;
        reply("{\"answer\":" + json(sink.text.toString().strip()) + ",\"first_token_ms\":" + (sink.firstNanos - start) / 1_000_000
            + ",\"chunks\":" + sink.chunks + ",\"prompt_tokens\":" + sink.promptTokens + ",\"cached_tokens\":" + cached + "}");
    }

    static void reply(String line) { System.out.println(line); System.out.flush(); }

    /** Flat JSON object of strings, booleans and integers (the only shapes jarvis-llm sends). */
    static Map<String, Object> parseObject(String s) {
        var out = new HashMap<String, Object>();
        int[] i = {0};
        skip(s, i); expect(s, i, '{'); skip(s, i);
        if (peek(s, i) == '}') { i[0]++; return out; }
        while (true) {
            skip(s, i); String key = string(s, i); skip(s, i); expect(s, i, ':'); skip(s, i);
            char c = peek(s, i);
            Object value;
            if (c == '"') value = string(s, i);
            else if (s.startsWith("true", i[0])) { value = true; i[0] += 4; }
            else if (s.startsWith("false", i[0])) { value = false; i[0] += 5; }
            else {
                int from = i[0];
                if (peek(s, i) == '-') i[0]++;
                while (i[0] < s.length() && Character.isDigit(s.charAt(i[0]))) i[0]++;
                if (i[0] == from || i[0] - from > 9) throw new IllegalArgumentException();
                value = Long.parseLong(s.substring(from, i[0]));
            }
            if (out.put(key, value) != null) throw new IllegalArgumentException();
            skip(s, i);
            char next = peek(s, i); i[0]++;
            if (next == '}') break;
            if (next != ',') throw new IllegalArgumentException();
        }
        skip(s, i);
        if (i[0] != s.length()) throw new IllegalArgumentException();
        return out;
    }
    private static char peek(String s, int[] i) { if (i[0] >= s.length()) throw new IllegalArgumentException(); return s.charAt(i[0]); }
    private static void skip(String s, int[] i) { while (i[0] < s.length() && Character.isWhitespace(s.charAt(i[0]))) i[0]++; }
    private static void expect(String s, int[] i, char c) { if (peek(s, i) != c) throw new IllegalArgumentException(); i[0]++; }
    private static String string(String s, int[] i) {
        expect(s, i, '"');
        var out = new StringBuilder();
        while (true) {
            char c = peek(s, i); i[0]++;
            if (c == '"') return out.toString();
            if (c < 0x20) throw new IllegalArgumentException();
            if (c != '\\') { out.append(c); continue; }
            char e = peek(s, i); i[0]++;
            switch (e) {
                case '"', '\\', '/' -> out.append(e);
                case 'n' -> out.append('\n');
                case 't' -> out.append('\t');
                case 'r' -> out.append('\r');
                case 'b' -> out.append('\b');
                case 'f' -> out.append('\f');
                case 'u' -> {
                    if (i[0] + 4 > s.length()) throw new IllegalArgumentException();
                    out.append((char) Integer.parseInt(s.substring(i[0], i[0] + 4), 16)); i[0] += 4;
                }
                default -> throw new IllegalArgumentException();
            }
        }
    }
}
