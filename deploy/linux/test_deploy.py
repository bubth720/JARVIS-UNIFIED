"""GENESIS §16: the supervised cycle runs a scheduled mission from an installed release, with no client attached."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tooling" / "release"))
import release  # noqa: E402

CREATE_ZIM = runpy.run_path(str(REPO / "tooling" / "linux_preview" / "test_kiwix_search.py"))["create"]


class Deploy(unittest.TestCase):
    def test_unit_files_are_bounded_offline_and_not_installed_by_the_repo(self):
        service = (HERE / "jarvis-autonomy.service").read_text()
        for key in ("Type=oneshot", "PrivateNetwork=yes", "NoNewPrivileges=yes", "ProtectSystem=strict",
                    "MemoryMax=", "CPUQuota=", "TimeoutStartSec=", "ReadWritePaths=%h/.local/share/jarvis/state"):
            self.assertIn(key, service)
        timer = (HERE / "jarvis-autonomy.timer").read_text()
        self.assertIn("Persistent=true", timer)      # a cycle missed during a power cut runs at the next boot
        self.assertIn("OnBootSec=", timer)

    def test_cycle_runs_scheduled_mission_from_installed_release(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = tmp / "jarvis"
        report = tmp / "r.json"
        report.write_text(json.dumps({"passed": 1, "failed": 0, "errors": 0}))
        src = tmp / "src"
        shutil.copytree(REPO / "tooling" / "linux_preview", src, ignore=shutil.ignore_patterns("__pycache__"))
        rel = tmp / "rel"
        release.build(src, "1.0.0-rc.1", rel, "test", report, ["c"])
        release.install(rel, root, True)
        (root / "bin").mkdir()
        shutil.copy2(HERE / "jarvis-autonomy-cycle", root / "bin")
        zim = tmp / "w.zim"
        CREATE_ZIM(zim, indexed=True)
        code = [sys.executable, "-B", str(root / "current" / "autonomy" / "fiche_queue.py"), "--db",
                str(root / "state" / "missions.sqlite3")]
        run = lambda *a, data=b"": json.loads(subprocess.run(code + list(a), input=data, capture_output=True,  # noqa: E731
                                                              check=True, timeout=30).stdout)
        run("grant", "--days", "7")
        run("schedule", "--zim", str(zim), "--every-hours", "24", data=b"Tour Eiffel")
        env = dict(os.environ, JARVIS_ROOT=str(root), JARVIS_CYCLE_SECONDS="2")
        cycle = lambda: subprocess.run([str(root / "bin" / "jarvis-autonomy-cycle")], env=env,  # noqa: E731
                                       capture_output=True, timeout=60, check=False)
        first = cycle()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout.splitlines()[-1])["missions"][0]["state"], "done")
        again = cycle()                                # next timer firing in the same period: nothing duplicated
        self.assertEqual(json.loads(again.stdout.splitlines()[-1])["missions"], [])
        view = run("overview")
        self.assertEqual(view["missions"], {"done": 1})
        os.chmod(root / "state", 0o755)                # a non-private state directory is refused
        self.assertNotEqual(cycle().returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
