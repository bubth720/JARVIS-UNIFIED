#!/usr/bin/env bash
# GENESIS 1.2 lot M: A02 tower profile host suite (Linux only). Builds the separate tower library
# (a02/native/tower), replays the phone snapshot suite and the tower snapshot suite, checks the exported tower symbols, then runs TowerProfileTest.
# Optional: $1 = hash-verified GGUF path, $2 = its sha256 (Linux host only, never tower-hardware proof).
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")/.." && pwd)"
"$root/tools/prepare-native.sh"
cmake -S "$root/a02/native/tower" -B "$root/build/a02-tower" -DLLAMA_SOURCE_DIR="$root/.deps/llama.cpp" -DCMAKE_BUILD_TYPE=Release
cmake --build "$root/build/a02-tower" --target jarvis_llm_a02 a02_snapshot_test a02_tower_snapshot_test -j"$(nproc)"
ctest --test-dir "$root/build/a02-tower" --output-on-failure
lib="$root/build/a02-tower/libjarvis_llm_a02.so"
if nm -D --defined-only "$lib" | grep -q 'Java_fr_jarvis_llm_engine_NativeBridge_load$'; then
    echo 'A02_PATH_LOADER_EXPORTED' >&2; exit 1
fi
symbols="$(nm -D --defined-only "$lib")"
for entry in loadSealedFdTower beginTower cachedTokens generateStreamTurnsTower unloadTower destroyTower loadSealedFd generateStreamTurns; do
    grep -q "SealedNativeBridge_${entry}\$" <<< "$symbols" || { echo "A02_TOWER_ENTRY_MISSING $entry" >&2; exit 1; }
done
mkdir -p "$root/build/a02-tower-jni"
javac -encoding UTF-8 -d "$root/build/a02-tower-jni" "$root/a02/tests/jni/SealedNativeBridge.java" \
    "$root/a02/tests/jni/legacy/LegacyPathProbe.java" "$root/a02/tests/jni/tower/TowerProfileTest.java"
timeout 900 java --add-opens java.base/java.io=ALL-UNNAMED -Dstdout.encoding=UTF-8 -Djava.library.path="$root/build/a02-tower" \
    -cp "$root/build/a02-tower-jni" fr.jarvis.llm.a02.TowerProfileTest "$@"
