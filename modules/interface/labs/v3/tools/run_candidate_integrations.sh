#!/usr/bin/env bash
# Run only after the baseline tests and with their installed app/test APKs. CI fixture only.
set -euo pipefail
api=$1 res=$2 out=$3
run_case() {
  local label="$1" cl="$2" seconds="$3"
  shift 3
  if timeout "$seconds" adb shell am instrument -w -r -e class "fr.jarvis.v3.$cl" "$@" fr.jarvis.v3.test/androidx.test.runner.AndroidJUnitRunner > "$out/$label.txt" 2>&1 && grep -q '^OK (1 test)' "$out/$label.txt"; then
    echo "PASS $label" | tee -a "$out/beta-results.txt"
  else
    echo "FAIL $label" | tee -a "$out/beta-results.txt"
    tail -n 40 "$out/$label.txt"
    return 1
  fi
}
run_case servicesPdfPageCitation ServicesPdfTest 180
if [[ "$api" == 35 ]]; then
  path=/data/local/tmp/jarvis-1p7b.gguf
  trap 'timeout 30 adb shell rm -f "$path" || true' EXIT
  timeout 180 adb push "$res/llm-1p7b.gguf" "$path"
  timeout 30 adb shell chmod 644 "$path"
  run_case experimental1p7bRealTurn ExperimentalModelRuntimeTest 660 -e modelPath "$path"
fi
