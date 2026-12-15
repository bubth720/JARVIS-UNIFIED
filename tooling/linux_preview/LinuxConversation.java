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
import java.util.List;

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
            try { bridge.unload(handle); } finally { bridge.destroy(handle); }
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
            if (data.size() >= MAX_INPUT_BYTES) throw new IllegalArgumentException();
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
        bridge.begin(handle);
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
            if (tokens > 0 && tokens + OUTPUT + 32 <= CONTEXT) {
                // A02 clears its KV memory each generation; Java supplies only currently selected turns.
                String answer = decode(bridge.generateP2(handle, roleArray, textArray, OUTPUT, system));
                if (answer.isEmpty()) throw new IllegalStateException();
                return answer;
            }
        }
        return null;
    }
}
