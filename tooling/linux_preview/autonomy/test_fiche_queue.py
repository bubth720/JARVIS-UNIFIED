"""Exercise the CLI against two actual synthetic, local ZIMs."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import fiche_queue as queue

HERE = Path(__file__).resolve().parent
CREATE_ZIM = runpy.run_path(str(HERE.parent / "test_kiwix_search.py"))["create"]


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.db = self.state / "state.sqlite3"
        self.zim = self.root / "synthetic.zim"
        CREATE_ZIM(self.zim, indexed=True)

    def cli(self, *args, data=b"", expect=0):
        proc = subprocess.run(
            [sys.executable, str(HERE / "fiche_queue.py"), "--db", str(self.db), *args],
            input=data, capture_output=True, timeout=15, check=False,
        )
        self.assertEqual(proc.returncode, expect, proc.stderr)
        return json.loads(proc.stdout) if expect == 0 else proc.stderr.decode()

    def add(self, query=b"Tour Eiffel", zim=None):
        return self.cli("enqueue", "--zim", str(zim or self.zim), data=query)["id"]

    def test_real_extract_duplicate_and_no_writes_outside_state(self):
        digest_before = hashlib.sha256(self.zim.read_bytes()).digest()
        outer_before = sorted(i.relative_to(self.root) for i in self.root.iterdir() if i != self.state)
        job = self.add()
        self.assertEqual(self.add(), job)
        self.assertEqual(self.cli("once"), {"id": job, "attempt": 1, "state": "done"})
        self.assertEqual(self.add(), job)
        result = self.cli("status", job)["result"]
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["sources"][0]["entry_path"], "Tour_Eiffel")
        self.assertIn("1889", result["sources"][0]["excerpt"])
        self.assertNotIn("FAUX", result["sources"][0]["excerpt"])
        self.assertEqual(self.cli("once"), {"state": "idle"})
        self.assertCountEqual(self.state.iterdir(), [self.db, self.state / "state.sqlite3.worker.lock"])
        self.assertEqual(hashlib.sha256(self.zim.read_bytes()).digest(), digest_before)
        self.assertEqual(sorted(i.relative_to(self.root) for i in self.root.iterdir() if i != self.state), outer_before)

    def test_live_worker_not_reclaimed_but_recovers_after_sigkill(self):
        job = self.add()
        hold_worker = """
import sys,time
from pathlib import Path
from fiche_queue import connect,claim,worker_lock
path = Path(sys.argv[1])
with worker_lock(path), connect(path) as db:
    assert claim(db, int(time.time()) - 120)
    print("LOCKED", flush=True)
    time.sleep(20)
"""
        proc = subprocess.Popen(
            [sys.executable, "-c", hold_worker, str(self.db)], cwd=HERE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            self.assertEqual(proc.stdout.readline().strip(), "LOCKED")
            self.assertEqual(self.cli("once"), {"state": "worker_busy"})
            self.assertEqual(self.cli("status", job)["attempts"], 1)
        finally:
            proc.kill()
            proc.communicate(timeout=5)
        self.assertEqual(self.cli("once"), {"id": job, "attempt": 2, "state": "done"})

    def test_exhausted_attempts_durable(self):
        invalid = self.root / "unindexed.zim"
        CREATE_ZIM(invalid, indexed=False)
        job = self.add(zim=invalid)
        for attempt in range(1, queue.MAX_ATTEMPTS + 1):
            run = self.cli("once")
            self.assertEqual(run["attempt"], attempt)
            self.assertEqual(run["state"], "failed" if attempt == queue.MAX_ATTEMPTS else "queued")
        self.assertEqual(self.cli("once"), {"state": "idle"})
        self.assertEqual(self.cli("status", job)["error"], "knowledge_search_failed")

    def test_missing_and_no_results(self):
        self.assertIn("inaccessible", self.cli("enqueue", "--zim", str(self.root / "absent.zim"), data=b"Test", expect=1))
        empty = self.add(query=b"xxzzyyxyzq")
        self.assertEqual(self.cli("once")["state"], "done")
        value = self.cli("status", empty)["result"]
        self.assertEqual(value["status"], "no_extractable_results")
        self.assertEqual(value["sources"], [])
        gone = self.add()
        self.zim.unlink()
        self.assertEqual(self.cli("once")["state"], "failed")
        self.assertEqual(self.cli("status", gone)["error"], "archive_changed")

    def test_opt_in_loop_waits_and_stops(self):
        job = self.add()
        reply = self.cli("run", "--seconds", "1")
        self.assertEqual(reply["state"], "stopped")
        self.assertEqual(reply["missions"], [{"id": job, "attempt": 1, "state": "done"}])

    def test_stale_worker_cannot_write_after_new_claim(self):
        self.add()
        with queue.connect(self.db) as db:
            stale = queue.claim(db, 100)
            newer = queue.claim(db, 161)
            self.assertEqual(newer["attempts"], 2)
            self.assertEqual(queue.finish(db, stale, result={}, now=162), "lease_lost")
            self.assertEqual(queue.finish(db, newer, result={}, now=162), "done")


if __name__ == "__main__":
    unittest.main(verbosity=2)
