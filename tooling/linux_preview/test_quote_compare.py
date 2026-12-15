"""Opt-in acceptance through the real Linux launcher, using synthetic PDF files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_pdf_find import BUILD, HERE, make_pdf


@unittest.skipUnless(BUILD, "Set JARVIS_PDF_TEST_BUILD_DIR to the prepared SERVICES build")
class QuoteCompareAcceptance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compare(self, *files):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-linux"), "quote-compare", str(self.root), *files],
            capture_output=True, timeout=70,
            env={**os.environ, "JARVIS_LINUX_BUILD_DIR": BUILD},
        )

    def result(self, left, right):
        make_pdf(self.root / "Alpha.pdf", left)
        make_pdf(self.root / "Beta.pdf", right)
        run = self.compare("Alpha.pdf", "Beta.pdf")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn(str(self.root).encode(), run.stdout)
        return json.loads(run.stdout)

    def test_exact_cents_and_page_citations(self):
        result = self.result(["Total HT 999 EUR", "Total TTC:1 200,50 EUR"], ["Montant total TTC 900.10 EUR"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["difference_eur"], "300.40")
        self.assertEqual(result["lower_total_file"], "Beta.pdf")
        self.assertFalse(result["equal"])
        a, b = result["documents"]
        self.assertEqual((a["file"], a["page"], a["total_eur"]), ("Alpha.pdf", 2, "1200.50"))
        self.assertEqual(a["quote"], "Total TTC:1 200,50 EUR")
        self.assertEqual(a["source_sha256"], hashlib.sha256((self.root / a["file"]).read_bytes()).hexdigest())
        self.assertEqual((b["file"], b["page"], b["total_eur"]), ("Beta.pdf", 1, "900.10"))

    def test_tie_is_not_ranked(self):
        result = self.result(["Total TTC 1200 EUR"], ["Total TTC = 1 200,00 EUR"])
        self.assertTrue(result["equal"])
        self.assertEqual(result["difference_eur"], "0.00")
        self.assertNotIn("lower_total_file", result)

    def test_ambiguity_and_unsupported_prices_fail_closed(self):
        for text, status in (
            (["Total TTC 100 EUR", "Total TTC 200 EUR"], "ambiguous_total"),
            (["Total HT 100 EUR"], "missing_total"),
            (["Total TTC 100 USD"], "unsupported_total"),
            (["Total TTC 100"], "unsupported_total"),
            (["Total TTC 1.200,50 EUR"], "unsupported_total"),
        ):
            with self.subTest(text=text):
                result = self.result(text, ["Total TTC 1200 EUR"])
                self.assertEqual(result["status"], "not_comparable")
                self.assertEqual(result["documents"][0]["status"], status)
                self.assertNotIn("difference_eur", result)
                self.assertNotIn("lower_total_file", result)

    def test_identical_copies_are_not_competing_quotes(self):
        make_pdf(self.root / "Alpha.pdf", ["Total TTC 1200 EUR"])
        (self.root / "Copy.pdf").write_bytes((self.root / "Alpha.pdf").read_bytes())
        run = self.compare("Alpha.pdf", "Copy.pdf")
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "not_comparable")
        self.assertEqual(result["reason"], "duplicate_document")
        self.assertNotIn("difference_eur", result)

    def test_requires_two_distinct_explicit_pdfs(self):
        make_pdf(self.root / "Alpha.pdf", ["Total TTC 100 EUR"])
        (self.root / "Alias.pdf").symlink_to(self.root / "Alpha.pdf")
        for names in (("Alpha.pdf",), ("Alpha.pdf", "Alpha.pdf"), ("Alpha.pdf", "Alias.pdf")):
            with self.subTest(names=names):
                run = self.compare(*names)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, b"")


if __name__ == "__main__":
    unittest.main()
