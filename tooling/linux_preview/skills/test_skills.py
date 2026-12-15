"""GENESIS 1.1 lot 5: skills on the real mission engine, a real synthetic ZIM and (opt-in) the real SERVICES PDF pilot."""
import json
import os
from pathlib import Path
import runpy
import shutil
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

CREATE_ZIM = runpy.run_path(str(LINUX / "test_kiwix_search.py"))["create"]
MAKE_PDF = runpy.run_path(str(LINUX / "test_pdf_find.py"))["make_pdf"]
EXAMPLES = HERE / "examples"
BUILD = os.getenv("JARVIS_DOCUMENT_TEST_BUILD_DIR") or os.getenv("JARVIS_PDF_TEST_BUILD_DIR")
T0 = 1_800_000_000


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.zimdir = tempfile.TemporaryDirectory()
        cls.zim = Path(cls.zimdir.name) / "w.zim"
        CREATE_ZIM(cls.zim, True)

    @classmethod
    def tearDownClass(cls):
        cls.zimdir.cleanup()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.path = self.state / "missions.sqlite3"
        self.db = self.enterContext(m.connect(self.path))

    def copy(self, name, version="1.0.0"):
        dest = Path(tempfile.mkdtemp(dir=self.root)) / name / version
        shutil.copytree(EXAMPLES / name / "1.0.0", dest)
        if version != "1.0.0":
            man = json.loads((dest / "skill.json").read_text())
            man["version"] = version
            man["description"] += " (révision)"
            (dest / "skill.json").write_text(json.dumps(man, ensure_ascii=False))
            sk.seal(dest)
        return dest

    def install(self, name, version="1.0.0"):
        d = sk.draft(self.db, self.state, self.copy(name, version))
        sk.approve(self.db, self.state, name, version, d["sha256"])
        return d

    def work(self):
        with m.worker_lock(self.path) as fd:
            return fq.execute_one(self.db, fd, self.state)


class Manifests(Base):
    def test_examples_are_valid_and_sealed(self):
        for name in ("fiche-quotidienne", "resume-pdf"):
            self.assertEqual(sk.validate(EXAMPLES / name / "1.0.0")["id"], name)

    def test_tampering_breaks_the_seal(self):
        src = self.copy("fiche-quotidienne")
        (src / "SKILL.md").write_text("autre chose")
        with self.assertRaisesRegex(sk.SkillError, "Empreinte"):
            sk.validate(src)

    def test_closed_registry_and_levels(self):
        for change, msg in (({"tools": ["shell.exec"]}, "registre"),
                            ({"tools": ["folder.write", "outbox.write"]}, "niveau"),
                            ({"steps": [{"tool": "kiwix.fiche", "args": {"zim": "${input.inconnu}", "query": "x"}}]},
                             "non déclarée")):
            src = self.copy("fiche-quotidienne")
            man = json.loads((src / "skill.json").read_text())
            man.update(change)
            (src / "skill.json").write_text(json.dumps(man))
            sk.seal(src)
            with self.assertRaisesRegex(sk.SkillError, msg):
                sk.validate(src)

    def test_forward_reference_refused(self):
        src = self.copy("fiche-quotidienne")
        man = json.loads((src / "skill.json").read_text())
        man["steps"][0]["args"]["query"] = "${steps.1.status}"
        (src / "skill.json").write_text(json.dumps(man))
        sk.seal(src)
        with self.assertRaisesRegex(sk.SkillError, "non encore"):
            sk.validate(src)


class Lifecycle(Base):
    def test_draft_never_runs(self):
        sk.draft(self.db, self.state, self.copy("fiche-quotidienne"))
        with self.assertRaisesRegex(sk.SkillError, "brouillon"):
            sk.run(self.db, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        with self.assertRaisesRegex(m.QueueError, "skill_not_approved"):
            m.add_mission(self.db, sk.KIND, "skill:fiche-quotidienne", "active", "{}")
        with self.assertRaisesRegex(sk.SkillError, "approuvé"):
            sk.attach_trigger(self.db, self.state, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})

    def test_approval_needs_displayed_digest(self):
        sk.draft(self.db, self.state, self.copy("fiche-quotidienne"))
        with self.assertRaisesRegex(sk.SkillError, "Empreinte"):
            sk.approve(self.db, self.state, "fiche-quotidienne", "1.0.0", "0" * 64)

    def test_refused_draft_stays_inactive(self):
        sk.draft(self.db, self.state, self.copy("fiche-quotidienne"))
        sk.refuse(self.db, "fiche-quotidienne", "1.0.0")
        self.assertIsNone(m.approved_skill(self.db, "skill:fiche-quotidienne", "active"))

    def test_change_is_new_version_and_rollback_keeps_old(self):
        self.install("fiche-quotidienne")
        with self.assertRaisesRegex(sk.SkillError, "nouvelle version"):
            sk.draft(self.db, self.state, self.copy("fiche-quotidienne"))
        self.install("fiche-quotidienne", "1.1.0")
        self.assertEqual(m.approved_skill(self.db, "skill:fiche-quotidienne", "active")["version"], "1.1.0")
        out = sk.rollback(self.db, "fiche-quotidienne")
        self.assertEqual((out["active"], out["retired"]), ("1.0.0", "1.1.0"))
        self.assertTrue((self.state / "skills" / "fiche-quotidienne" / "1.1.0" / "skill.json").exists())

    def test_level_is_enforced_by_the_engine(self):
        src = self.copy("fiche-quotidienne")
        man = json.loads((src / "skill.json").read_text())
        man["level"] = 2
        (src / "skill.json").write_text(json.dumps(man))
        sk.seal(src)
        d = sk.draft(self.db, self.state, src)
        sk.approve(self.db, self.state, "fiche-quotidienne", "1.0.0", d["sha256"])
        inputs = {"theme": "Mars", "zim": str(self.zim)}
        m.grant(self.db, sk.KIND, 1, 7)
        tid = sk.attach_trigger(self.db, self.state, "fiche-quotidienne", inputs)
        out = m.tick(self.db, memory=10**9)
        self.assertEqual(out["created"], [])
        self.assertIn("grant_level", out["denied"][0]["reason"])
        m.grant(self.db, sk.KIND, 2, 7)
        self.db.execute("UPDATE triggers SET next_at=0 WHERE id=?", (tid,))
        self.assertEqual(len(m.tick(self.db, memory=10**9)["created"]), 1)

    def test_level_3_skill_needs_per_mission_approval(self):
        src = self.copy("fiche-quotidienne")
        man = json.loads((src / "skill.json").read_text())
        man["level"] = 3
        (src / "skill.json").write_text(json.dumps(man))
        sk.seal(src)
        d = sk.draft(self.db, self.state, src)
        sk.approve(self.db, self.state, "fiche-quotidienne", "1.0.0", d["sha256"])
        job = sk.run(self.db, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        self.assertEqual(m.status(self.db, job)["state"], "awaiting_approval")


class Runs(Base):
    def test_daily_fiche_real_zim(self):
        self.install("fiche-quotidienne")
        job = sk.run(self.db, "fiche-quotidienne", {"theme": "planète rouge", "zim": str(self.zim)})
        self.assertEqual(self.work()["state"], "done")
        res = m.status(self.db, job)["result"]
        self.assertTrue(res["success"])
        note = self.state / res["final"]["note"]
        self.assertIn("Mars est la planète rouge", note.read_text())
        steps = self.db.execute("SELECT step,tool,state FROM skill_steps WHERE job=? ORDER BY step", (job,)).fetchall()
        self.assertEqual([tuple(s) for s in steps], [(0, "kiwix.fiche", "done"), (1, "outbox.write", "done")])

    def test_trigger_runs_active_version(self):
        self.install("fiche-quotidienne")
        sk.attach_trigger(self.db, self.state, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        m.grant(self.db, sk.KIND, 0, 7)
        self.assertEqual(len(m.tick(self.db, memory=10**9)["created"]), 1)
        self.assertEqual(self.work()["state"], "done")

    def test_resume_after_interruption_skips_done_steps(self):
        self.install("fiche-quotidienne")
        job = sk.run(self.db, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        row = m.claim(self.db)
        marker = {"kind": "extractive_fiche_v1", "status": "ok", "archive": "a", "archive_uuid": "u",
                  "sources": [{"citation": 1, "title": "Journalisé", "entry_path": "J", "excerpt": "Sortie reprise."}]}
        self.db.execute("INSERT INTO skill_steps(job,step,tool,state,output,ts) VALUES(?,0,'kiwix.fiche','done',?,1)",
                        (job, m.encode(marker)))
        self.db.execute("UPDATE jobs SET lease_seconds=0 WHERE id=?", (row["id"],))   # crash: lease expires
        self.assertEqual(self.work()["state"], "done")
        note = self.state / m.status(self.db, job)["result"]["final"]["note"]
        self.assertIn("Sortie reprise.", note.read_text())          # step 0 was not redone

    def test_tampered_store_is_not_run(self):
        self.install("fiche-quotidienne")
        sk.run(self.db, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        (self.state / "skills" / "fiche-quotidienne" / "1.0.0" / "SKILL.md").write_text("modifié")
        self.assertEqual(self.work()["state"], "failed")

    def test_folder_must_be_authorized(self):
        self.install("resume-pdf")
        folder = self.root / "depot"; folder.mkdir()
        sk.run(self.db, "resume-pdf", {"dossier": str(folder)})
        self.assertNotEqual(self.work()["state"], "done")           # not authorized: step 0 fails

    def test_empty_folder_is_a_quiet_success(self):
        self.install("resume-pdf")
        folder = self.root / "depot"; folder.mkdir()
        sk.allow_folder(self.db, folder)
        job = sk.run(self.db, "resume-pdf", {"dossier": str(folder)})
        self.assertEqual(self.work()["state"], "done")
        self.assertTrue(m.status(self.db, job)["result"]["skipped"])
        self.assertFalse((self.state / "outbox").exists())

    def test_learning_feed_needs_consent(self):
        d = self.install("fiche-quotidienne")
        sk.run(self.db, "fiche-quotidienne", {"theme": "Mars", "zim": str(self.zim)})
        self.work()
        self.assertEqual(sk.learning_records(self.db), [])
        sk.set_learnable(self.db, "fiche-quotidienne", "1.0.0", d["sha256"], True)
        self.assertEqual(len(sk.learning_records(self.db)), 1)

    @unittest.skipUnless(BUILD, "Set JARVIS_PDF_TEST_BUILD_DIR to the prepared SERVICES pilot build")
    def test_pdf_summary_real_services_pilot(self):
        self.install("resume-pdf")
        folder = (self.root / "depot"); folder.mkdir()
        MAKE_PDF(folder / "Rapport.pdf", ["Le rapport annuel décrit trois chantiers prioritaires.",
                                           "La seconde page conclut que le budget est respecté."])
        original = (folder / "Rapport.pdf").read_bytes()
        sk.allow_folder(self.db, folder)
        self.db.execute("INSERT INTO control(key,value) VALUES('services_build_dir',?)", (BUILD,))
        job = sk.run(self.db, "resume-pdf", {"dossier": str(folder)})
        self.assertEqual(self.work()["state"], "done", m.journal(self.db, 5))
        note = (self.state / m.status(self.db, job)["result"]["final"]["note"]).read_text()
        self.assertIn("trois chantiers prioritaires", note)
        self.assertIn("(p. 2)", note)
        self.assertEqual((folder / "Rapport.pdf").read_bytes(), original)
        again = sk.run(self.db, "resume-pdf", {"dossier": str(folder)}, priority=51)
        self.assertEqual(again, job)                                    # same request: deduplicated


if __name__ == "__main__":
    unittest.main()
