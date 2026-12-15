"""Opt-in acceptance of the actual Java/PDFBox Linux launcher against synthetic PDFs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
BUILD = os.getenv("JARVIS_PDF_TEST_BUILD_DIR")


def make_pdf(path, lines):
    count = len(lines)
    pages = list(range(4, 4 + count * 2, 2))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Count {count} /Kids [{' '.join(f'{n} 0 R' for n in pages)}] >>".encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for number, line in zip(pages, lines):
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] "
                        f"/Resources << /Font << /F1 3 0 R >> >> /Contents {number+1} 0 R >>").encode())
        stream = f"BT /F1 12 Tf 35 200 Td ({line}) Tj ET".encode() if line else b""
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


@unittest.skipUnless(BUILD, "Set JARVIS_PDF_TEST_BUILD_DIR to the prepared pilot build")
class PdfFindAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp).resolve()
        make_pdf(self.root / "Alpha.pdf", ["Societe Alpha", "Total TTC 1200 EUR"])
        make_pdf(self.root / "Beta.pdf", ["Total TTC 900 EUR"])
        make_pdf(self.root / "SansTexte.pdf", [""])

    def cli(self, query, *names):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-linux"), "pdf-find", str(self.root), *names],
            input=query, capture_output=True, timeout=35,
            env={**os.environ, "JARVIS_LINUX_BUILD_DIR": BUILD},
        )

    def test_exact_pages_and_source_unchanged(self):
        baseline = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir()}
        run = self.cli(b"total ttc\n", "Alpha.pdf", "Beta.pdf")
        self.assertEqual(run.returncode, 0, run.stderr)
        matches = json.loads(run.stdout)["matches"]
        self.assertEqual([(m["file"], m["page"], m["quote"].strip()) for m in matches],
                         [("Alpha.pdf", 2, "Total TTC 1200 EUR"), ("Beta.pdf", 1, "Total TTC 900 EUR")])
        self.assertEqual([m["source_sha256"] for m in matches], [baseline["Alpha.pdf"], baseline["Beta.pdf"]])
        self.assertEqual(baseline, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir()})
        self.assertNotIn(str(self.root).encode(), run.stdout)

    def test_invalid_or_unselected_files_produce_no_output(self):
        (self.root / "Lien.pdf").symlink_to(self.root / "Alpha.pdf")
        with (self.root / "Grand.pdf").open("wb") as file:
            file.truncate(2 * 1024 * 1024 + 1)
        for query, file, reason in [(b"total", "Lien.pdf", b"UNSAFE_PATH"), (b"total", "../Alpha.pdf", b"UNSAFE_PATH"),
                                    (b"total", "Grand.pdf", b"INPUT_TOO_LARGE"),
                                    (b"total", "SansTexte.pdf", b"OCR_REQUIRED"), (b"\x00total", "Alpha.pdf", b"INVALID_QUERY")]:
            with self.subTest(file=file):
                run = self.cli(query, file)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(reason, run.stderr)
                self.assertEqual(run.stdout, b"")

    def test_absence_is_explicit(self):
        run = self.cli(b"Introuvable", "Alpha.pdf")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), {"status": "no_match", "matches": []})


if __name__ == "__main__":
    unittest.main()
