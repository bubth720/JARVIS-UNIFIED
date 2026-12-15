#pragma once
// GENESIS 1.2 lot M: "tower" profile of the Linux A02 library (owner decision of 2026-12-15).
//
// Compiled ONLY into the tower library (a02/native/tower/CMakeLists.txt), which CMake refuses for Android and
// for any non-Linux system. The protected engine (app/src/main/cpp/bridge.cpp, native_configuration.h,
// model_check.h) and the phone A02 files pinned by the frozen V1 lock are NOT modified: this header is included
// by a02_tower_bridge.cpp after the unchanged a02_bridge.cpp and reuses its functions (format, validate_p2,
// SynchronousStream, EngineCallPin, the 90 s/explicit deadlines, cancellation).
//
// What the tower profile changes, and only for an engine loaded through loadSealedFdTower() and driven through
// the *Tower entry points:
//   - admitted weights: Qwen3, Qwen3 MoE or Gemma 4, Q4_K_M only, 0.4 to 40 billion parameters, <= 24 GiB
//     (still the sealed, re-hashed memfd copy of a02_snapshot.h; same identity check);
//   - context 512..8192 (multiple of 256), 1..16 threads, decode batches of 512, output ceiling 1024 tokens;
//   - prompt cache: the KV entries of the longest prefix shared with the previous request (fixed rules + the
//     owner's instruction for Pandore) are kept, so only the new part of the prompt is computed;
//   - Gemma 4: no Qwen3 "empty thinking" prefill in its prompt.
// What does not change: CPU-only placement, F16 KV cache, P2 validation of every text and of the instruction,
// the fixed rules that precede the instruction, cancellation, end-of-generation stop, no silent truncation.
#ifdef JARVIS_A02_TOWER
#include <mutex>
#include <unordered_map>
#include <vector>

namespace jarvis_tower {
constexpr int kMaxContext = 8192;
constexpr int kMaxThreads = 16;
constexpr int kOutputTokens = 1024;
constexpr const char * kThinkPrefill = "<think>\n\n</think>\n\n";

inline llama_context_params context_params(int context, int threads, Cancellation * stop) {
    if (context < 512 || context > kMaxContext || context % 256 != 0 || threads < 1 || threads > kMaxThreads)
        throw std::runtime_error("Configuration native refusée");
    auto cp = llama_context_default_params();
    cp.n_ctx = context;
    cp.n_batch = 512;
    cp.n_ubatch = 512;
    cp.n_threads = threads; cp.n_threads_batch = threads;
    cp.type_k = GGML_TYPE_F16; cp.type_v = GGML_TYPE_F16;
    cp.offload_kqv = false; cp.op_offload = false;
    cp.abort_callback = Cancellation::abort; cp.abort_callback_data = stop;
    cp.no_perf = true;
    return cp;
}

inline bool architecture(const std::string & arch) { return arch == "qwen3" || arch == "qwen3moe" || arch == "gemma4"; }

/** Same shape checks as the protected validate_metadata(), with the tower architectures and size range. */
inline void validate_metadata(const gguf_context * meta, uint32_t allowed_ftype) {
    if (!meta) throw std::runtime_error("Métadonnées GGUF invalides");
    const auto arch = gguf_find_key(meta, "general.architecture");
    const auto type = gguf_find_key(meta, "general.file_type");
    if (arch < 0 || gguf_get_kv_type(meta, arch) != GGUF_TYPE_STRING || !architecture(gguf_get_val_str(meta, arch)) ||
        type < 0 || gguf_get_kv_type(meta, type) != GGUF_TYPE_UINT32 || gguf_get_val_u32(meta, type) != allowed_ftype)
        throw std::runtime_error("Architecture du profil tour et Q4_K_M requis");
    const auto nt = gguf_get_n_tensors(meta);
    if (nt <= 0 || nt > 4000) throw std::runtime_error("Nombre de tenseurs refusé");
    uint64_t count = 0;
    const uint64_t maximum = 40'000'000'000ULL, minimum = 400'000'000ULL;
    for (int64_t i = 0; i < nt; ++i) {
        const auto * ne = gguf_get_tensor_ne(meta, i);
        uint64_t elements = 1;
        for (int d = 0; d < GGML_MAX_DIMS; ++d) {
            if (ne[d] <= 0 || static_cast<uint64_t>(ne[d]) > maximum / elements)
                throw std::runtime_error("Dimensions du modèle refusées");
            elements *= ne[d];
        }
        if (elements > maximum - count) throw std::runtime_error("Modèle trop grand pour le profil tour");
        count += elements;
    }
    if (count < minimum) throw std::runtime_error("Modèle incompatible avec le profil tour");
}

struct State { bool think = true; std::vector<llama_token> cached; };
std::mutex g_mutex;
std::unordered_map<jlong, State> g_state;   // only handles loaded through the tower entry point

inline bool is_tower(jlong h) { std::lock_guard<std::mutex> lock(g_mutex); return g_state.count(h) != 0; }
inline void forget(jlong h) { std::lock_guard<std::mutex> lock(g_mutex); g_state.erase(h); }
inline State snapshot(jlong h) {
    std::lock_guard<std::mutex> lock(g_mutex);
    auto found = g_state.find(h);
    if (found == g_state.end()) throw std::runtime_error("Profil tour absent");
    return found->second;
}
inline void store(jlong h, State state) { std::lock_guard<std::mutex> lock(g_mutex); g_state[h] = std::move(state); }
}

/** Tower loader. Not exported: only a02_bridge.cpp calls it, after the sealed, hash-verified snapshot. */
static void tower_path_load(JNIEnv * env, jlong h, jbyteArray path, jint context, jint threads) {
    std::optional<EngineCallPin> pin;
    bool entered = false;
    jarvis_tower::forget(h);
    try {
        pin.emplace(h);
        require_not_streaming(h);
        entered = true;
        auto & e = engine(h);
        auto cp = jarvis_tower::context_params(context, threads, &e.cancel);
        check(e); e.unload();
        const auto filename = bytes(env, path);
        std::unique_ptr<gguf_context, decltype(&gguf_free)> meta(gguf_init_from_file(filename.c_str(), {true, nullptr}), gguf_free);
        jarvis_tower::validate_metadata(meta.get(), LLAMA_FTYPE_MOSTLY_Q4_K_M);
        meta.reset(); check(e);
        auto params = llama_model_default_params();
        params.n_gpu_layers = 0;
        params.load_mode = LLAMA_LOAD_MODE_MMAP;
        params.progress_callback = Cancellation::progress;
        params.progress_callback_user_data = &e.cancel;
        e.model = llama_model_load_from_file(filename.c_str(), params);
        if (!e.model) throw std::runtime_error("Chargement refusé, interrompu ou GGUF incompatible");
        check(e);
        char arch[32] = {};
        llama_model_meta_val_str(e.model, "general.architecture", arch, sizeof(arch));
        const auto count = llama_model_n_params(e.model);
        if (!jarvis_tower::architecture(arch) || count < 400'000'000 || count > 40'000'000'000ULL)
            throw std::runtime_error("Modèle hors du profil tour");
        e.ctx = llama_init_from_model(e.model, cp);
        if (!e.ctx) throw std::runtime_error("Création du contexte impossible");
        e.context = llama_n_ctx(e.ctx); e.batch = llama_n_batch(e.ctx);
        e.max_output = jarvis_tower::kOutputTokens;
        check(e);
        jarvis_tower::State state;
        state.think = std::string(arch) != "gemma4";
        jarvis_tower::store(h, std::move(state));
    } catch (const std::exception & ex) { if (entered && h) engine(h).unload(); jarvis_tower::forget(h); error(env, ex); }
}

/** Tower generation (streamed). Texts are already P2-validated by the caller; the instruction is validated here. */
static void tower_generate(jlong h, const std::vector<std::string> & roles, const std::vector<std::string> & texts,
    int maxTokens, const std::string & custom, int contextLimit, SynchronousStream & stream) {
    auto state = jarvis_tower::snapshot(h);
    auto & e = engine(h); check(e);
    try {
        if (!e.ctx || maxTokens < 1 || maxTokens > e.max_output) throw std::runtime_error("Moteur non prêt ou sortie hors budget");
        if (contextLimit < 512 || contextLimit > e.context || contextLimit % 256 != 0) throw std::runtime_error("Contexte P2 invalide");
        auto prompt = format(e, roles, texts, 0, &custom);
        const std::string prefill(jarvis_tower::kThinkPrefill);
        if (!state.think && prompt.size() >= prefill.size() && prompt.compare(prompt.size() - prefill.size(), prefill.size(), prefill) == 0)
            prompt.resize(prompt.size() - prefill.size());
        const auto * vocab = llama_model_get_vocab(e.model);
        std::vector<llama_token> tokens(e.context);
        const int n = llama_tokenize(vocab, prompt.data(), prompt.size(), tokens.data(), tokens.size(), true, true);
        if (n <= 0 || n + maxTokens + 8 > contextLimit) throw std::runtime_error("P2_CONTEXT_EXCEEDED");
        stream.prepared(prompt, llama_model_chat_template(e.model, nullptr), n);
        // Longest shared prefix with the previous request; the last prompt token is always decoded again.
        int reuse = 0;
        const int limit = std::min<int>(n - 1, static_cast<int>(state.cached.size()));
        while (reuse < limit && state.cached[reuse] == tokens[reuse]) ++reuse;
        state.cached.clear();
        jarvis_tower::store(h, state);   // the KV state is unknown until this request succeeds
        if (reuse > 0 && !llama_memory_seq_rm(llama_get_memory(e.ctx), 0, reuse, -1)) reuse = 0;
        if (reuse == 0) llama_memory_clear(llama_get_memory(e.ctx), true);
        for (int offset = reuse; offset < n; offset += e.batch) {
            check(e);
            auto batch = llama_batch_get_one(tokens.data() + offset, std::min(e.batch, n - offset));
            if (llama_decode(e.ctx, batch) != 0) throw std::runtime_error("Préparation interrompue ou impossible");
        }
        std::vector<llama_token> kept(tokens.begin(), tokens.begin() + n);
        std::unique_ptr<llama_sampler, decltype(&llama_sampler_free)> sampler(llama_sampler_init_greedy(), llama_sampler_free);
        std::vector<char> piece(256);
        for (int i = 0; i < maxTokens; ++i) {
            check(e);
            llama_token token = llama_sampler_sample(sampler.get(), e.ctx, -1);
            if (llama_vocab_is_eog(vocab, token)) break;
            stream.sampled();
            int length = llama_token_to_piece(vocab, token, piece.data(), piece.size(), 0, false);
            if (length < 0) {
                if (length == INT32_MIN || -length > static_cast<int>(jarvis::perf03::kMaxTextBytes)) throw std::runtime_error("STREAM_PIECE_LIMIT");
                piece.resize(-length); length = llama_token_to_piece(vocab, token, piece.data(), piece.size(), 0, false);
            }
            if (length < 0) throw std::runtime_error("Token invalide");
            stream.piece(piece.data(), static_cast<size_t>(length));
            if (i + 1 < maxTokens) {
                auto batch = llama_batch_get_one(&token, 1);
                if (llama_decode(e.ctx, batch) != 0) throw std::runtime_error("Génération interrompue ou impossible");
                kept.push_back(token);
            }
        }
        check(e);
        state.cached = std::move(kept);
        jarvis_tower::store(h, std::move(state));
        stream.complete();
    } catch (const std::exception &) {
        stream.failed();
    }
}
#endif
