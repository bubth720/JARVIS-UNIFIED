package fr.jarvis.llm.a02;

import java.io.File;
import java.io.FileInputStream;
import java.nio.file.Files;

/**
 * GENESIS 1.2 lot M: host JNI test of the tower profile (library built with -DJARVIS_A02_TOWER=ON, Linux only).
 * Synthetic part (no model): every tower bound is refused outside its range and the phone path is untouched.
 * Real part (args: GGUF path + sha256): tower load, two streamed answers, prompt cache kept between requests.
 * This is a Linux host test, never an Android or tower-hardware qualification.
 */
public final class TowerProfileTest {
    static int passed = 0;
    static void check(boolean ok, String name) { if (!ok) throw new AssertionError(name); passed++; System.out.println("PASS " + name); }
    static String refusal(Runnable r) { try { r.run(); return "ADMITTED"; } catch (IllegalStateException e) { return e.getMessage(); } }
    static byte[] b(String s) { return SealedNativeBridge.b(s); }

    public static void main(String[] args) throws Exception {
        SealedNativeBridge n = new SealedNativeBridge();
        long h = n.create();
        check(refusal(() -> n.beginTower(h, 999)).contains("Délai"), "tower-deadline-below-1s-refused");
        check(refusal(() -> n.beginTower(h, 900_001)).contains("Délai"), "tower-deadline-over-15min-refused");
        n.beginTower(h, 60_000);
        check(!refusal(() -> n.cachedTokens(h)).equals("ADMITTED"), "cache-query-without-tower-load-refused");

        File junk = File.createTempFile("a02-tower-junk", ".gguf"); junk.deleteOnExit();
        byte[] bytes = new byte[128 * 1024]; for (int i = 0; i < bytes.length; i++) bytes[i] = (byte) (i * 17);
        Files.write(junk.toPath(), bytes);
        String sha = SealedNativeBridge.sha256(junk);
        long budget = 1L << 30;
        try (FileInputStream in = new FileInputStream(junk)) {
            int src = SealedNativeBridge.fd(in);
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), budget, 8448, 4)).contains("Configuration"), "context-over-8192-refused");
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), budget, 1000, 4)).contains("Configuration"), "context-not-multiple-of-256-refused");
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), budget, 8192, 17)).contains("Configuration"), "threads-over-16-refused");
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), budget, 8192, 0)).contains("Configuration"), "threads-zero-refused");
            String r = refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), budget, 8192, 6));
            check(!r.equals("ADMITTED") && !r.startsWith("A02_"), "malformed-gguf-refused-after-sealing: " + r.split("\\|")[0].strip());
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b("0".repeat(64)), budget, 8192, 6)).equals("A02_DIGEST_REFUSED"), "wrong-sha-refused");
            check(refusal(() -> n.loadSealedFdTower(h, src, bytes.length, b(sha), bytes.length, 8192, 6)).equals("A02_MEMORY_BUDGET_REFUSED"), "budget-refused");
            check(refusal(() -> n.loadSealedFdTower(h, src, (24L << 30) + 1, b(sha), 26L << 30, 8192, 6)).equals("A02_SIZE_REFUSED"), "size-over-24GiB-refused");
            check(refusal(() -> n.loadSealedFd(h, src, (2L << 30) + 1, b(sha), 3L << 30, 768, 1, false)).equals("A02_SIZE_REFUSED"), "phone-entry-keeps-2GiB-cap");
        }
        if (args.length == 2) real(n, h, new File(args[0]), args[1]);
        n.unloadTower(h); n.destroyTower(h);
        System.out.println("{\"suite\":\"a02-tower-jni\",\"platform\":\"linux-host-x86_64\",\"passed\":" + passed
            + ",\"realModel\":" + (args.length == 2) + ",\"towerHardware\":false}");
    }

    static void real(SealedNativeBridge n, long h, File model, String sha) throws Exception {
        try (FileInputStream in = new FileInputStream(model)) {
            n.beginTower(h, 900_000);
            n.loadSealedFdTower(h, SealedNativeBridge.fd(in), model.length(), b(sha), model.length() + (1L << 30), 2048, 2);
        }
        check(n.cachedTokens(h) == 0, "real-tower-load-empty-cache");
        byte[] system = b("Tu es Pandore, l'amie conseillère du propriétaire. Tutoie-le. Réponds en une phrase.");
        long[] first = new long[2];
        String[] answers = new String[2];
        String[] questions = {"Quelle est la capitale de la France ?", "Combien font deux plus deux ?"};
        for (int i = 0; i < 2; i++) {
            var sink = new SealedNativeBridge.Sink();
            n.beginTower(h, 120_000);
            long start = System.nanoTime();
            int term = n.generateStreamTurnsTower(h, system, new byte[][]{b("user")}, new byte[][]{b(questions[i])}, 48, 2048, b("e".repeat(64)), sink);
            check(term == 2 && !sink.text.toString().isBlank(), "real-tower-stream-" + i);
            first[i] = (sink.firstNanos - start) / 1_000_000;
            answers[i] = sink.text.toString().strip();
            check(n.cachedTokens(h) > sink.inputTokens / 2, "real-tower-cache-kept-" + i);
        }
        System.out.println("TOWER-REAL {\"firstTokenMs\":[" + first[0] + "," + first[1] + "],\"answers\":["
            + SealedNativeBridge.json(answers[0]) + "," + SealedNativeBridge.json(answers[1]) + "]}");
    }
}
