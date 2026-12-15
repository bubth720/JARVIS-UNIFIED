"""GENESIS Lot C: update, data preservation and rollback, with the real Linux runtime code (old and new)."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

import release as r

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LINUX = REPO / "tooling" / "linux_preview"
LEGACY_COMMIT = "c06dff2"          # fiche queue before GENESIS (schema 0)
# Expected schema read from the shipped source, so a schema bump does not need a test edit (was the literal 2).
CURRENT_SCHEMA = r.schema_of({"autonomy/missions.py": (LINUX / "autonomy" / "missions.py").read_bytes()})
CREATE_ZIM = runpy.run_path(str(LINUX / "test_kiwix_search.py"))["create"]


class Releases(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "jarvis"
        self.new_src = self.tmp / "src-new"
        shutil.copytree(LINUX, self.new_src, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        self.ok = self.tmp / "ok.json"
        self.ok.write_text(json.dumps({"passed": 37, "failed": 0, "errors": 0}))
        self.changes = self.tmp / "changes.txt"
        self.changes.write_text("GENESIS : moteur de missions\n")
        self.zim = self.tmp / "w.zim"
        CREATE_ZIM(self.zim, indexed=True)

    def legacy_src(self):
        dest = self.tmp / "src-old"
        dest.mkdir()
        archive = subprocess.run(["git", "-C", str(REPO), "archive", LEGACY_COMMIT, "tooling/linux_preview"],
                                 capture_output=True, check=False)
        if archive.returncode != 0:
            self.skipTest("historique git du commit c06dff2 indisponible (non compté comme réussi)")
        subprocess.run(["tar", "-x", "-C", str(dest), "--strip-components=2"], input=archive.stdout, check=True)
        return dest

    def build(self, src, version, previous=None):
        out = self.tmp / f"rel-{version}"
        r.build(src, version, out, "test", self.ok, ["c"], previous)
        return out

    def run_code(self, version_dir, *args, data=b"", expect=0):
        proc = subprocess.run([sys.executable, "-B", str(version_dir / "autonomy" / "fiche_queue.py"),
                               "--db", str(self.root / "state" / "missions.sqlite3"), *args],
                              input=data, capture_output=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, expect, proc.stderr)
        return json.loads(proc.stdout) if expect == 0 else proc.stderr.decode()

    def test_update_keeps_data_then_rollback_restores_compatible_data(self):
        old = self.build(self.legacy_src(), "0.9.0")
        new = self.build(self.new_src, "1.0.0-rc.1", previous=old)
        self.assertEqual(json.loads((new / "manifest.json").read_text())["data_schema"], CURRENT_SCHEMA)
        self.assertEqual(r.install(old, self.root, True)["health"], "not_available")
        legacy_job = self.run_code(self.root / "current", "enqueue", "--zim", str(self.zim), data=b"Tour Eiffel")["id"]
        self.assertEqual(self.run_code(self.root / "current", "once")["state"], "done")

        up = r.install(new, self.root, True)
        self.assertEqual((up["installed"], up["health"], up["schema"]), ("1.0.0-rc.1", "ok", CURRENT_SCHEMA))
        kept = self.run_code(self.root / "current", "status", legacy_job)
        self.assertEqual(kept["result"]["sources"][0]["entry_path"], "Tour_Eiffel")       # data survived the migration
        after = self.run_code(self.root / "current", "enqueue", "--zim", str(self.zim), data=b"Notre-Dame")["id"]

        back = r.rollback(self.root)
        self.assertEqual((back["current"], back["from"]), ("0.9.0", "1.0.0-rc.1"))
        self.assertIsNotNone(back["data_restored_from"])                                   # schema 3 -> 0 needs the copy
        self.assertEqual(self.run_code(self.root / "current", "status", legacy_job)["state"], "done")
        self.assertIn("introuvable", self.run_code(self.root / "current", "status", after, expect=1))
        aside = list((self.root / "backups").glob("*-rolled-back-from-1.0.0-rc.1.sqlite3"))
        self.assertEqual(len(aside), 1)                                                    # newer data kept, not deleted
        self.assertTrue((self.root / "releases" / "1.0.0-rc.1").is_dir())
        log = [json.loads(x)["event"] for x in (self.root / "updates.log").read_text().splitlines()]
        self.assertEqual(log, ["installed", "installed", "rolled_back"])

    def test_refusals(self):
        first = self.build(self.new_src, "1.0.0-rc.1")
        with self.assertRaisesRegex(r.ReleaseError, "Aucun changement"):
            self.build(self.new_src, "1.0.0-rc.2", previous=first)
        (self.new_src / "CHANGE.txt").write_text("x")
        with self.assertRaisesRegex(r.ReleaseError, "supérieure"):
            self.build(self.new_src, "1.0.0-rc.1", previous=first)
        self.assertEqual(r.order("1.0.0-rc.2") < r.order("1.0.0") < r.order("1.0.1"), True)
        failing = self.tmp / "fail.json"
        failing.write_text(json.dumps({"passed": 36, "failed": 1, "errors": 0}))
        with self.assertRaisesRegex(r.ReleaseError, "Tests"):
            r.build(self.new_src, "1.0.0", self.tmp / "x", "c", failing, [])
        with self.assertRaisesRegex(r.ReleaseError, "propriétaire"):
            r.install(first, self.root, False)
        tampered = self.tmp / "tampered"
        shutil.copytree(first, tampered)
        data = bytearray((tampered / "jarvis-linux.tar.gz").read_bytes())
        data[-20] ^= 1
        (tampered / "jarvis-linux.tar.gz").write_bytes(bytes(data))
        with self.assertRaisesRegex(r.ReleaseError, "altéré"):
            r.verify(tampered)
        self.assertFalse((self.root / "current").exists())

    def test_failed_health_check_rolls_back_automatically(self):
        good = self.build(self.new_src, "1.0.0-rc.1")
        r.install(good, self.root, True)
        job = self.run_code(self.root / "current", "enqueue", "--zim", str(self.zim), data=b"Tour Eiffel")["id"]
        broken_src = self.tmp / "src-broken"
        shutil.copytree(self.new_src, broken_src)
        (broken_src / "autonomy" / "missions.py").write_text("raise SystemExit('broken')\nSCHEMA_VERSION = 2\n")
        broken = self.build(broken_src, "1.0.0-rc.2", previous=good)
        with self.assertRaisesRegex(r.ReleaseError, "retour arrière effectué"):
            r.install(broken, self.root, True)
        self.assertEqual(Path(r.os.readlink(self.root / "current")).name, "1.0.0-rc.1")
        self.assertEqual(self.run_code(self.root / "current", "status", job)["state"], "queued")


if __name__ == "__main__":
    unittest.main(verbosity=2)
