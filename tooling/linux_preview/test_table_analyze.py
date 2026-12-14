"""Opt-in acceptance of the actual Linux table-analyze command with synthetic files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
BUILD = os.getenv("JARVIS_TABLE_TEST_BUILD_DIR") or os.getenv("JARVIS_PDF_TEST_BUILD_DIR")


@unittest.skipUnless(BUILD, "Set JARVIS_TABLE_TEST_BUILD_DIR to the prepared pilot build")
class TableAnalyzeAcceptance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def cli(self, name, operation, column, *group, locale=None):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-linux"), "table-analyze", str(self.root),
             name, operation, column, *group],
            capture_output=True, timeout=35,
            env={**os.environ, "JARVIS_LINUX_BUILD_DIR": BUILD,
                 **({"LC_ALL": locale} if locale else {})},
        )

    def assert_refused(self, name, reason, operation="stats", column="volume", *group):
        run = self.cli(name, operation, column, *group)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(reason.encode(), run.stderr)
        self.assertFalse(run.stdout)

    def test_exact_csv_statistics_and_source_unchanged(self):
        source = self.root / "mesures.csv"
        raw = "volume,libellé\r\n0.10,Orion\r\n0.20,Pavo\r\n0.40,Orion\r\n".encode()
        source.write_bytes(raw)
        run = self.cli(source.name, "stats", "volume")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual((report["status"], report["row_count"]), ("ok", 3))
        self.assertEqual(report["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertNotIn(str(self.root).encode(), run.stdout)
        self.assertNotIn(b"Orion", run.stdout)
        stats = report["statistics"]["volume"]
        self.assertEqual((stats["count"], stats["sum"], stats["min"], stats["max"]),
                         ("3", "0.70", "0.10", "0.40"))
        self.assertEqual(stats["exact_mean_fraction"], "0.70/3")
        self.assertFalse(stats["mean_is_exact"])
        self.assertEqual(stats["mean_precision"], "DECIMAL128")
        self.assertEqual(stats["unit"], "")
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_json_group_totals_are_exact(self):
        source = self.root / "mesures.JSON"
        source.write_text(
            '[{"lot":"alpha","volume":"0.10"},{"lot":"alpha","volume":0.20},'
            '{"lot":"bêta","volume":"1.35"}]', encoding="utf-8")
        run = self.cli(source.name, "group-sum", "volume", "lot")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["group_column"], "lot")
        self.assertEqual(report["groups"], {"alpha": "0.30", "bêta": "1.35"})

    def test_group_labels_do_not_merge_under_an_ascii_locale(self):
        source = self.root / "Valeurs.csv"
        source.write_text("volume,lot\n0.10,bêta\n0.20,b?ta\n0.30,lune🌙\n", encoding="utf-8")
        run = self.cli(source.name, "group-sum", "volume", "lot", locale="C")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["groups"],
                         {"bêta": "0.10", "b?ta": "0.20", "lune🌙": "0.30"})

    def test_invalid_surrogates_cannot_overwrite_a_group(self):
        source = self.root / "Valeurs.json"
        source.write_bytes(br'[{"lot":"\uD800","volume":"0.10"},{"lot":"?","volume":"0.20"}]')
        self.assert_refused(source.name, "INVALID_GROUP_LABEL", "group-sum", "volume", "lot")

    def test_invalid_inputs_and_paths_fail_closed(self):
        (self.root / "Valeurs.csv").write_bytes(b"volume\n0.10\n")
        (self.root / "Lien.csv").symlink_to(self.root / "Valeurs.csv")
        with (self.root / "Grand.csv").open("wb") as stream:
            stream.truncate(2 * 1024 * 1024 + 1)
        for name, body in [
            ("UTF.csv", b"volume\n\xff\n"),
            ("Formule.csv", b"volume\n=4+2\n"),
            ("Doublon.json", b'[{"volume":1,"volume":2}]'),
            ("Objet.json", b'{"volume":1}'),
            ("Vide.csv", b"volume\n"),
        ]:
            (self.root / name).write_bytes(body)
        for name, error in [
            ("Lien.csv", "UNSAFE_PATH"), ("../Valeurs.csv", "UNSAFE_PATH"),
            ("Grand.csv", "INPUT_TOO_LARGE"), ("UTF.csv", "INVALID_UTF8"),
            ("Formule.csv", "TYPE_MISMATCH"), ("Doublon.json", "DUPLICATE_OR_EXCESS_FIELDS"),
            ("Objet.json", "INVALID_TABLE"), ("Vide.csv", "EMPTY_DATA"),
        ]:
            with self.subTest(name=name):
                self.assert_refused(name, error)
        self.assert_refused("Valeurs.csv", "UNKNOWN_COLUMN", "stats", "autre")
        self.assert_refused("Valeurs.csv", "USAGE", "exécuter", "volume")

    def test_group_cardinality_has_a_hard_limit(self):
        name = "Lots.csv"
        (self.root / name).write_text(
            "volume,lot\n" + "".join(f"1,lot-{n}\n" for n in range(101)),
            encoding="utf-8",
        )
        self.assert_refused(name, "TOO_MANY_GROUPS", "group-sum", "volume", "lot")


if __name__ == "__main__":
    unittest.main()
