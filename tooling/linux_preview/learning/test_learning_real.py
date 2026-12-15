"""Opt-in: the learning loop with the REAL backend (PyTorch + PEFT LoRA on Qwen3 0.6B, merge, GGUF Q4_K_M).

Set JARVIS_LEARNING_REAL=1, JARVIS_LEARNING_PYTHON (venv with torch/peft), JARVIS_LEARNING_STUDENT_DIR (pinned
Qwen3-0.6B files), JARVIS_LLAMA_CPP_DIR (pinned llama.cpp checkout), JARVIS_LLAMA_CPP_BIN (llama-quantize,
llama-simple). Optional JARVIS_LEARNING_REAL_MODE (short|night, default night), JARVIS_LEARNING_REAL_STEPS and JARVIS_LEARNING_REAL_REPORT: where to write the measured metrics (JSON).
Outcome-neutral: it records whether the real gates promote or reject, and checks the loop's mechanics.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
for sub in ("autonomy", "memory", "skills"):
    sys.path.insert(0, str(LINUX / sub))
sys.path.insert(0, str(HERE))

REAL = os.getenv("JARVIS_LEARNING_REAL") == "1"


@unittest.skipUnless(REAL, "Set JARVIS_LEARNING_REAL=1 and the backend paths (see module docstring)")
class RealLoop(unittest.TestCase):
    def test_real_lora_loop_on_qwen3_0_6b(self):
        os.environ["JARVIS_LEARNING_BACKEND"] = "peft"
        import missions as m
        import consented_memory as cm
        import loop
        root = Path(tempfile.mkdtemp(prefix="jarvis-real-"))
        state = root / "state"
        state.mkdir(mode=0o700)
        report = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "student": "0.6b"}
        with m.connect(state / "missions.sqlite3") as db:
            loop.set_student(db, "0.6b")
            m.grant(db, "dataset_curate_v1", 1, 1)
            m.grant(db, "train_adapter_v1", 2, 1)
            session = str(uuid.uuid4())
            for r in loop.jsonl(HERE / "data" / "synthetic-owner.jsonl"):
                c = cm.propose(db, session, r["fact"])
                _, mid, _ = cm.decide(db, c["candidate"], session, r["fact"], "ACCEPT")
                cm.set_learnable(db, mid, r["fact"], True)
            mode = os.getenv("JARVIS_LEARNING_REAL_MODE", "night")
            if os.getenv("JARVIS_LEARNING_REAL_STEPS"):
                m.set_control(db, f"learning_steps_{mode}", os.environ["JARVIS_LEARNING_REAL_STEPS"])
                report["steps"] = int(os.environ["JARVIS_LEARNING_REAL_STEPS"])
            report["mode"] = mode
            t = time.time()
            night = loop.cycle(db, state, mode)
            report["cycle_seconds"] = round(time.time() - t, 1)
            self.assertEqual([x["state"] for x in night["ran"]], ["done", "done"], m.journal(db, 8))
            row = db.execute("SELECT * FROM adapters").fetchone()
            metrics = json.loads(row["metrics"])
            report.update(adapter=row["id"], adapter_state=row["state"], metrics=metrics)
            self.assertEqual(metrics["backend"], "peft")
            self.assertEqual(len(row["adapter_sha256"]), 64)
            if row["state"] == "evaluated":
                up = loop.cycle(db, state, "update")
                m.decide_approval(db, up["request"]["mission"], True)
                t = time.time()
                ran = loop.run_pending(db, state)
                report["export_seconds"] = round(time.time() - t, 1)
                self.assertEqual(ran[0]["state"], "done", m.journal(db, 5))
                act = loop.active(state)
                gguf = Path(act["model"])
                report.update(gguf_bytes=gguf.stat().st_size, gguf_sha256=act["model_sha256"])
                prompt = loop.jsonl(state / "learning" / "datasets" / row["dataset_sha256"] / "owner-eval.jsonl")[0]
                sim = subprocess.run([str(Path(os.environ["JARVIS_LLAMA_CPP_BIN"]) / "llama-simple"), "-m", str(gguf),
                                      "-n", "24", prompt["prompt"]], capture_output=True, text=True, timeout=300)
                report["gguf_llama_simple_rc"] = sim.returncode
                report["gguf_llama_simple_output"] = sim.stdout[-400:]
                self.assertEqual(sim.returncode, 0, sim.stderr[-800:])
                report["rollback"] = loop.rollback(db, state, reason="real_test")
                self.assertIsNone(loop.active(state)["adapter"])
            else:
                report["rejected_reasons"] = metrics["reasons"]
        out = os.getenv("JARVIS_LEARNING_REAL_REPORT")
        if out:
            Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    unittest.main()
