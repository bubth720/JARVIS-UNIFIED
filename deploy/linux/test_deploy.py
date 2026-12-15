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


# ---------------------------------------------------------------- GENESIS 1.1 (lots 2, 3, 6)
LINUX = REPO / "tooling" / "linux_preview"
sys.path.insert(0, str(LINUX))
sys.path.insert(0, str(LINUX / "autonomy"))
import health  # noqa: E402
import backup_daily  # noqa: E402
import missions as m  # noqa: E402


def conforms(value, schema):
    """Minimal JSON-schema check for contracts/v1 (no external dependency, AGENTS.md)."""
    if "oneOf" in schema:
        return sum(conforms(value, s) for s in schema["oneOf"]) == 1
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict) or any(k not in value for k in schema.get("required", [])):
            return False
        if schema.get("additionalProperties") is False and set(value) - set(schema.get("properties", {})):
            return False
        return all(conforms(value[k], sub) for k, sub in schema.get("properties", {}).items() if k in value)
    if kind == "string":
        return isinstance(value, str) and schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 10**9)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    return True


SCHEMA = json.loads((REPO / "contracts" / "v1" / "health-status.schema.json").read_text())


class Units(unittest.TestCase):
    def test_every_service_is_offline_bounded_and_listens_on_no_port(self):
        services = sorted(HERE.glob("*.service"))
        self.assertEqual({p.stem for p in services}, {"jarvis-autonomy", "jarvis-llm", "jarvis-learning",
                                                       "jarvis-update", "jarvis-health", "jarvis-backup"})
        for path in services:
            text = path.read_text()
            for key in ("PrivateNetwork=yes", "NoNewPrivileges=yes", "ProtectSystem=strict", "MemoryMax="):
                self.assertIn(key, text, path.name)
            for banned in ("ListenStream", "ListenDatagram", "AF_INET", "--port", "0.0.0.0"):
                self.assertNotIn(banned, text, path.name)
        self.assertIn("MemoryMax=512M", (HERE / "jarvis-autonomy.service").read_text())   # unchanged (GENESIS 1.0)

    def test_llm_service_tower_engine_and_two_resident_budget(self):
        text = (HERE / "jarvis-llm.service").read_text()
        for key in ("Environment=JARVIS_LINUX_ENGINE=tower", "MemoryMax=26G", "MemoryHigh=24G", "TimeoutStartSec=900"):
            self.assertIn(key, text)                     # GENESIS 1.2 lot M (owner decision of 2026-12-15)

    def test_llm_service_resident_restarts_and_uses_unix_socket_only(self):
        text = (HERE / "jarvis-llm.service").read_text()
        for key in ("Type=simple", "Restart=on-failure", "RestrictAddressFamilies=AF_UNIX", "llm_server.py auto"):
            self.assertIn(key, text)
        self.assertNotIn("AF_INET", (LINUX / "llm_server.py").read_text())

    def test_timers_follow_the_rhythm(self):
        learning = (HERE / "jarvis-learning.timer").read_text()
        self.assertIn("OnCalendar=*-*-* 00/2:10:00", learning)
        self.assertIn("Persistent=false", learning)            # skipped when busy or off: no catch-up
        update = (HERE / "jarvis-update.timer").read_text()
        self.assertIn("OnCalendar=*-*-* 21:00:00", update)
        self.assertIn("Persistent=false", update)
        self.assertIn("Persistent=true", (HERE / "jarvis-backup.timer").read_text())
        self.assertIn("OnUnitActiveSec=5min", (HERE / "jarvis-health.timer").read_text())


class Health(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "state").mkdir(mode=0o700)
        self.db = self.enterContext(m.connect(self.root / "state" / "missions.sqlite3"))

    def test_documents_conform_to_the_contract(self):
        cases = [dict(llm=False, free_bytes=50 * 2**30, temperature=60.0),
                 dict(llm=True, free_bytes=50 * 2**30, temperature=None),
                 dict(llm=True, free_bytes=1 * 2**30, temperature=90.0)]
        for case in cases:
            docs, _ = health.check(self.root, **case)
            for d in docs:
                self.assertTrue(conforms(d, SCHEMA), d)
        invalid = json.loads((REPO / "contracts" / "v1" / "examples" / "health-status.invalid.json").read_text())
        self.assertFalse(conforms(invalid, SCHEMA))           # the mini validator does reject
        (self.root / "run").mkdir(exist_ok=True)
        (self.root / "run" / "llm-degraded").write_text("{}")
        docs, _ = health.check(self.root, llm=True, free_bytes=50 * 2**30, temperature=50.0)
        self.assertEqual([d["state"] for d in docs], ["degraded", "degraded"])     # fallback model: degraded

    def test_disk_guard_pauses_and_only_resumes_its_own_pause(self):
        self.assertEqual(health.guard(self.db, {"free_bytes": 2**30, "temperature": 50.0}),
                         ["missions_paused_disk_full"])
        self.assertEqual(m.halted(self.db), "paused")
        self.assertEqual(health.guard(self.db, {"free_bytes": 20 * 2**30, "temperature": 50.0}),
                         ["missions_resumed_disk_ok"])
        self.assertIsNone(m.halted(self.db))
        m.pause(self.db)                                       # an owner pause is never lifted by the guard
        health.guard(self.db, {"free_bytes": 20 * 2**30, "temperature": 50.0})
        self.assertEqual(m.halted(self.db), "paused")

    def test_thermal_guard_holds_training_with_hysteresis(self):
        self.assertEqual(health.guard(self.db, {"free_bytes": 20 * 2**30, "temperature": 88.0}),
                         ["training_paused_thermal"])
        self.assertEqual(health.guard(self.db, {"free_bytes": 20 * 2**30, "temperature": 80.0}), [])
        self.assertEqual(health.guard(self.db, {"free_bytes": 20 * 2**30, "temperature": 70.0}), ["training_resumed"])


class Backup(unittest.TestCase):
    def test_daily_backup_verified_and_rotated(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "state" / "skills" / "x" / "1.0.0").mkdir(parents=True)
        os.chmod(root / "state", 0o700)
        with m.connect(root / "state" / "missions.sqlite3") as db:
            m.create_objective(db, "objectif de test")
        day0 = 1_800_000_000
        for i in range(20):
            out = backup_daily.run(root, now=day0 + i * 86400)
            self.assertEqual(out["status"], "ok")
        self.assertEqual(backup_daily.run(root, now=day0 + 19 * 86400)["status"], "already_done")
        kept = sorted(p.name for p in (root / "backups" / "daily").glob("????????.sqlite3"))
        self.assertLessEqual(len(kept), backup_daily.KEEP_DAILY + backup_daily.KEEP_WEEKLY)
        self.assertGreaterEqual(len(kept), backup_daily.KEEP_DAILY)
        self.assertTrue(all(r["ok"] for r in backup_daily.check_all(root)))
        newest = root / "backups" / "daily" / kept[-1]
        newest.write_bytes(newest.read_bytes()[:-10] + b"x" * 10)
        self.assertFalse(all(r["ok"] for r in backup_daily.check_all(root)))


class Campaigns(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "jarvis"
        (self.root / "state").mkdir(parents=True, mode=0o700)
        self.env = dict(os.environ, JARVIS_ROOT=str(self.root))
        self.zim = self.tmp / "w.zim"
        CREATE_ZIM(self.zim, indexed=True)
        q = [sys.executable, "-B", str(LINUX / "autonomy" / "fiche_queue.py"), "--db",
             str(self.root / "state" / "missions.sqlite3")]
        subprocess.run(q + ["enqueue", "--zim", str(self.zim)], input=b"Tour Eiffel", check=True, capture_output=True)

    def campaign(self, *args):
        run = subprocess.run([sys.executable, str(HERE / "campaign" / "campaign.py"), *args], env=self.env,
                             capture_output=True, text=True, timeout=300)
        return run.returncode, json.loads(run.stdout.strip().splitlines()[-1])

    def test_real_kill9_recovers_without_loss_or_duplicate(self):
        rc, out = self.campaign("kill9", str(self.tmp / "k.json"), "--fast")
        self.assertEqual(rc, 0, out)
        self.assertEqual((out["after_kill"], out["final"], out["duplicates"], out["integrity"]),
                         ("running", "done", 0, "ok"))
        self.assertTrue(out["accelerated_lease"])             # recorded: the 60 s lease wait was shortened

    def test_power_cut_check_never_passes_without_a_real_reboot(self):
        self.campaign("snapshot", str(self.tmp / "before.json"))
        rc, out = self.campaign("verify", str(self.tmp / "before.json"), str(self.tmp / "after.json"))
        self.assertNotEqual(rc, 0)
        self.assertFalse(out["checks"]["rebooted"])
        self.assertTrue(out["checks"]["integrity_ok"] and out["checks"]["no_mission_lost"])

    def test_shortened_endurance_is_never_marked_complete(self):
        rc, out = self.campaign("endurance", "24", str(self.tmp / "e.jsonl"), "--seconds", "2", "--interval", "1")
        self.assertTrue(out["summary"])
        self.assertFalse(out["complete"])
        self.assertGreaterEqual(out["samples"], 1)


class LearningCycleInstalled(unittest.TestCase):
    def test_learning_cycle_runs_from_an_installed_release(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = tmp / "jarvis"
        report = tmp / "r.json"
        report.write_text(json.dumps({"passed": 1, "failed": 0, "errors": 0}))
        src = tmp / "src"
        shutil.copytree(LINUX, src, ignore=shutil.ignore_patterns("__pycache__"))
        release.build(src, "1.1.0-rc.1", tmp / "rel", "test", report, ["c"])
        release.install(tmp / "rel", root, True)
        (root / "bin").mkdir()
        shutil.copy2(HERE / "jarvis-learning-cycle", root / "bin")
        env = dict(os.environ, JARVIS_ROOT=str(root), JARVIS_LEARNING_BACKEND="fixture")
        loop = [sys.executable, "-B", str(root / "current" / "learning" / "loop.py"), "--db",
                str(root / "state" / "missions.sqlite3")]
        cycle = lambda mode: subprocess.run([str(root / "bin" / "jarvis-learning-cycle"), mode], env=env,  # noqa: E731
                                            capture_output=True, text=True, timeout=120)
        first = cycle("short")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(json.loads(first.stdout)["denied"]), 2)          # no grant: nothing happens
        subprocess.run(loop + ["student", "0.6b"], env=env, check=True, capture_output=True)
        self.assertEqual(json.loads(cycle("update").stdout)["request"]["status"], "nothing_to_propose")


if __name__ == "__main__":
    unittest.main(verbosity=2)
