"""Opt-in acceptance of the actual Linux document-read command with synthetic files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

try:
    from .test_pdf_find import make_pdf
except ImportError:
    from test_pdf_find import make_pdf

HERE = Path(__file__).resolve().parent
BUILD = os.getenv("JARVIS_DOCUMENT_TEST_BUILD_DIR") or os.getenv("JARVIS_PDF_TEST_BUILD_DIR")


@unittest.skipUnless(BUILD, "Set JARVIS_DOCUMENT_TEST_BUILD_DIR to the prepared pilot build")
class DocumentReadAcceptance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def cli(self, name):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-linux"), "document-read", str(self.root), name],
            capture_output=True, timeout=35,
            env={**os.environ, "JARVIS_LINUX_BUILD_DIR": BUILD},
        )

    def assert_refused(self, name, reason):
        run = self.cli(name)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn(reason.encode(), run.stderr)
        self.assertFalse(run.stdout)

    def test_pdf_pages_and_raw_digest_original_unchanged(self):
        source = self.root / "Alpha.pdf"
        make_pdf(source, ["Orion launch record", "Second page: DELTA-17"])
        original = source.read_bytes()
        run = self.cli(source.name)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual((report["status"], report["file"], report["format"]), ("ok", "Alpha.pdf", "pdf"))
        self.assertTrue(report["paginated"])
        self.assertEqual(report["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(report["source_bytes"], len(original))
        self.assertEqual([page["page"] for page in report["pages"]], [1, 2])
        self.assertEqual([p["excerpt"].strip() for p in report["pages"]],
                         ["Orion launch record", "Second page: DELTA-17"])
        self.assertNotIn(str(self.root).encode(), run.stdout)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_excerpt_caps_unicode_without_manufacturing_page(self):
        source = self.root / "Note.txt"
        text = "é" * 319 + "🌟" + "unpublished tail"
        source.write_text(text, encoding="utf-8")
        run = self.cli(source.name)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertFalse(report["paginated"])
        page, = report["pages"]
        self.assertEqual(page["page"], 0)
        self.assertEqual(page["text_code_points"], len(text))
        self.assertTrue(page["excerpt_truncated"])
        self.assertEqual(page["excerpt"], "é" * 319 + "🌟")
        self.assertEqual(page["text_sha256"], hashlib.sha256(text.encode()).hexdigest())

    def test_docx_text_is_unpaginated(self):
        source = self.root / "Note.docx"
        with ZipFile(source, "w", ZIP_DEFLATED) as docx:
            docx.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>Bonjour Atlas</w:t></w:r></w:p></w:body></w:document>',
            )
        run = self.cli(source.name)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertFalse(report["paginated"])
        page, = report["pages"]
        self.assertEqual((page["page"], page["excerpt"]), (0, "Bonjour Atlas\n"))

    def test_docx_with_tracked_changes_or_fields_is_not_previewed(self):
        for marker in ('<x:del><x:r><x:delText>Secret</x:delText></x:r></x:del>',
                       '<x:r><x:instrText>Secret</x:instrText></x:r>'):
            with self.subTest(marker=marker):
                source = self.root / "Révision.docx"
                with ZipFile(source, "w", ZIP_DEFLATED) as docx:
                    docx.writestr(
                        "word/document.xml",
                        '<x:document xmlns:x="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                        '<x:body><x:p>' + marker + '</x:p></x:body></x:document>',
                    )
                self.assert_refused(source.name, "DOCX_COMPLEX_MARKUP")

    def test_markdown_and_csv_are_read_as_text(self):
        for name, text, fmt in [
            ("Plan.MD", "# Plan Atlas\n- phase 1\n", "md"),
            ("Mesures.csv", "lot,montant\nalpha,0.10\n", "csv"),
        ]:
            with self.subTest(name=name):
                (self.root / name).write_text(text, encoding="utf-8")
                run = self.cli(name)
                self.assertEqual(run.returncode, 0, run.stderr)
                report = json.loads(run.stdout)
                self.assertEqual(report["format"], fmt)
                self.assertFalse(report["paginated"])
                page, = report["pages"]
                self.assertEqual((page["page"], page["excerpt"]), (0, text))

    def test_input_bounds_and_safe_paths(self):
        (self.root / "Alpha.txt").write_text("Alpha")
        (self.root / "Alias.txt").symlink_to(self.root / "Alpha.txt")
        (self.root / "Broken.docx").write_bytes(b"not a zip")
        with (self.root / "Gros.txt").open("wb") as stream:
            stream.truncate(2 * 1024 * 1024 + 1)
        make_pdf(self.root / "Scanne.pdf", [""])
        with ZipFile(self.root / "Gros.docx", "w", ZIP_DEFLATED) as docx:
            docx.writestr("word/document.xml", b" " * (2 * 1024 * 1024 + 1))
        for name, reason in [
            ("../Alpha.txt", "UNSAFE_PATH"), ("Alias.txt", "UNSAFE_PATH"),
            ("Scanne.pdf", "OCR_REQUIRED"), ("Gros.txt", "INPUT_TOO_LARGE"),
            ("Gros.docx", "INPUT_TOO_LARGE"), ("Broken.docx", "INVALID_DOCX"),
        ]:
            with self.subTest(name=name):
                self.assert_refused(name, reason)


if __name__ == "__main__":
    unittest.main()
