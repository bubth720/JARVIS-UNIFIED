"""CLI acceptance against tiny actual openZIM files, without an external archive."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from libzim.writer import Creator, Hint, Item, StringProvider

CLI = Path(__file__).with_name("jarvis-linux")
# The standalone launcher from main (#57/#59) runs the same command and must give the same answer.
CLI_STANDALONE = Path(__file__).with_name("jarvis-knowledge")


class Article(Item):
    def __init__(self, path, title, html):
        super().__init__()
        self.path, self.title, self.html = path, title, html

    def get_path(self):
        return self.path

    def get_title(self):
        return self.title

    def get_mimetype(self):
        return "text/html"

    def get_contentprovider(self):
        return StringProvider(self.html)

    def get_hints(self):
        return {Hint.FRONT_ARTICLE: 1}


def create(path, indexed):
    creator = Creator(path).config_indexing(indexed, "fra").config_nbworkers(1)
    with creator:
        creator.add_item(Article(
            "Tour_Eiffel",
            "Tour Eiffel",
            "<!doctype html><html><head><title>Tour Eiffel</title></head>"
            "<body><nav>FAUX-NAV</nav><script>FAUX-SCRIPT</script>"
            "<p>La tour Eiffel est un monument de Paris construit pour l’exposition de 1889.</p></body></html>",
        ))
        creator.add_item(Article(
            "Mars", "Mars",
            "<!doctype html><html><body><p>Mars est la planète rouge du système solaire.</p></body></html>",
        ))
        creator.set_mainpath("Tour_Eiffel")


class RealZimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.private_dir = Path(cls.tmp.name)
        cls.archive = cls.private_dir / "synthetic.fr.zim"
        cls.unindexed = cls.private_dir / "unindexed.fr.zim"
        create(cls.archive, indexed=True)
        create(cls.unindexed, indexed=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, query, archive=None, limit="1"):
        runs = [subprocess.run(
            ["bash", str(launcher), "knowledge-search", "--zim", str(archive or self.archive), "--limit", limit],
            input=query, capture_output=True, timeout=15, check=False,
        ) for launcher in (CLI, CLI_STANDALONE)]
        self.assertEqual((runs[1].returncode, runs[1].stdout), (runs[0].returncode, runs[0].stdout))
        return runs[0]

    def test_real_full_text_match_with_article_citation(self):
        run = self.cli("Tour Eiffel\n".encode())
        self.assertEqual(run.returncode, 0, run.stderr)
        parsed = json.loads(run.stdout)
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["archive"], "synthetic.fr.zim")
        self.assertRegex(parsed["archive_uuid"], r"^[0-9a-f-]{36}$")
        self.assertNotIn(str(self.private_dir).encode(), run.stdout)
        self.assertEqual(len(parsed["results"]), 1)
        result = parsed["results"][0]
        self.assertEqual(result["citation"], 1)
        self.assertEqual(result["entry_path"], "Tour_Eiffel")
        self.assertEqual(result["title"], "Tour Eiffel")
        self.assertIn("Paris", result["excerpt"])
        self.assertIn("1889", result["excerpt"])
        self.assertNotIn("FAUX", result["excerpt"])

    def test_no_match_is_explicit(self):
        run = self.cli(b"zzyyxxyyzz\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "no_extractable_results")
        self.assertEqual(json.loads(run.stdout)["results"], [])

    def test_missing_index_fails_closed(self):
        run = self.cli(b"Tour Eiffel\n", self.unindexed)
        self.assertEqual(run.returncode, 1)
        self.assertIn("index plein texte", run.stderr.decode())
        self.assertEqual(run.stdout, b"")

    def test_bad_path_and_invalid_request_are_not_searched(self):
        for run in (self.cli(b"Eiffel", self.private_dir / "missing.zim"),
                    self.cli(b"Q" * 513), self.cli(b"ligne\x00malformee"),
                    self.cli(b"\xff"), self.cli(b"test", limit="6")):
            with self.subTest(stderr=run.stderr):
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn(b"Traceback", run.stderr)
                self.assertEqual(run.stdout, b"")

    def test_limit_is_enforced(self):
        run = self.cli(b"est\n", limit="1")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertLessEqual(len(json.loads(run.stdout)["results"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
