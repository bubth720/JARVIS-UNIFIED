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

    static void load(SealedNativeBridge bridge, long handle, Path model, long size, String sha) throws Exception {
        try (FileInputStream source = new FileInputStream(model.toFile())) {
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
            bridge.begin(handle);
            byte[][] roles = {utf8("user")};
            byte[][] turns = {utf8(prompt)};
            byte[] system = utf8(SYSTEM);
            int tokens = bridge.countTurnsTokens(handle, system, roles, turns);
            if (tokens <= 0 || tokens + OUTPUT + 32 > CONTEXT) throw new IllegalArgumentException("Entrée trop longue pour le contexte");
            return bridge.generateP2(handle, roles, turns, OUTPUT, system);
        } finally {
            try { bridge.unload(handle); } finally { bridge.destroy(handle); }
        }
    }
}
