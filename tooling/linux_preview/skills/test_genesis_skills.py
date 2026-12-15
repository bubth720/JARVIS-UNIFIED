"""GENESIS 1.2 lot S: the nine new skills, run for real through the mission engine (draft -> approve -> mission
-> worker), on demonstration files written by the tests. compare-devis, resume-contrat and suivi-budget call the
real SERVICES pilot: set JARVIS_PDF_TEST_BUILD_DIR to a prepared build (jarvis-linux build-services)."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
sys.path.insert(0, str(LINUX / "autonomy"))
sys.path.insert(0, str(HERE))
import missions as m  # noqa: E402
import skills as sk  # noqa: E402
import fiche_queue as fq  # noqa: E402

MAKE_PDF = runpy.run_path(str(LINUX / "test_pdf_find.py"))["make_pdf"]
EXAMPLES = HERE / "examples"
BUILD = os.getenv("JARVIS_PDF_TEST_BUILD_DIR") or os.getenv("JARVIS_DOCUMENT_TEST_BUILD_DIR")
NINE = ("briefing-matin", "dictee-compte-rendu", "compare-devis", "resume-contrat", "suivi-budget",
        "rappels-echeances", "classement-papiers", "bilan-semaine", "restauration-video")
LEVELS = {"briefing-matin": 0, "dictee-compte-rendu": 1, "compare-devis": 0, "resume-contrat": 0, "suivi-budget": 1,
          "rappels-echeances": 1, "classement-papiers": 2, "bilan-semaine": 0, "restauration-video": 2}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.path = self.state / "missions.sqlite3"
        self.db = self.enterContext(m.connect(self.path))
        if BUILD:
            m.set_control(self.db, "services_build_dir", BUILD)

    def folder(self, name):
        d = self.root / name
        d.mkdir()
        sk.allow_folder(self.db, d)
        return d

    def install(self, name):
        d = sk.draft(self.db, self.state, EXAMPLES / name / "1.0.0")
        sk.approve(self.db, self.state, name, "1.0.0", d["sha256"])

    def run_skill(self, name, inputs):
        self.install(name)
        job = sk.run(self.db, name, inputs)
        with m.worker_lock(self.path) as fd:
            fq.execute_one(self.db, fd, self.state)
        return self.db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()

    def note(self, row):
        res = json.loads(row["result"])
        return (self.state / res["final"]["note"]).read_text(encoding="utf-8")


class Manifests(unittest.TestCase):
    def test_nine_skills_valid_sealed_with_proposed_levels(self):
        for name in NINE:
            man = sk.validate(EXAMPLES / name / "1.0.0")
            self.assertEqual((man["id"], man["level"]), (name, LEVELS[name]))
            self.assertTrue(all(sk.TOOLS[t][0] <= man["level"] for t in man["tools"]))

    def test_new_tools_levels(self):
        self.assertEqual(sk.TOOLS["files.move"][0], 2)
        self.assertEqual(sk.TOOLS["studio.restore"][0], 2)
        self.assertEqual(sk.TOOLS["reminders.add"][0], 1)
        self.assertEqual(sk.TOOLS["audio.transcribe"][0], 1)

    def test_drafts_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with m.connect(state / "missions.sqlite3") as db:
                for name in NINE:
                    sk.draft(db, state, EXAMPLES / name / "1.0.0")
                    with self.assertRaisesRegex(sk.SkillError, "brouillon"):
                        sk.run(db, name, {})


class Pure(Base):
    def test_briefing_matin(self):
        (self.state / "reminders.jsonl").write_text(json.dumps(
            {"id": "x", "date": "2100-01-01", "kind": "garantie", "source": "a", "line": "l"}) + "\n")
        row = self.run_skill("briefing-matin", {})
        self.assertEqual(row["state"], "done", row["error"])
        text = self.note(row)
        self.assertIn("Tour :", text)
        self.assertIn("En attente de ton accord : 0", text)

    def test_rappels_echeances_dedup(self):
        import datetime
        papers = self.folder("papiers")
        soon = (datetime.date.today() + datetime.timedelta(days=10)).strftime("%d/%m/%Y")
        far = (datetime.date.today() + datetime.timedelta(days=400)).isoformat()
        (papers / "notes.md").write_text(f"Garantie du lave-linge : fin le {soon}\nAbonnement salle : {far}\n"
                                         f"Anniversaire de Paul le {soon}\n", encoding="utf-8")
        row = self.run_skill("rappels-echeances", {"dossier": str(papers), "jours": "60"})
        self.assertEqual(row["state"], "done", row["error"])
        reminders = [json.loads(l) for l in (self.state / "reminders.jsonl").read_text().splitlines()]
        self.assertEqual([(r["kind"], r["source"]) for r in reminders], [("garantie", "notes.md")])
        job = sk.run(self.db, "rappels-echeances", {"dossier": str(papers), "jours": "60"})
        with m.worker_lock(self.path) as fd:
            fq.execute_one(self.db, fd, self.state)
        self.assertEqual(len((self.state / "reminders.jsonl").read_text().splitlines()), 1)   # no duplicate
        self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id=?", (job,)).fetchone()[0], "done")

    def test_classement_papiers_moves_never_deletes_and_undo_restores(self):
        inbox, dest = self.folder("arrivee"), self.folder("classes")
        files = {"facture-edf-2026-03.pdf": b"A", "Devis_toiture_2025.pdf": b"B", "photo.jpg": b"C",
                 "contrat-bail.pdf": b"D"}
        for n, b in files.items():
            (inbox / n).write_bytes(b)
        (dest / "factures" / "2026").mkdir(parents=True)
        (dest / "factures" / "2026" / "facture-edf-2026-03.pdf").write_bytes(b"older")   # never overwritten
        row = self.run_skill("classement-papiers", {"dossier": str(inbox), "destination": str(dest)})
        self.assertEqual(row["state"], "done", row["error"])
        self.assertEqual((dest / "devis" / "2025" / "Devis_toiture_2025.pdf").read_bytes(), b"B")
        self.assertEqual((dest / "factures" / "2026" / "facture-edf-2026-03.pdf").read_bytes(), b"older")
        self.assertEqual((inbox / "facture-edf-2026-03.pdf").read_bytes(), b"A")             # left in place
        self.assertEqual(sorted(p.name for p in inbox.iterdir()), ["facture-edf-2026-03.pdf"])
        total = sorted(p.read_bytes() for p in list(dest.rglob("*")) + list(inbox.rglob("*")) if p.is_file())
        self.assertEqual(total, sorted([b"A", b"B", b"C", b"D", b"older"]))                 # nothing deleted
        steps = {r["step"]: json.loads(r["output"]) for r in self.db.execute("SELECT * FROM skill_steps")}
        undo = sk.undo_moves(self.state, steps[1]["undo"])
        self.assertEqual(undo["restored"], 3)
        self.assertEqual(sorted(p.name for p in inbox.iterdir()), sorted(files))
        with self.assertRaises(sk.SkillError):
            sk.undo_moves(self.state, "../missions.sqlite3")

    def test_bilan_semaine(self):
        reports = self.state / "learning" / "reports"
        reports.mkdir(parents=True)
        (reports / "2026-12-14-a1.md").write_text("# Rapport\nVerdict : rejeté (personality_regression)\n")
        row = self.run_skill("bilan-semaine", {})
        self.assertEqual(row["state"], "done", row["error"])
        self.assertIn("rejeté (personality_regression)", self.note(row))

    def stub(self, name, body):
        path = self.root / name
        path.write_text("#!/usr/bin/env python3\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def test_dictee_with_configured_whisper_only(self):
        audio = self.folder("dictees")
        (audio / "reunion.wav").write_bytes(b"RIFF" + b"\0" * 64)
        inputs = {"dossier": str(audio), "fichier": "reunion.wav"}
        ctx = {"state": self.state, "skill": "dictee-compte-rendu"}
        with self.assertRaisesRegex(sk.SkillError, "non configurée"):
            sk.tool_audio_transcribe(self.db, {"folder": str(audio), "file": "reunion.wav"}, ctx)
        model = self.root / "ggml-small.bin"
        model.write_bytes(b"model")
        cli = self.stub("whisper-cli", "import sys\nout=sys.argv[sys.argv.index('-of')+1]\n"
                        "open(out+'.txt','w').write('Réunion du chantier. Le maçon commence lundi prochain à huit heures. "
                        "Il faut commander les tuiles avant vendredi.')\n")
        m.set_control(self.db, "whisper_cli", str(cli))
        m.set_control(self.db, "whisper_model", str(model))
        m.set_control(self.db, "whisper_model_sha256", "0" * 64)
        with self.assertRaisesRegex(sk.SkillError, "empreinte"):
            sk.tool_audio_transcribe(self.db, {"folder": str(audio), "file": "reunion.wav"}, ctx)
        with self.assertRaisesRegex(sk.SkillError, "audio"):
            sk.tool_audio_transcribe(self.db, {"folder": str(audio), "file": "../x.wav"}, ctx)
        self.install("dictee-compte-rendu")
        m.set_control(self.db, "whisper_model_sha256", hashlib.sha256(b"model").hexdigest())
        job = sk.run(self.db, "dictee-compte-rendu", inputs)
        with m.worker_lock(self.path) as fd:
            fq.execute_one(self.db, fd, self.state)
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        self.assertEqual(row["state"], "done", row["error"])
        self.assertIn("commander les tuiles", self.note(row))

    def test_restauration_video_source_untouched(self):
        videos, out = self.folder("videos"), self.folder("restaurees")
        (videos / "mariage.mp4").write_bytes(b"VIDEO")
        cli = self.stub("studio-ia", "import json,sys,shutil\njob=json.load(open(sys.argv[2]))\n"
                        "assert job['schema']=='jarvis.studio-job/1' and job['overwrite'] is False\n"
                        "open(job['output'],'wb').write(open(job['source'],'rb').read()+'|'.join(job['presets']).encode())\n")
        m.set_control(self.db, "studio_ia_cli", str(cli))
        row = self.run_skill("restauration-video", {"dossier": str(videos), "fichier": "mariage.mp4",
                                                    "destination": str(out), "phrase": "enlève le bruit, c'est flou"})
        self.assertEqual(row["state"], "done", row["error"])
        self.assertEqual((videos / "mariage.mp4").read_bytes(), b"VIDEO")
        self.assertEqual((out / "mariage.restaure.mp4").read_bytes(), b"VIDEOdebruitage|nettete")
        job = sk.run(self.db, "restauration-video", {"dossier": str(videos), "fichier": "mariage.mp4",
                                                     "destination": str(out), "phrase": "fais un montage"})
        with m.worker_lock(self.path) as fd:
            fq.execute_one(self.db, fd, self.state)
        res = json.loads(self.db.execute("SELECT result FROM jobs WHERE id=?", (job,)).fetchone()[0])
        self.assertTrue(res["skipped"])                                          # unknown phrase: nothing launched

    def test_budget_check_alone(self):
        out = sk.tool_budget_check(self.db, {"groups": {"groups": {"courses": "-412.30", "loisirs": "-80.00"}},
                                             "limits": "courses=400;loisirs=150;voyage=50"}, {})
        self.assertEqual(out["alerts"], [{"category": "courses", "spent_eur": "412.30", "limit_eur": "400.00",
                                          "over_eur": "12.30"}])
        self.assertEqual(out["unknown_limits"], ["voyage"])

    def test_contract_clauses_alone(self):
        pages = [{"page": 1, "excerpt": "Le contrat est conclu pour une duree de 12 mois. Abonnement 29,99 EUR par mois."},
                 {"page": 2, "excerpt": "Il est renouvele par tacite reconduction. Preavis de 30 jours. "
                                        "Frais de resiliation : 49 EUR."}]
        out = sk.tool_contract_clauses(self.db, {"pages": pages}, {})
        self.assertEqual(out["traps"], ["reconduction", "penalite"])
        self.assertEqual(out["missing"], [])
        self.assertEqual({c["kind"]: c["page"] for c in out["clauses"] if c["kind"] == "preavis"}, {"preavis": 2})


@unittest.skipUnless(BUILD, "Set JARVIS_PDF_TEST_BUILD_DIR to the prepared SERVICES build")
class RealPilot(Base):
    def test_compare_devis_three_quotes(self):
        d = self.folder("devis")
        MAKE_PDF(d / "toiture-a.pdf", ["Devis toiture", "Total TTC 4 250,00 EUR"])
        MAKE_PDF(d / "toiture-b.pdf", ["Montant total TTC 3 980,50 EUR"])
        MAKE_PDF(d / "toiture-c.pdf", ["Total TTC: 4 410,00 EUR"])
        row = self.run_skill("compare-devis", {"dossier": str(d), "fichiers": "toiture-a.pdf,toiture-b.pdf,toiture-c.pdf"})
        self.assertEqual(row["state"], "done", row["error"])
        steps = {r["step"]: json.loads(r["output"]) for r in self.db.execute("SELECT * FROM skill_steps")}
        cmp = steps[0]
        self.assertEqual(cmp["lowest"], "toiture-b.pdf")
        self.assertEqual([(q["file"], q["total_eur"], q["above_lowest_eur"]) for q in cmp["quotes"]],
                         [("toiture-b.pdf", "3980.50", "0.00"), ("toiture-a.pdf", "4250.00", "269.50"),
                          ("toiture-c.pdf", "4410.00", "429.50")])
        self.assertIn("toiture-b.pdf** : 3980.50", self.note(row))

    def test_resume_contrat(self):
        d = self.folder("contrats")
        MAKE_PDF(d / "box.pdf", ["Contrat box internet, duree de 12 mois.", "Abonnement 29,99 EUR par mois.",
                                 "Tacite reconduction. Preavis de 30 jours.", "Frais de resiliation 49 EUR."])
        row = self.run_skill("resume-contrat", {"dossier": str(d), "fichier": "box.pdf"})
        self.assertEqual(row["state"], "done", row["error"])
        text = self.note(row)
        self.assertIn("preavis : « Preavis de 30 jours » (p. 3)", text)
        self.assertIn("Points d'attention :** reconduction, penalite", text)

    def test_suivi_budget(self):
        d = self.folder("banque")
        (d / "releve.csv").write_text("date,libelle,montant,categorie\n2026-12-01,Supermarche,-212.30,courses\n"
                                      "2026-12-08,Marche,-200.00,courses\n2026-12-10,Cinema,-24.00,loisirs\n"
                                      "2026-12-12,Salaire,2100.00,revenus\n", encoding="utf-8")
        row = self.run_skill("suivi-budget", {"dossier": str(d), "fichier": "releve.csv", "colonne_montant": "montant",
                                              "colonne_categorie": "categorie", "limites": "courses=400;loisirs=150"})
        self.assertEqual(row["state"], "done", row["error"])
        text = self.note(row)
        self.assertIn("courses : 412.30 € pour une limite de 400.00 € (+12.30 €)", text)
        self.assertNotIn("loisirs : 24.00 € pour une limite", text)


if __name__ == "__main__":
    unittest.main()
