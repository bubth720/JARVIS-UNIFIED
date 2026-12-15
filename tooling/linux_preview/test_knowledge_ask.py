"""Acceptance on actual synthetic ZIMs; native LLM is not used by this suite."""
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import knowledge_ask as qa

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

    # Both launchers must keep working: jarvis-linux (pilot) and the standalone jarvis-knowledge (main, #57/#59).
    LAUNCHERS = ("jarvis-linux", "jarvis-knowledge")

    def cli(self, query, archive=None):
        results = [subprocess.run(
            ["bash", str(HERE / launcher), "knowledge-ask", "--json", "--zim", str(archive or self.zim)],
            input=query, capture_output=True, timeout=15, check=False,
        ) for launcher in self.LAUNCHERS]
        first = results[0]
        for other in results[1:]:
            self.assertEqual((other.returncode, other.stdout), (first.returncode, first.stdout))
        return first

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

    def test_fake_model_can_select_but_never_insert_text(self):
        evidence = {"status": "ok", "sources": [
            {"citation": 1, "excerpt": "Passage A"},
            {"citation": 2, "excerpt": "Passage B"},
        ]}
        for output, answer, selector in [("2\n", "Passage B [2]", "model"),
                                        ("Réponse inventée [2]", "Passage A [1]", "lexical"),
                                        ("3", "Passage A [1]", "lexical"),
                                        ("0", "Passage A [1]", "lexical")]:
            with (patch.object(qa, "gather", return_value=evidence.copy()),
                  patch.object(qa.subprocess, "run") as process):
                process.return_value.stdout = output
                result = qa.answer(self.zim, "question de test", Path("/fake/model.gguf"))
                self.assertEqual(result["answer"], answer)
                self.assertEqual(result["selection"], selector)
                self.assertEqual(process.call_args.kwargs["env"]["JARVIS_LINUX_MODEL"], "1.7b")

    def test_no_model_call_without_evidence(self):
        with patch.object(qa, "choose_with_model") as model:
            self.assertEqual(qa.answer(self.zim, "Pourquoi xyzzyz", Path("test.gguf"))["status"], "no_source")
            model.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
