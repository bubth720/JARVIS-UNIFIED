"""Measure Pandore's voice path with the real 0.6B through jarvis-llm and a SIMULATED synthesizer (fixed delay)."""
import json, os, subprocess, sys, time, tempfile
from pathlib import Path
L = Path(sys.argv[1]); model = sys.argv[2]
sys.path[:0] = [str(L), str(L / "voice"), str(L / "pandore")]
import llm_server, speaker as spk
root = Path(tempfile.mkdtemp())
proc = subprocess.Popen([sys.executable, str(L / "llm_server.py"), model], env=dict(os.environ, JARVIS_ROOT=str(root)),
                        stdout=subprocess.PIPE, text=True)
assert json.loads(proc.stdout.readline())["state"] == "ready"
class Sim:
    def synthesize(self, p, t): time.sleep(0.3); return b"x"
class Play:
    def play(self, a, started): started(); time.sleep(0.05)
data = {"schema": "x", "profiles": {"calme": {"profile_id": "sim", "authorized": True}}}
try:
    out = spk.bench(root, lambda: spk.Speaker(Sim(), Play(), data))
finally:
    proc.terminate(); proc.wait(30)
out["synthesis"] = "simulée, 300 ms par phrase"
print(json.dumps(out, ensure_ascii=False, indent=1))
