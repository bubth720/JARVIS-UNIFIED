"""Local preflight acceptance on genuine synthetic ZIMs."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_kiwix_search import create

CLI = Path(__file__).with_name("jarvis-knowledge")


class TowerCheckAcceptance(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run(["bash", str(CLI), "doctor", *args],
                              capture_output=True, timeout=12)

    def test_machine_only_is_not_a_qualification(self):
        call = self.invoke()
        self.assertEqual(call.returncode, 0, call.stderr)
        report = json.loads(call.stdout)
        self.assertEqual(report["archive"]["status"], "not_selected")
        self.assertEqual(report["model"], "not_tested")
        self.assertEqual(report["android_access"], "not_tested")
        self.assertEqual(report["service_at_boot"], "not_tested")
        self.assertIn("total_mib", report["memory"])

    def test_indexed_archive_is_not_changed_or_uploaded(self):
        with tempfile.TemporaryDirectory() as work:
            zim = Path(work) / "démo.zim"
            create(zim, True)
            before = hashlib.sha256(zim.read_bytes()).digest()
            call = self.invoke("--zim", str(zim))
            self.assertEqual(call.returncode, 0, call.stderr)
            archive = json.loads(call.stdout)["archive"]
            self.assertEqual((archive["status"], archive["name"]), ("indexed", zim.name))
            self.assertRegex(archive["uuid"], r"^[a-f0-9-]{36}$")
            self.assertNotIn(work.encode(), call.stdout)
            self.assertEqual(before, hashlib.sha256(zim.read_bytes()).digest())

    def test_incomplete_or_invalid_archive_is_not_ready(self):
        with tempfile.TemporaryDirectory() as work:
            noindex = Path(work) / "sans-index.zim"
            invalid = Path(work) / "invalide.zim"
            invalid.write_bytes(b"not an archive")
            create(noindex, False)
            for path, state in ((noindex, "missing_index"), (invalid, "unreadable"),
                                (Path(work) / "absent.zim", "invalid_path")):
                with self.subTest(path=path):
                    call = self.invoke("--zim", str(path))
                    self.assertEqual(call.returncode, 1, call.stderr)
                    self.assertEqual(json.loads(call.stdout)["archive"]["status"], state)


class TowerFacts(unittest.TestCase):
    """GENESIS 1.1 lot 1: extended facts, still never a qualification."""

    def test_extended_facts_are_reported_not_qualified(self):
        call = subprocess.run(["bash", str(CLI), "doctor"], capture_output=True, timeout=30)
        report = json.loads(call.stdout)
        self.assertIs(report["qualified"], False)
        self.assertIn(report["cpu"]["recommended_cpu_profile"], ("native", "standard", "portable"))
        if "avx512f" in report["cpu"]["avx512"]:
            self.assertEqual(report["cpu"]["recommended_cpu_profile"], "native")
        for key in ("vulkan", "rocm"):
            self.assertIn(report["gpu"][key], ("ok", "tool_absent"))
        self.assertIn("free_gib", report["disk"])
        self.assertIn(report["thermal"]["sensor"], ("found", "not_found"))
