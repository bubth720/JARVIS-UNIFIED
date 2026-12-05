"""Profile acceptance through the real Linux launcher."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_kiwix_search import create

CLI = Path(__file__).with_name("jarvis-linux")


class ProfileAcceptance(unittest.TestCase):
    def cli(self, profile, *args, question=b""):
        return subprocess.run(
            ["bash", str(CLI), *args], input=question, capture_output=True, timeout=16,
            env={**os.environ, "JARVIS_MODULE_PROFILE": profile,
                 "JARVIS_LINUX_BUILD_DIR": "/no-build-needed-for-profile-check"},
        )

    def test_explicit_matrix(self):
        for profile, services, model in (
            ("light", "desactive", "desactive"),
            ("standard", "autorise", "desactive"),
            ("full", "autorise", "autorise"),
        ):
            with self.subTest(profile=profile):
                run = self.cli(profile, "modules")
                self.assertEqual(run.returncode, 0, run.stderr)
                status = dict(line.split("=", 1) for line in run.stdout.decode().splitlines())
                self.assertEqual((status["profil"], status["wikipedia"]), (profile, "autorise"))
                self.assertEqual(status["documents_pdf_devis_tableaux"], services)
                self.assertEqual(status["modele_local"], model)
                self.assertEqual(status["android_distant"], "non_raccorde")

    def test_light_blocks_optional_modules_before_touching_build_or_inputs(self):
        for command in ("build", "build-pdf", "build-services", "ask", "chat",
                        "pdf-find", "document-read", "quote-compare", "table-analyze"):
            with self.subTest(command=command):
                run = self.cli("light", command, "/unused")
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertIn(b"profil light", run.stderr)
                self.assertFalse(run.stdout)
        self.assertEqual(self.cli("typo", "knowledge-search").returncode, 2)

    def test_standard_blocks_model_and_allows_explicit_services(self):
        for command in ("build", "ask", "chat"):
            self.assertEqual(self.cli("standard", command).returncode, 3)
        response = self.cli("standard", "document-read", "/unused", "example.pdf")
        self.assertEqual(response.returncode, 1)
        self.assertIn(b"build-services", response.stderr)

    def test_light_keeps_real_zim_and_model_option_does_not_bypass_gate(self):
        with tempfile.TemporaryDirectory() as work:
            zim = Path(work) / "fixture.zim"
            create(zim, True)
            args = ("knowledge-ask", "--zim", str(zim), "--json")
            question = "Quand a été construite la Tour Eiffel ?".encode()
            run = self.cli("light", *args, question=question)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["selection"], "lexical")
            for profile in ("light", "standard"):
                for options in (("--model", "/bogus.gguf"), ("--model=/bogus.gguf",)):
                    blocked = self.cli(profile, *args, *options, question=question)
                    self.assertEqual(blocked.returncode, 3, blocked.stderr)
                    self.assertFalse(blocked.stdout)
            self.assertEqual(self.cli("light", *args, "--mod", "/bogus.gguf").returncode, 2)

    def test_doctor_is_reachable_even_in_light_mode(self):
        run = self.cli("light", "doctor")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["model"], "not_tested")
