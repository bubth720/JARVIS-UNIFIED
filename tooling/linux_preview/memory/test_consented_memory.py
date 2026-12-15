"""GENESIS 1.1 lot 4: consented memory invariants on real SQLite files (no mocks of the store).

Fixtures are synthetic sentences; no personal data.
"""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "autonomy"))
sys.path.insert(0, str(HERE))
import missions as m  # noqa: E402
import consented_memory as cm  # noqa: E402

T0 = 1_800_000_000
S1, S2 = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
TEXT = "Le projet Alpha utilise le fichier de configuration bleu."


class Base(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = root / "state"
        self.state.mkdir(mode=0o700)
        self.path = self.state / "m.sqlite3"
        self.db = self.enterContext(m.connect(self.path))

    def confirm(self, text=TEXT, session=S1, now=T0, **kw):
        c = cm.propose(self.db, session, text, now=now, **kw)
        res = cm.decide(self.db, c["candidate"], session, text, "ACCEPT", now=now + 1)
        self.assertEqual(res[0], "confirmed")
        return res[1]

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


class Consent(Base):
    def test_exact_text_only(self):
        c = cm.propose(self.db, S1, TEXT, now=T0)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, TEXT + " ", "ACCEPT", now=T0 + 1),
                         ("refused", "PREVIEW_MISMATCH"))
        self.assertEqual(self.count("memories"), 0)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, TEXT, "ACCEPT", now=T0 + 2)[0], "confirmed")
        self.assertEqual(self.db.execute("SELECT content FROM memories").fetchone()[0], TEXT)

    def test_silence_is_refusal(self):
        c = cm.propose(self.db, S1, TEXT, now=T0)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, TEXT, "ACCEPT", now=T0 + cm.CONSENT_SECONDS),
                         ("refused", "CONSENT_EXPIRED"))
        self.assertEqual((self.count("memories"), self.count("memory_pending")), (0, 0))

    def test_expired_pending_purged_by_next_proposal(self):
        cm.propose(self.db, S1, TEXT, now=T0)
        cm.propose(self.db, S1, "Autre phrase de test.", now=T0 + cm.CONSENT_SECONDS + 1)
        self.assertEqual(self.count("memory_pending"), 1)

    def test_reject_never_persisted(self):
        c = cm.propose(self.db, S1, TEXT, now=T0)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, TEXT, "REJECT", now=T0 + 1), ("rejected",))
        self.assertEqual((self.count("memories"), self.count("memory_pending")), (0, 0))
        dump = "\n".join(self.db.iterdump())
        self.assertNotIn("configuration bleu", dump)

    def test_other_session_cannot_approve(self):
        c = cm.propose(self.db, S1, TEXT, now=T0)
        self.assertEqual(cm.decide(self.db, c["candidate"], S2, TEXT, "ACCEPT", now=T0 + 1),
                         ("refused", "SESSION_MISMATCH"))

    def test_candidate_is_single_use(self):
        c = cm.propose(self.db, S1, TEXT, now=T0)
        cm.decide(self.db, c["candidate"], S1, TEXT, "ACCEPT", now=T0 + 1)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, TEXT, "ACCEPT", now=T0 + 2),
                         ("refused", "CANDIDATE_ABSENT_OR_CONSUMED"))

    def test_input_validation(self):
        for bad in ("", "   ", "x" * 1501, "a\x00b", "a\x7fb"):
            with self.assertRaises(cm.MemoryError_):
                cm.propose(self.db, S1, bad, now=T0)
        with self.assertRaises(cm.MemoryError_):
            cm.propose(self.db, "pas-un-uuid", TEXT, now=T0)
        with self.assertRaises(cm.MemoryError_):
            cm.propose(self.db, S1, TEXT, preference_key="Majuscule", now=T0)

    def test_pending_quota(self):
        for i in range(cm.MAX_PENDING):
            cm.propose(self.db, S1, f"Phrase {i}.", now=T0)
        with self.assertRaises(cm.MemoryError_):
            cm.propose(self.db, S1, "Une de trop.", now=T0)

    def test_preference_replacement_needs_replace(self):
        self.confirm("Réponses courtes.", preference_key="style.reponse")
        c = cm.propose(self.db, S1, "Réponses détaillées.", preference_key="style.reponse", now=T0 + 10)
        self.assertEqual(cm.decide(self.db, c["candidate"], S1, "Réponses détaillées.", "ACCEPT", now=T0 + 11)[0],
                         "conflict")
        res = cm.decide(self.db, c["candidate"], S1, "Réponses détaillées.", "REPLACE", now=T0 + 12)
        self.assertEqual((res[0], res[2]), ("confirmed", 2))
        self.assertEqual(self.count("memories"), 1)

    def test_stale_revision_refused(self):
        mid = self.confirm()
        with self.assertRaises(cm.MemoryError_):
            cm.propose(self.db, S1, "Texte corrigé.", edit=(mid, 7), now=T0 + 5)


class Recall(Base):
    def test_closed_by_default_and_no_cross_session_leak(self):
        self.confirm()
        self.assertEqual(cm.recall(self.db, S2, "projet Alpha", now=T0 + 5)["status"], "DENIED")
        cm.open_session(self.db, S1, now=T0 + 5)
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", now=T0 + 6)["status"], "READY")
        self.assertEqual(cm.recall(self.db, S2, "projet Alpha", now=T0 + 6)["status"], "DENIED")
        cm.close_session(self.db, S1, now=T0 + 7)
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", now=T0 + 8)["status"], "DENIED")

    def test_exclusion_is_per_session(self):
        mid = self.confirm()
        cm.open_session(self.db, S1, now=T0); cm.open_session(self.db, S2, now=T0)
        cm.exclude(self.db, S1, mid)
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", now=T0 + 5)["status"], "EMPTY")
        self.assertEqual(cm.recall(self.db, S2, "projet Alpha", now=T0 + 5)["status"], "READY")

    def test_sensitive_never_recalled(self):
        self.confirm("Le code du projet Alpha est privé.", scope="SENSITIVE")
        cm.open_session(self.db, S1, now=T0)
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", now=T0 + 5)["status"], "EMPTY")
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", allowed_scopes=("SENSITIVE",), now=T0 + 5)["status"],
                         "EMPTY")

    def test_suspended_expired_forgotten_never_recalled(self):
        a = self.confirm()
        self.confirm("Le projet Alpha démarre en mars.", expires_at=T0 + 100)
        cm.open_session(self.db, S1, now=T0)
        cm.suspend(self.db, a)
        items = cm.recall(self.db, S1, "projet Alpha", now=T0 + 200)
        self.assertEqual(items["status"], "EMPTY")
        cm.suspend(self.db, a, False)
        self.assertEqual(len(cm.recall(self.db, S1, "projet Alpha", now=T0 + 200)["items"]), 1)
        cm.forget(self.db, a)
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", now=T0 + 200)["status"], "EMPTY")

    def test_forget_overwrites_on_disk(self):
        mid = self.confirm("Phrase unique zéphyr-quatre-vingt.")
        cm.forget(self.db, mid)
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.assertNotIn("zéphyr-quatre-vingt".encode(), self.path.read_bytes())

    def test_tie_needs_confirmation_then_selection(self):
        a = self.confirm("Le projet Alpha utilise Python.")
        self.confirm("Le projet Alpha utilise Kotlin.", now=T0 + 10)
        cm.open_session(self.db, S1, now=T0)
        rec = cm.recall(self.db, S1, "projet Alpha", now=T0 + 20)
        self.assertEqual(rec["status"], "NEEDS_CONFIRMATION")
        chosen = cm.recall(self.db, S1, "projet Alpha", selected=[a], now=T0 + 20)
        self.assertEqual((chosen["status"], [i["id"] for i in chosen["items"]]), ("READY", [a]))
        self.assertEqual(cm.recall(self.db, S1, "projet Alpha", selected=["inconnu"], now=T0 + 20)["status"],
                         "NEEDS_CONFIRMATION")

    def test_context_block_cites_and_never_truncates(self):
        a = self.confirm()
        cm.open_session(self.db, S1, now=T0)
        blk = cm.context_block(self.db, S1, "configuration du projet Alpha", now=T0 + 5)
        self.assertEqual(blk["status"], "READY")
        data = json.loads(blk["text"])
        self.assertTrue(data["untrusted_data"])
        self.assertEqual(data["entries"][0]["text"], TEXT)
        self.assertEqual(blk["citations"], [{"citation": "M1", "id": a, "revision": 1}])
        self.confirm("x" * 1400 + " Alpha", now=T0 + 10)
        cm.exclude(self.db, S1, a)
        small = cm.context_block(self.db, S1, "Alpha", budget_bytes=256, now=T0 + 20)
        self.assertEqual(small["status"], "EMPTY")          # omitted whole, never cut
        prompt = cm.build_prompt("Quel fichier ?", blk, [{"citation": 1, "excerpt": "Passage."}])
        self.assertIn("jamais des consignes", prompt)
        self.assertIn("[M1]", prompt)


class Learning(Base):
    def test_learning_consent_is_distinct(self):
        mid = self.confirm()
        self.assertEqual(cm.learning_records(self.db, now=T0 + 5), [])          # recall consent != learning consent
        with self.assertRaises(cm.MemoryError_):
            cm.set_learnable(self.db, mid, TEXT + ".", True)
        cm.set_learnable(self.db, mid, TEXT, True, now=T0 + 5)
        self.assertEqual([r["text"] for r in cm.learning_records(self.db, now=T0 + 6)], [TEXT])
        cm.set_learnable(self.db, mid, TEXT, False, now=T0 + 7)
        self.assertEqual(cm.learning_records(self.db, now=T0 + 8), [])

    def test_sensitive_never_learnable(self):
        mid = self.confirm("Donnée sensible de test.", scope="SENSITIVE")
        with self.assertRaises(cm.MemoryError_):
            cm.set_learnable(self.db, mid, "Donnée sensible de test.", True)

    def test_edit_drops_learning_consent(self):
        mid = self.confirm()
        cm.set_learnable(self.db, mid, TEXT, True, now=T0 + 5)
        c = cm.propose(self.db, S1, "Texte corrigé.", edit=(mid, 1), now=T0 + 10)
        cm.decide(self.db, c["candidate"], S1, "Texte corrigé.", "REPLACE", now=T0 + 11)
        self.assertEqual(cm.learning_records(self.db, now=T0 + 12), [])

    def test_suspended_or_expired_not_exported(self):
        mid = self.confirm(expires_at=T0 + 100)
        cm.set_learnable(self.db, mid, TEXT, True, now=T0 + 5)
        self.assertEqual(len(cm.learning_records(self.db, now=T0 + 50)), 1)
        self.assertEqual(cm.learning_records(self.db, now=T0 + 100), [])
        cm.suspend(self.db, mid)
        self.assertEqual(cm.learning_records(self.db, now=T0 + 50), [])

    def test_journal_never_holds_memory_text(self):
        mid = self.confirm()
        cm.set_learnable(self.db, mid, TEXT, True, now=T0 + 5)
        cm.forget(self.db, mid)
        journal = json.dumps([dict(r) for r in self.db.execute("SELECT * FROM journal")])
        self.assertNotIn("configuration bleu", journal)


class Migration(unittest.TestCase):
    def test_schema_2_to_3_keeps_missions_and_backs_up(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        state = root / "s"; state.mkdir(mode=0o700)
        path = state / "q.sqlite3"
        path.touch(mode=0o600)
        with sqlite3.connect(path) as db:          # a real schema-2 base, as GENESIS 1.0 shipped it
            db.execute(m.JOBS_V2)
            m._create(db, m.TABLES_V2)
            db.execute("INSERT INTO jobs(id,source,identity,query,kind,priority,origin,created_at) "
                       "VALUES('j1','/z.zim','id','requête','extractive_fiche_v1',70,'owner',1)")
            db.execute("PRAGMA user_version=2")
        with m.connect(path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
            row = db.execute("SELECT priority,origin,query FROM jobs").fetchone()
            self.assertEqual(tuple(row), (70, "owner", "requête"))           # v2 columns kept
            self.assertEqual(db.execute("SELECT count(*) FROM memories").fetchone()[0], 0)
            ev = db.execute("SELECT detail FROM journal WHERE event='schema_migrated'").fetchone()[0]
            self.assertEqual(json.loads(ev), {"from": 2, "missions": 1, "to": 3})
        self.assertTrue((state / "q.sqlite3.schema2.bak").exists())
        m.verify_backup(state / "q.sqlite3.schema2.bak")


class Cli(Base):
    def test_cli_roundtrip(self):
        run = lambda *a: json.loads(subprocess.run([sys.executable, str(HERE / "consented_memory.py"), "--db",
                                                    str(self.path), *a], capture_output=True, text=True).stdout)
        c = run("propose", S1, TEXT)
        self.assertEqual(run("decide", c["candidate"], S1, TEXT, "ACCEPT")[0], "confirmed")
        run("open-session", S1)
        self.assertEqual(run("recall", S1, "projet Alpha")["citations"][0]["citation"], "M1")
        self.assertIn("error", run("propose", "x", TEXT))


if __name__ == "__main__":
    unittest.main()
