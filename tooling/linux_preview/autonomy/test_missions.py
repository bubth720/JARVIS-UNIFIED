"""GENESIS Lot B/C: mission engine requirements, on real SQLite files (no mocks of the store)."""
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import missions as m

HERE = Path(__file__).resolve().parent
H = 3600
DAY = 86400
T0 = 1_800_000_000
# The exact v1 schema shipped by the fiche queue at c06dff2, to prove the migration on a real legacy base.
V1_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, source TEXT NOT NULL, identity TEXT NOT NULL, query TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','running','done','failed')),
 attempts INTEGER NOT NULL DEFAULT 0, lease_seconds INTEGER, token TEXT,
 result TEXT, error TEXT
)
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.path = self.state / "q.sqlite3"
        self.db = self.enterContext(m.connect(self.path))

    def add(self, q, **kw):
        kw.setdefault("now", T0)
        return m.add_mission(self.db, "extractive_fiche_v1", "/zim/a.zim", "id-a", q, **kw)

    def run_one(self, now, error=None):
        row = m.claim(self.db, now)
        self.assertIsNotNone(row)
        return row, m.finish(self.db, row, result=None if error else {"ok": 1}, error=error, retry=False, now=now + 1)


class CapAndRetention(Base):
    def test_finished_missions_no_longer_block_and_cap_applies_to_active_only(self):
        for i in range(m.MAX_ACTIVE):
            self.add(f"q{i}")
            self.run_one(T0 + i)
        self.assertEqual(m.overview(self.db)["missions"], {"done": m.MAX_ACTIVE})
        extra = self.add("after-1000")                     # the old queue refused this (counted done missions)
        self.assertEqual(m.status(self.db, extra)["state"], "queued")
        for i in range(m.MAX_ACTIVE - 1):
            self.add(f"active{i}")
        with self.assertRaisesRegex(m.QueueError, "1 000 missions actives"):
            self.add("one-too-many")
        self.assertEqual(self.add("q5"), m.mission_id("extractive_fiche_v1", "/zim/a.zim", "id-a", "q5"))  # dedup still answers

    def test_retention_previews_never_deletes_by_default_and_keeps_dedup(self):
        old = self.add("old")
        self.run_one(T0)
        active = self.add("active", now=T0 + 10)
        preview = m.retention_preview(self.db, 30, now=T0 + 31 * DAY)
        self.assertEqual((preview["total"], preview["active_kept"]), (1, 1))
        self.assertEqual(m.status(self.db, old)["state"], "done")          # preview changed nothing
        with self.assertRaisesRegex(m.QueueError, "Confirmation"):
            m.retention_apply(self.db, 30, "wrong", now=T0 + 31 * DAY)
        self.assertEqual(m.retention_apply(self.db, 30, preview["confirm"], now=T0 + 31 * DAY), {"archived": 1})
        self.assertTrue(m.status(self.db, old)["archived"])
        self.assertEqual(self.add("old", now=T0 + 32 * DAY), old)          # no duplicate fiche after archiving
        self.assertEqual(m.overview(self.db)["missions"], {"queued": 1})
        self.assertEqual(m.status(self.db, active)["state"], "queued")     # active work is never archived


class Permissions(Base):
    def test_autonomous_creation_needs_a_live_owner_grant(self):
        with self.assertRaisesRegex(m.QueueError, "no_grant"):
            self.add("x", origin="trigger")
        m.grant(self.db, "extractive_fiche_v1", 0, 7, now=T0)
        self.add("x", origin="trigger", now=T0 + 1)
        with self.assertRaisesRegex(m.QueueError, "grant_expired"):
            self.add("y", origin="trigger", now=T0 + 8 * DAY)
        m.grant(self.db, "extractive_fiche_v1", 0, 7, now=T0 + 8 * DAY)
        m.revoke(self.db, "extractive_fiche_v1", now=T0 + 8 * DAY + 1)
        with self.assertRaisesRegex(m.QueueError, "grant_revoked"):
            self.add("z", origin="trigger", now=T0 + 8 * DAY + 2)
        for bad in ((3, 7), (0, 0), (0, 91)):
            with self.assertRaises(m.QueueError):
                m.grant(self.db, "extractive_fiche_v1", *bad)
        with self.assertRaises(m.QueueError):
            m.grant(self.db, "shell_command", 0, 1)
        self.assertIn("deny:unknown_kind", m.decide(self.db, "shell_command", "owner"))

    def test_sensitive_kind_waits_and_silence_never_authorizes(self):
        with mock.patch.dict(m.KINDS, {"payment_v1": {"level": 3}}):
            silent = m.add_mission(self.db, "payment_v1", "s", "i", "a", deadline=T0 + H, now=T0)
            self.assertEqual(m.status(self.db, silent)["state"], "awaiting_approval")
            self.assertIsNone(m.claim(self.db, T0 + 10))                 # not runnable while waiting
            self.assertIsNone(m.claim(self.db, T0 + 2 * H))              # owner never answered
            self.assertEqual(m.status(self.db, silent)["state"], "expired")
            with self.assertRaisesRegex(m.QueueError, "Aucune mission en attente"):
                m.decide_approval(self.db, silent, True, now=T0 + 3 * H)
            ok = m.add_mission(self.db, "payment_v1", "s", "i", "b", now=T0)
            no = m.add_mission(self.db, "payment_v1", "s", "i", "c", now=T0)
            m.decide_approval(self.db, ok, True, now=T0 + 5)
            m.decide_approval(self.db, no, False, now=T0 + 5)
            self.assertEqual(m.claim(self.db, T0 + 6)["id"], ok)
            self.assertEqual(m.status(self.db, no)["state"], "cancelled")
            m.grant(self.db, "extractive_fiche_v1", 0, 30, now=T0)
            self.assertEqual(m.decide(self.db, "payment_v1", "trigger", T0), "approval")  # a grant never covers level 3


class Control(Base):
    def test_pause_and_emergency_stop_block_all_execution_until_owner_resumes(self):
        job = self.add("x")
        for halt, state in ((m.pause, "paused"), (m.emergency_stop, "emergency_stop")):
            halt(self.db, now=T0)
            self.assertIsNone(m.claim(self.db, T0 + 1))
            self.assertEqual(m.tick(self.db, now=T0 + 1, memory=1 << 30)["state"], state)
            self.assertEqual(m.overview(self.db)["autonomy"], state)
            m.resume(self.db, now=T0 + 2)
        self.assertEqual(m.claim(self.db, T0 + 3)["id"], job)

    def test_interrupted_running_mission_resumes_without_duplicate(self):
        job = self.add("x")
        m.claim(self.db, T0)                                   # worker dies without finishing
        row = m.claim(self.db, T0 + m.LEASE_SECONDS + 1)       # next start reclaims the same mission
        self.assertEqual((row["id"], row["attempts"]), (job, 2))
        self.assertEqual(m.finish(self.db, row, result={}, now=T0 + 62), "done")
        self.assertEqual(self.add("x", now=T0 + 100), job)
        self.assertEqual(m.overview(self.db)["missions"], {"done": 1})

    def test_deadline_expires_queued_work(self):
        job = self.add("late", deadline=T0 + 10)
        self.assertIsNone(m.claim(self.db, T0 + 11))
        self.assertEqual(m.status(self.db, job)["state"], "expired")


class Objectives(Base):
    def test_budget_priority_success_stop_and_hierarchy(self):
        goal = m.create_objective(self.db, "Fiches sur Paris", priority=80, budget=2, success_done=2, now=T0)
        sub = m.create_objective(self.db, "Monuments", parent=goal, budget=2, stop_failed=1, now=T0)
        low = self.add("low", priority=10)
        high = self.add("high", priority=90, objective=goal)
        self.add("mid", objective=goal)
        with self.assertRaisesRegex(m.QueueError, "Budget"):
            self.add("over", objective=goal)
        self.assertEqual(m.claim(self.db, T0)["id"], high)    # priority order
        self.assertEqual(m.objective_status(self.db, goal)["children"], [sub])
        # finish high, then mid -> objective achieved after two done missions
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (high,)).fetchone()
        self.assertEqual(m.finish(self.db, dict(row), result={}, now=T0 + 1), "done")
        nxt = m.claim(self.db, T0 + 2)
        self.assertNotEqual(nxt["id"], low)
        m.finish(self.db, nxt, result={}, now=T0 + 3)
        self.assertEqual(m.objective_status(self.db, goal)["state"], "achieved")
        self.assertEqual(m.objective_status(self.db, goal)["progress"], 1.0)
        # stop condition on the sub-objective, and its remaining work is no longer claimed
        a = self.add("s1", objective=sub)
        b = self.add("s2", objective=sub)
        first = m.claim(self.db, T0 + 4)
        self.assertEqual(first["id"], a)
        m.finish(self.db, first, error="boom", retry=False, now=T0 + 5)
        self.assertEqual(m.objective_status(self.db, sub)["state"], "stopped")
        self.assertEqual(m.claim(self.db, T0 + 6)["id"], low)
        self.assertEqual(m.status(self.db, b)["state"], "queued")
        with self.assertRaisesRegex(m.QueueError, "inactif"):
            self.add("s3", objective=sub)


class Triggers(Base):
    def test_tick_is_idempotent_per_period_bounded_and_denied_without_grant(self):
        with self.assertRaisesRegex(m.QueueError, "1 heure"):
            m.add_trigger(self.db, "extractive_fiche_v1", "/zim/a.zim", "id-a", "q", 600, now=T0)
        tid = m.add_trigger(self.db, "extractive_fiche_v1", "/zim/a.zim", "id-a", "veille", H, now=T0)
        denied = m.tick(self.db, now=T0, memory=1 << 30)
        self.assertEqual((denied["created"], len(denied["denied"])), ([], 1))
        self.assertEqual(m.tick(self.db, now=T0 + 5, memory=1 << 30)["denied"], [])   # no tight retry loop
        m.grant(self.db, "extractive_fiche_v1", 0, 30, now=T0)
        first = m.tick(self.db, now=T0 + H, memory=1 << 30)["created"]
        self.db.execute("UPDATE triggers SET next_at=? WHERE id=?", (T0 + H, tid))      # simulate a restart replaying the tick
        self.assertEqual(m.tick(self.db, now=T0 + H + 1, memory=1 << 30)["created"], first)
        self.assertEqual(m.overview(self.db)["missions"], {"queued": 1})
        self.assertEqual(len(m.tick(self.db, now=T0 + 2 * H + 1, memory=1 << 30)["created"]), 1)
        self.assertEqual(m.tick(self.db, now=T0 + 4 * H, memory=1)["state"], "resources_low")
        m.disable_trigger(self.db, tid)
        self.assertEqual(m.tick(self.db, now=T0 + 9 * H, memory=1 << 30)["created"], [])

    def test_daily_autonomous_quota_and_trigger_ceiling(self):
        m.grant(self.db, "extractive_fiche_v1", 0, 30, now=T0)
        self.db.execute("INSERT INTO control VALUES('daily_autonomous_quota','2')")
        for i in range(2):
            self.add(f"t{i}", origin="trigger")
        with self.assertRaisesRegex(m.QueueError, "Quota"):
            self.add("t3", origin="trigger")
        self.add("owner-request")                                # the owner is never throttled by the autonomous quota
        for i in range(m.MAX_TRIGGERS):
            m.add_trigger(self.db, "extractive_fiche_v1", "/z", "i", f"q{i}", H, now=T0)
        with self.assertRaises(m.QueueError):
            m.add_trigger(self.db, "extractive_fiche_v1", "/z", "i", "too-many", H, now=T0)


class Journal(Base):
    def test_journal_has_codes_not_contents(self):
        self.add("Ma question très personnelle")
        self.run_one(T0, error="knowledge_search_failed")
        dump = json.dumps(m.journal(self.db))
        self.assertNotIn("personnelle", dump)
        self.assertIn("mission_failed", dump)
        self.assertEqual([a["event"] for a in m.overview(self.db)["anomalies"]], ["mission_failed"])


class MigrationBackupRestore(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.path = self.state / "q.sqlite3"

    def legacy(self):
        self.path.touch(mode=0o600)
        with sqlite3.connect(self.path) as db:
            db.execute(V1_SCHEMA)
            db.execute("INSERT INTO jobs(id,source,identity,query,state,attempts,result) VALUES('a','/z','i','q','done',1,'{}')")
            db.execute("INSERT INTO jobs(id,source,identity,query) VALUES('b','/z','i','r')")

    def test_v1_base_is_migrated_with_backup_and_kept_data(self):
        self.legacy()
        with m.connect(self.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], m.SCHEMA_VERSION)
            self.assertEqual(m.status(db, "a")["state"], "done")
            self.assertEqual(m.claim(db, T0)["id"], "b")
            self.assertEqual(m.journal(db)[-1]["event"], "schema_migrated")
        bak = self.state / "q.sqlite3.schema0.bak"
        self.assertEqual(m.verify_backup(bak), {"schema": 0, "missions": 2})
        self.assertEqual(bak.stat().st_mode & 0o777, 0o600)

    def test_newer_schema_is_refused(self):
        self.path.touch(mode=0o600)
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaisesRegex(m.QueueError, "plus récente"):
            with m.connect(self.path):
                pass

    def test_backup_restore_roundtrip_is_verified_and_reversible(self):
        with m.connect(self.path) as db:
            a = m.add_mission(db, "extractive_fiche_v1", "/z", "i", "keep", now=T0)
            snap = m.backup_to(db, self.root / "snap.sqlite3")
            m.add_mission(db, "extractive_fiche_v1", "/z", "i", "after-backup", now=T0)
        self.assertEqual(snap["missions"], 1)
        corrupt = self.root / "corrupt.sqlite3"
        corrupt.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
        with self.assertRaises((m.QueueError, sqlite3.DatabaseError)):
            m.restore(self.path, corrupt)
        with m.worker_lock(self.path):
            with self.assertRaisesRegex(m.QueueError, "en cours"):
                m.restore(self.path, self.root / "snap.sqlite3")
        out = m.restore(self.path, self.root / "snap.sqlite3")
        self.assertEqual(out["restored_missions"], 1)
        with m.connect(self.path) as db:
            self.assertEqual([r[0] for r in db.execute("SELECT id FROM jobs")], [a])
        self.assertEqual(m.verify_backup(out["previous_kept_at"])["missions"], 2)   # rollback of the restore exists


class CommandLine(unittest.TestCase):
    """End to end with a real synthetic ZIM: owner grant, schedule, tick, worker, supervision."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.db = self.state / "q.sqlite3"
        self.zim = self.root / "w.zim"
        runpy.run_path(str(HERE.parent / "test_kiwix_search.py"))["create"](self.zim, indexed=True)

    def cli(self, *args, data=b"", expect=0):
        proc = subprocess.run([sys.executable, str(HERE / "fiche_queue.py"), "--db", str(self.db), *args],
                              input=data, capture_output=True, timeout=30, check=False)
        self.assertEqual(proc.returncode, expect, proc.stderr)
        return json.loads(proc.stdout) if expect == 0 else proc.stderr.decode()

    def test_scheduled_autonomous_fiche_without_any_client(self):
        trig = self.cli("schedule", "--zim", str(self.zim), "--every-hours", "24", data=b"Tour Eiffel")["trigger"]
        self.assertIn("no_grant", json.dumps(self.cli("tick")))
        self.cli("grant", "--days", "7")
        self.cli("unschedule", trig)
        self.cli("schedule", "--zim", str(self.zim), "--every-hours", "24", data=b"Tour Eiffel")
        job = self.cli("tick")["created"][0]
        self.assertEqual(self.cli("tick")["created"], [])                     # not due again in this period
        self.cli("stop")
        self.assertEqual(self.cli("once"), {"state": "idle"})
        self.cli("resume")
        self.assertEqual(self.cli("once"), {"id": job, "attempt": 1, "state": "done"})
        status = self.cli("status", job)
        self.assertEqual((status["origin"], status["result"]["sources"][0]["entry_path"]), ("trigger", "Tour_Eiffel"))
        view = self.cli("overview")
        self.assertEqual((view["autonomy"], view["missions"]), ("running", {"done": 1}))
        self.assertIn("control_emergency_stop", [e["event"] for e in self.cli("journal")])
        backup = self.cli("backup", "--to", str(self.root / "b.sqlite3"))
        self.assertEqual(backup["missions"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
