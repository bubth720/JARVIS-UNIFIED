import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import evaluate as e

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = e.state_path(self.root / "state")
        self.global_state = e.state_path(self.root / "global")
        self.model = self.root / "fake-model"
        self.model.touch()

    def cli(self, *args):
        std = io.StringIO()
        with contextlib.redirect_stdout(std), contextlib.redirect_stderr(std):
            code = e.main(["--state-dir", str(self.state), *args])
        return code, std.getvalue()

    def cli_run(self, *args, answer=b"Paris."):
        def fake(command, prompt):
            self.assertEqual(["bash", str(e.RUNNER), "ask", str(self.model)], command)
            self.assertEqual(e.CASES[0][1], prompt)
            return "ok", answer, 17
        with patch.object(e, "resource_ok", return_value=True), patch.object(e, "run_ask", side_effect=fake), \
             patch.object(e, "state_path", side_effect=lambda path: self.global_state if path.parent == Path("/tmp") else path):
            return self.cli("run", "--model", str(self.model), *args)

    def test_exact_or_normalized_answers_are_not_substring_scores(self):
        self.assertEqual(e.score(e.CASES[0], b" Paris. "), "pass")
        self.assertEqual(e.score(e.CASES[0], b"Paris ou Lyon"), "mismatch")
        self.assertEqual(e.score(e.CASES[3], b"LUNE-27."), "mismatch")
        self.assertEqual(e.score(e.CASES[3], b"LUNE-27\n"), "pass")
        self.assertEqual(e.score(e.CASES[3], b"\x80"), "invalid_output")

    def test_mock_entry_logs_no_raw_prompt_answer_or_path_and_cooldown(self):
        code, line = self.cli_run(answer=b"Texte generique ne pas archiver")
        self.assertEqual((code, json.loads(line)["outcome"]), (0, "mismatch"))
        raw = (self.state / "scores.jsonl").read_text()
        self.assertNotIn("Texte generique", raw)
        self.assertNotIn(e.CASES[0][1], raw)
        self.assertNotIn(str(self.model), raw)
        self.assertEqual(self.cli_run()[0], 75)

    def test_global_lock_serializes_even_with_separate_local_logs(self):
        with e.locked(self.global_state):
            self.assertEqual(self.cli_run()[0], 75)
        self.assertEqual(self.cli_run()[0], 0)

    def test_real_process_lifecycle_using_synthetic_fake_command(self):
        cmd = [sys.executable, "-c", "import sys; sys.stdin.read(); print('Paris.')"]
        result, raw, _ = e.run_ask(cmd, "synthetic")
        self.assertEqual((result, raw.strip()), ("ok", b"Paris."))
        overflow = [sys.executable, "-c", "print('x'*16000)"]
        self.assertEqual(e.run_ask(overflow, "synthetic")[0], "invalid_output")
        timeout = [sys.executable, "-c", "import time; time.sleep(8)"]
        self.assertEqual(e.run_ask(timeout, "synthetic", timeout=0.1)[0], "timeout")

    def test_runtime_error_distinct_from_mismatch_and_resource_pause(self):
        cmd = [sys.executable, "-c", "import sys; sys.stdin.read(); sys.exit(4)"]
        self.assertEqual(e.run_ask(cmd, "synthetic")[0], "runtime_error")
        with patch.object(e, "resource_ok", return_value=False), \
             patch.object(e, "state_path", side_effect=lambda path: self.global_state if path.parent == Path("/tmp") else path):
            code, _ = self.cli("run", "--model", str(self.model))
        self.assertEqual(code, 75)
        self.assertEqual(list(e.records(self.state)), [])

    def test_weekly_uses_reference_not_untrusted_output_and_ignores_old_rows(self):
        now = datetime.now(timezone.utc)
        common = dict(case=e.CASES[0][0], outcome="mismatch", ms=17)
        e.append_score(self.state, dict(utc=now.isoformat(), **common))
        e.append_score(self.state, dict(utc=(now-timedelta(days=8)).isoformat(), **common))
        week = e.weekly(self.state, now)
        self.assertEqual(week["counts"][common["case"]], {"mismatch": 1})
        self.assertEqual(week["corrections"][0]["reference_answer"], "Paris")
        self.assertEqual(week["knowledge_edges"][0]["source"], "synthetic-reference")

    def test_rotation_bounds_retention_and_composes_records(self):
        conn = dict(utc=datetime.now(timezone.utc).isoformat(), case=e.CASES[0][0], outcome="pass")
        with patch.object(e, "SEGMENT_BYTES", 330):
            for i in range(50):
                e.append_score(self.state, dict(ms=i, **conn))
            paths = [e.segment(self.state, i) for i in range(e.SEGMENTS)]
            self.assertTrue(all(path.stat().st_size <= 330 for path in paths))
            got = [row["ms"] for row in e.records(self.state)]
            self.assertEqual(got, list(range(got[0], 50)))
            self.assertGreater(got[0], 0)

    def test_plan_does_not_create_state_or_call_cli(self):
        self.state.rmdir()
        code, output = self.cli("plan")
        self.assertEqual(code, 0)
        self.assertFalse(self.state.exists())
        self.assertEqual(json.loads(output)["cooldown_s"], 120)

if __name__ == "__main__":
    unittest.main()
