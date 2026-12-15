// GENESIS 1.2 lot M: A02 "tower" library (Linux host only, built from a02/native/tower/CMakeLists.txt).
//
// This translation unit includes the phone A02 bridge UNCHANGED (a02_bridge.cpp, which itself includes the
// protected engine bridge.cpp): every phone entry point is exported as is and keeps its limits. It then adds
// separate *Tower entry points; only they consult the tower state of a02_tower.h, so a handle loaded through
// the phone loadSealedFd() never takes the tower path. Files pinned by the frozen V1 lock of the phone build
// (CMakeLists.txt, a02_bridge.cpp, a02_snapshot.h) are not modified.
#ifndef JARVIS_A02_TOWER
#error "a02_tower_bridge.cpp is the Linux tower library: build a02/native/tower/CMakeLists.txt"
#endif

#include "a02_bridge.cpp"
#include "a02_tower_snapshot.h"
#include "a02_tower.h"

/**
 * Tower load: the phone sealed-load sequence (snapshot -> seal -> re-hash -> loader served only from the sealed
 * descriptor -> source inode must not be mapped), with the tower cap and the tower loader (Qwen3 / Qwen3 MoE /
 * Gemma 4, Q4_K_M, context <= 8192, threads <= 16). Call beginTower() first: a multi-GB copy outlives 90 s.
 */
extern "C" JNIEXPORT jbyteArray JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_loadSealedFdTower(
    JNIEnv * env, jobject, jlong h, jint sourceFd, jlong exactSize, jbyteArray expectedSha,
    jlong memoryBudgetBytes, jint context, jint threads) {
    int owned = -1;
    try {
        jarvis_a02::SnapshotRequest request;
        request.sourceFd = sourceFd; request.exactSize = exactSize;
        request.expectedSha256 = bytes(env, expectedSha); request.memoryBudgetBytes = memoryBudgetBytes;
        struct stat source {};
        if (sourceFd < 0 || fstat(sourceFd, &source) != 0) throw std::runtime_error("A02_INVALID_FD");
        jarvis_a02::SnapshotTrace trace;
        forget_output_policy(h);
        jarvis_tower::forget(h);
        {
            EngineCallPin pin(h);
            require_not_streaming(h);
            auto & e = engine(h);
            check(e);
            e.unload();
            owned = jarvis_a02::tower_sealed_snapshot(request, [&e] { return e.cancel.stopped(); }, &trace);
        }
        const std::string procPath = jarvis_a02::proc_path_for(owned, trace);
        jbyteArray path = to_bytes(env, procPath);
        if (!path) throw std::runtime_error("A02_JNI_ALLOCATION_REFUSED");
        int sealedOpens = 0, privateMaps = 0;
        {
            SealedOpenScope scope(owned, procPath, trace.inode, trace.device);
            LlamaLogCapture capture;
            tower_path_load(env, h, path, context, threads);
            sealedOpens = t_sealed_opens; privateMaps = t_private_maps;
            if (env->ExceptionCheck()) rethrow_with_llama_tail(env);
        }
        env->DeleteLocalRef(path);
        if (env->ExceptionCheck()) { close(owned); jarvis_tower::forget(h); return nullptr; }
        const auto proof = inspect_maps(trace.inode, static_cast<unsigned long long>(source.st_ino));
        close(owned); owned = -1;
        if (proof.sourceMapped) {
            try { EngineCallPin pin(h); engine(h).unload(); } catch (...) {}
            jarvis_tower::forget(h);
            throw std::runtime_error("A02_SOURCE_MAPPED_REFUSED");
        }
        std::ostringstream json;
        json << "{\"a02\":\"tower-v1\",\"size\":" << trace.size
             << ",\"copiedSha256\":\"" << json_escape(trace.copiedSha256) << "\""
             << ",\"sealedSha256\":\"" << json_escape(trace.sealedSha256) << "\""
             << ",\"seals\":" << trace.seals
             << ",\"loaderPath\":\"/proc/self/fd/<sealed>\""
             << ",\"loaderOpensServedFromSealedFd\":" << sealedOpens
             << ",\"readOnlyPrivateMapsOfSealedFd\":" << privateMaps
             << ",\"sealedInodeMapped\":" << (proof.sealedMapped ? "true" : "false")
             << ",\"sourceInodeMapped\":false"
             << ",\"pathLoaderExported\":false"
             << ",\"towerOutputCeiling\":" << jarvis_tower::kOutputTokens << "}";
        return to_bytes(env, json.str());
    } catch (const std::exception & ex) {
        if (owned >= 0) close(owned);
        jarvis_tower::forget(h);
        error(env, ex);
        return nullptr;
    }
}

/** Tower only: per-request deadline in [1 s, 15 min] (long Gemma 4 answers, multi-GB loads). */
extern "C" JNIEXPORT void JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_beginTower(JNIEnv * env, jobject, jlong h, jlong timeoutMs) {
    try {
        if (timeoutMs < 1000 || timeoutMs > 900'000) throw std::runtime_error("Délai refusé");
        std::lock_guard<std::mutex> lock(stream_registry_mutex);
        auto found = stream_registry.find(h);
        if (found == stream_registry.end() || found->second.busy) throw std::runtime_error("STALE_OR_BUSY_ENGINE");
        found->second.value->cancel.begin(timeoutMs);
    } catch (const std::exception & ex) { error(env, ex); }
}

/** Tower only: number of prompt tokens whose KV entries are currently kept for the next request. */
extern "C" JNIEXPORT jint JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_cachedTokens(JNIEnv * env, jobject, jlong h) {
    try { EngineCallPin pin(h); return static_cast<jint>(jarvis_tower::snapshot(h).cached.size()); }
    catch (const std::exception & ex) { error(env, ex); return -1; }
}

/**
 * Tower generation: same P2 checks as generateStreamTurns (context limit, instruction validation and size,
 * SynchronousStream, cancellation), on an engine loaded by loadSealedFdTower only.
 */
extern "C" JNIEXPORT jint JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_generateStreamTurnsTower(
    JNIEnv * env, jobject, jlong h, jbyteArray system, jobjectArray roles, jobjectArray texts, jint maxTokens,
    jint contextLimit, jbyteArray binding, jobject callback) {
    try {
        EngineCallPin pin(h, true);
        auto & e = engine(h);
        SynchronousStream stream(env, callback, binding, e);
        try {
            if (!jarvis_tower::is_tower(h)) throw std::runtime_error("A02_NOT_A_TOWER_ENGINE");
            if (contextLimit < 512 || contextLimit > e.context || contextLimit % 256 != 0)
                throw std::runtime_error("Contexte P2 invalide");
            const auto custom = bytes(env, system);
            if (env->ExceptionCheck()) throw JavaCallbackPending();
            validate_p2(custom, true);
            if (custom.size() > 8192) throw std::runtime_error("Système hors limites");
            std::vector<std::string> roleTexts, turnTexts;
            read_turns(env, roles, texts, roleTexts, turnTexts);
            tower_generate(h, roleTexts, turnTexts, maxTokens, custom, contextLimit, stream);
        } catch (const std::exception &) { stream.failed(); }
        return stream.terminal();
    } catch (const std::exception & ex) { error(env, ex); return 4; }
}

/** Tower unload/destroy: forget the tower state (prompt cache), then the unchanged phone entry points. */
extern "C" JNIEXPORT void JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_unloadTower(JNIEnv * env, jobject o, jlong h) {
    jarvis_tower::forget(h);
    Java_fr_jarvis_llm_a02_SealedNativeBridge_unload(env, o, h);
}
extern "C" JNIEXPORT void JNICALL Java_fr_jarvis_llm_a02_SealedNativeBridge_destroyTower(JNIEnv * env, jobject o, jlong h) {
    jarvis_tower::forget(h);
    Java_fr_jarvis_llm_a02_SealedNativeBridge_destroy(env, o, h);
}
