package fr.jarvis.llm.a02;

import java.io.FileInputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/** One offline turn using the same sealed-descriptor JNI bridge as the A02 host qualification. */
public final class LinuxPreview {
    static final int MAX_INPUT_BYTES = 4096;
    static final int CONTEXT = 768;
    static final int THREADS = 1;
    static final int OUTPUT = 96;
    static final long MODEL_BUDGET = 3L << 30;
    static final String SYSTEM =
        "Tu es JARVIS, un assistant local. Réponds clairement en français. Si tu ne sais pas, dis-le. /no_think";

    public static void main(String[] args) {
        try {
            if (args.length != 3 || !args[2].matches("[0-9a-f]{64}")) {
                throw new IllegalArgumentException("Invalid model metadata");
            }
            Path model = Path.of(args[0]);
            long expectedSize = Long.parseLong(args[1]);
            if (expectedSize <= 0 || !Files.isRegularFile(model) || Files.size(model) != expectedSize) {
                throw new IllegalArgumentException("Fichier modèle absent ou taille incorrecte");
            }
            byte[] data = System.in.readNBytes(MAX_INPUT_BYTES + 1);
            if (data.length == 0 || data.length > MAX_INPUT_BYTES) {
                throw new IllegalArgumentException("Entrée vide ou supérieure à 4096 octets");
            }
            String prompt = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(data)).toString().strip();
            if (prompt.isEmpty() || prompt.indexOf(0) >= 0) {
                throw new IllegalArgumentException("Entrée vide ou contenant un octet NUL");
            }
            byte[] answer = infer(model, expectedSize, args[2], prompt);
            String message = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(answer)).toString().strip();
            if (message.isEmpty()) throw new IllegalStateException("Le modèle n’a produit aucune réponse");
            System.out.println(message);
        } catch (Exception | LinkageError failure) {
            // Fixed diagnostics avoid echoing user input or arbitrary paths from caught exceptions.
            String detail = failure instanceof IllegalArgumentException && (failure.getMessage() == null ||
                failure.getMessage().startsWith("Fichier modèle") || failure.getMessage().startsWith("Entrée"))
                ? failure.getMessage() : "chargement ou inférence A02 refusés";
            System.err.println("JARVIS : " + detail);
            System.exit(1);
        }
    }

    static byte[] utf8(String value) { return value.getBytes(StandardCharsets.UTF_8); }

    // Declared size class of the pinned model ("small" = 0.6B, "standard" = 1.7B). The native engine still
    // validates the weights against that class; an unknown value is refused, never guessed.
    static boolean smallProfile() {
        String value = System.getProperty("jarvis.model.profile", "standard");
        if (value.equals("small")) return true;
        if (value.equals("standard")) return false;
        throw new IllegalArgumentException("Profil de modèle inconnu");
    }

    // GENESIS 1.2 lot M: "tower" engine profile, explicit (-Djarvis.engine.profile=tower) and only usable with a
    // library built with JARVIS_A02_TOWER. The phone profile (default) keeps every bound above.
    static final long TOWER_MODEL_BUDGET = 25L << 30;
    static boolean tower() {
        String value = System.getProperty("jarvis.engine.profile", "phone");
        if (value.equals("tower")) return true;
        if (value.equals("phone")) return false;
        throw new IllegalArgumentException("Profil moteur inconnu");
    }
    static int bounded(String key, int fallback, int min, int max) {
        int value = Integer.parseInt(System.getProperty(key, Integer.toString(fallback)));
        if (value < min || value > max) throw new IllegalArgumentException("Réglage moteur hors bornes");
        return value;
    }
    static int context() { return tower() ? bounded("jarvis.engine.context", 8192, 512, 8192) : CONTEXT; }
    static int threads() { return tower() ? bounded("jarvis.engine.threads", 6, 1, 16) : THREADS; }
    static int output() { return tower() ? bounded("jarvis.engine.output", 512, 16, 1024) : OUTPUT; }
    static void begin(SealedNativeBridge bridge, long handle) {
        if (tower()) bridge.beginTower(handle, 600_000L); else bridge.begin(handle);
    }

    /** Collects a streamed answer (tower profile: every generation goes through the tower path with its cache). */
    static final class Collector {
        final StringBuilder text = new StringBuilder(); int terminal = -1;
        public boolean onNativePrepared(byte[] rendered, byte[] template, int inputTokens) { return inputTokens > 0 && rendered.length > 0; }
        public int onNativeEvent(byte[] binding, int kind, int sequence, byte[] bytes, int sampled, long firstTokenNanos, int clock) {
            if (kind == 1) text.append(new String(bytes, StandardCharsets.UTF_8)); else if (kind >= 2) terminal = kind;
            return 0;
        }
    }

    /** One answer: phone profile = the protected generateP2 path; tower profile = the streamed tower path. */
    static byte[] complete(SealedNativeBridge bridge, long handle, byte[][] roles, byte[][] turns, int max, byte[] system) throws Exception {
        if (!tower()) return bridge.generateP2(handle, roles, turns, max, system);
        var sink = new Collector();
        byte[] binding = utf8("0".repeat(64));
        int terminal = tower() ? bridge.generateStreamTurnsTower(handle, system, roles, turns, max, context(), binding, sink)
            : bridge.generateStreamTurns(handle, system, roles, turns, max, context(), binding, sink);
        if (terminal != 2) throw new IllegalStateException("A02 tower generation");
        return utf8(sink.text.toString());
    }

    static void load(SealedNativeBridge bridge, long handle, Path model, long size, String sha) throws Exception {
        try (FileInputStream source = new FileInputStream(model.toFile())) {
            if (tower()) {
                if (context() % 256 != 0) throw new IllegalArgumentException("Contexte multiple de 256 requis");
                bridge.beginTower(handle, 900_000L);
                bridge.loadSealedFdTower(handle, SealedNativeBridge.fd(source), size, utf8(sha), TOWER_MODEL_BUDGET, context(), threads());
                return;
            }
            bridge.begin(handle);
            bridge.loadSealedFd(handle, SealedNativeBridge.fd(source), size, utf8(sha), MODEL_BUDGET, CONTEXT, THREADS, smallProfile());
        }
    }

    private static byte[] infer(Path model, long expectedSize, String sha, String prompt) throws Exception {
        SealedNativeBridge bridge = new SealedNativeBridge();
        long handle = bridge.create();
        if (handle <= 0) throw new IllegalStateException("A02 init");
        try {
            load(bridge, handle, model, expectedSize, sha);
            begin(bridge, handle);
            byte[][] roles = {utf8("user")};
            byte[][] turns = {utf8(prompt)};
            byte[] system = utf8(SYSTEM);
            int tokens = bridge.countTurnsTokens(handle, system, roles, turns);
            if (tokens <= 0 || tokens + output() + 32 > context()) throw new IllegalArgumentException("Entrée trop longue pour le contexte");
            return complete(bridge, handle, roles, turns, output(), system);
        } finally {
            if (tower()) { try { bridge.unloadTower(handle); } finally { bridge.destroyTower(handle); } }
            else { try { bridge.unload(handle); } finally { bridge.destroy(handle); } }
        }
    }
}
