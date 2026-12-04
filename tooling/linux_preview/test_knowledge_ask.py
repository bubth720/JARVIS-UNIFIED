"""Acceptance on actual synthetic ZIMs; no model is needed."""
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CREATE = runpy.run_path(str(HERE / "test_kiwix_search.py"))["create"]


class AskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        testdir = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.zim = Path(testdir) / "verifiable.zim"
        cls.unindexed = Path(testdir) / "unindexed.zim"
        CREATE(cls.zim, True)
        CREATE(cls.unindexed, False)

    def cli(self, query, archive=None):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-knowledge"), "knowledge-ask", "--json",
             "--zim", str(archive or self.zim)],
            input=query, capture_output=True, timeout=15, check=False,
        )

    def test_natural_question_gets_verbatim_source(self):
        for question in ("En quelle année a-t-on construit la tour Eiffel ?",
                         "Quand la Tour Eiffel a été construite ?"):
            with self.subTest(question=question):
                process = self.cli(question.encode())
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                self.assertEqual(result["status"], "ok")
                self.assertIn("1889", result["answer"])
                self.assertEqual(result["sources"][0]["entry_path"], "Tour_Eiffel")
                self.assertEqual(result["archive"], "verifiable.zim")
                self.assertNotIn(str(self.zim.parent), process.stdout.decode())

    def test_no_made_up_answer_or_weak_match(self):
        for question in ("Quel est le satellite de Mars ?", "Quel est le nom de xyzzyzz ?"):
            process = self.cli(question.encode())
            self.assertEqual(process.returncode, 0, process.stderr)
            result = json.loads(process.stdout)
            self.assertEqual(result["status"], "no_source")
            self.assertEqual(result["sources"], [])

    def test_ambiguity_and_bad_input(self):
        self.assertEqual(json.loads(self.cli(b"Pourquoi ?").stdout)["status"], "clarify")
        for process in [self.cli(b"Mars", self.unindexed), self.cli(b"a" * 513),
                        self.cli(b"Tour\nEiffel"), self.cli(b"\xff")]:
            self.assertEqual(process.returncode, 2)
            self.assertEqual(process.stdout, b"")

if __name__ == "__main__":
    unittest.main(verbosity=2)
