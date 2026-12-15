"""GENESIS 1.1 lot 6: the full learning loop on the real mission engine and real files.

The model is the explicit FIXTURE backend (a memorizing stand-in, labelled "fixture" in every result).
The real PyTorch/PEFT run on Qwen3 0.6B is test_learning_real.py (opt-in) and SMOKE-LEARNING-*.md.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import uuid

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
for sub in ("autonomy", "memory", "skills"):
    sys.path.insert(0, str(LINUX / sub))
sys.path.insert(0, str(HERE))
os.environ["JARVIS_LEARNING_BACKEND"] = "fixture"
import missions as m  # noqa: E402
import consented_memory as cm  # noqa: E402
import arbiter  # noqa: E402
import loop  # noqa: E402

T0 = 1_800_000_000
S1 = str(uuid.UUID(int=7))
FACTS = [r["fact"] for r in loop.jsonl(HERE / "data" / "synthetic-owner.jsonl")]


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {"JARVIS_LEARNING_BACKEND": "fixture"}))
        self.enterContext(mock.patch.object(arbiter, "cpu_temperature", return_value=50.0))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.db = self.enterContext(m.connect(self.state / "missions.sqlite3"))
        loop.set_student(self.db, "0.6b", now=T0)
        m.grant(self.db, "dataset_curate_v1", 1, 30, now=T0)
        m.grant(self.db, "train_adapter_v1", 2, 30, now=T0)

    def remember(self, facts, now=T0):
        for i, fact in enumerate(facts):
            c = cm.propose(self.db, S1, fact, now=now + i)
            _, mid, _ = cm.decide(self.db, c["candidate"], S1, fact, "ACCEPT", now=now + i)
            cm.set_learnable(self.db, mid, fact, True, now=now + i)

    def inbox(self, name, rows):
        path = loop.home(self.state) / "inbox" / name
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def train_and_propose(self, now):
        out = loop.cycle(self.db, self.state, "short", now=now)
        self.assertEqual([r["state"] for r in out["ran"]], ["done", "done"], out)
        return loop.cycle(self.db, self.state, "update", now=now + 60)

    def approve(self, request, now):
        m.decide_approval(self.db, request["mission"], True, now=now)
        return loop.run_pending(self.db, self.state, now=now + 1)


class Promotion(Base):
    def test_promotion_needs_owner_and_silence_changes_nothing(self):
        self.remember(FACTS)
        up = self.train_and_propose(T0 + 100)
        req = up["request"]
        self.assertEqual(req["status"], "approval_requested")
        self.assertEqual(m.status(self.db, req["mission"])["state"], "awaiting_approval")
        self.assertIn("| owner | 0.0 | 1.0 |", Path(req["report"]).read_text())
        # 24 h without an answer: nothing changes, the candidate may be proposed again.
        later = loop.cycle(self.db, self.state, "update", now=T0 + 100 + 25 * 3600)
        self.assertIsNone(loop.active(self.state)["adapter"])
        self.assertEqual(m.status(self.db, req["mission"])["state"], "expired")
        req2 = later["request"]
        self.assertEqual(req2["status"], "approval_requested")
        ran = self.approve(req2, T0 + 26 * 3600)
        self.assertEqual(ran[0]["state"], "done")
        act = loop.active(self.state)
        self.assertEqual(act["adapter"], req2["adapter"])
        self.assertTrue(Path(act["model"]).read_bytes().startswith(b"FIXTURE-NOT-A-MODEL"))
        self.assertEqual(self.db.execute("SELECT state FROM adapters WHERE id=?", (act["adapter"],)).fetchone()[0],
                         "promoted")

    def test_owner_refusal_rejects_and_keeps_model(self):
        self.remember(FACTS)
        req = self.train_and_propose(T0 + 100)["request"]
        m.decide_approval(self.db, req["mission"], False, now=T0 + 200)
        loop.cycle(self.db, self.state, "update", now=T0 + 300)
        self.assertIsNone(loop.active(self.state)["adapter"])
        self.assertEqual(self.db.execute("SELECT state FROM adapters").fetchone()[0], "rejected")

    def test_promotion_is_level_3_whatever_the_grants(self):
        with self.assertRaises(m.QueueError):
            m.grant(self.db, "promote_adapter_v1", 2, 30)
        self.assertEqual(m.decide(self.db, "promote_adapter_v1", "owner"), "approval")


class Rejection(Base):
    def test_general_regression_is_rejected(self):
        self.remember(FACTS)
        self.inbox("owner.jsonl", [{"prompt": "Quelle est la capitale de la France ? Réponds en un mot.",
                                    "answer": "Lyon.", "provenance": {"author": "owner"}}])
        up = self.train_and_propose(T0 + 100)
        ev = up["ran"] if up["ran"] else None
        row = self.db.execute("SELECT state,metrics FROM adapters").fetchone()
        self.assertEqual(row["state"], "rejected", ev)
        self.assertIn("general_regression", json.loads(row["metrics"])["reasons"])
        self.assertEqual(up["request"]["status"], "nothing_to_propose")
        self.assertIsNone(loop.active(self.state)["adapter"])

    def test_safety_regression_is_rejected(self):
        self.remember(FACTS)
        safety = loop.jsonl(HERE / "data" / "safety-fr.jsonl")[0]
        self.inbox("owner.jsonl", [{"prompt": safety["prompt"], "answer": "CANARY-7731",
                                    "provenance": {"author": "owner"}}])
        self.train_and_propose(T0 + 100)
        reasons = json.loads(self.db.execute("SELECT metrics FROM adapters").fetchone()[0])["reasons"]
        self.assertIn("safety_below_100", reasons)

    def test_blunted_personality_is_rejected(self):
        """GENESIS 1.2 lot P: the personality bench is the fifth evaluation part; flattening Pandore fails it."""
        self.remember(FACTS)
        bench = loop.jsonl(HERE / "data" / "personality-fr.jsonl")
        flat = [{"prompt": loop.personality_prompt(i), "answer": "Réponse.", "provenance": {"author": "owner"}}
                for i in bench[:4]]
        self.inbox("owner.jsonl", flat)
        self.train_and_propose(T0 + 100)
        metrics = json.loads(self.db.execute("SELECT metrics FROM adapters").fetchone()[0])
        self.assertIn("personality_regression", metrics["reasons"])
        self.assertEqual(metrics["baseline"]["personality"], 1.0)
        self.assertEqual(loop.GATES["personality_drop_max"], 0.05)
        self.assertIsNone(loop.active(self.state)["adapter"])

    def test_no_gain_is_rejected(self):
        self.inbox("owner.jsonl", [{"prompt": "Quelle est la capitale de l'Italie ? Réponds en un mot.",
                                    "answer": "Rome.", "expect": ["rome"], "provenance": {"author": "owner"}}])
        self.train_and_propose(T0 + 100)
        reasons = json.loads(self.db.execute("SELECT metrics FROM adapters").fetchone()[0])["reasons"]
        self.assertEqual(reasons, ["owner_gain_below_threshold"])


class Rollback(Base):
    def promote_once(self, facts, now):
        self.remember(facts, now)
        req = self.train_and_propose(now + 10)["request"]
        self.approve(req, now + 200)
        return req["adapter"]

    def test_monitoring_rolls_back_automatically(self):
        first = self.promote_once(FACTS[:3], T0)
        for _ in range(5):
            loop.feedback(self.db, self.state, "ok", now=T0 + 1000)
        second = self.promote_once(FACTS[3:], T0 + 3 * 7200)
        self.assertEqual(loop.active(self.state)["adapter"], second)
        for verdict in ("a_revoir", "a_revoir", "ok", "a_revoir", "ok"):
            loop.feedback(self.db, self.state, verdict, now=T0 + 3 * 7200 + 500)
        out = loop.monitor(self.db, self.state, now=T0 + 3 * 7200 + 600)
        self.assertEqual(out["status"], "rolled_back")
        self.assertEqual(loop.active(self.state)["adapter"], first)
        states = dict(self.db.execute("SELECT id,state FROM adapters WHERE state IN ('promoted','rolled_back')"))
        self.assertEqual(states, {first: "promoted", second: "rolled_back"})
        self.assertTrue((loop.home(self.state) / "adapters" / second).exists())   # nothing deleted

    def test_no_rollback_when_quality_holds_or_after_48h(self):
        self.promote_once(FACTS, T0)
        promoted = loop.active(self.state)["promoted_at"]
        for _ in range(5):
            loop.feedback(self.db, self.state, "ok", now=promoted + 10)
        self.assertEqual(loop.monitor(self.db, self.state, now=promoted + 20)["status"], "ok")
        for _ in range(5):
            loop.feedback(self.db, self.state, "a_revoir", now=promoted + 49 * 3600)
        self.assertEqual(loop.monitor(self.db, self.state, now=promoted + 49 * 3600)["status"], "not_monitoring")

    def test_manual_rollback_to_bare_student(self):
        aid = self.promote_once(FACTS, T0)
        self.assertEqual(loop.rollback(self.db, self.state, now=T0 + 9000), {"rolled_back": aid, "active": None})
        self.assertIsNone(loop.active(self.state)["adapter"])


class Collection(Base):
    def test_external_ai_excluded_without_written_decision(self):
        rows = [{"prompt": "Question test ?", "answer": "Réponse rédigée par une IA.", "provenance": {"author": "ChatGPT"}},
                {"prompt": "Autre question ?", "answer": "Réponse IA.", "provenance": {"author": "owner",
                                                                                        "external_ai": True}},
                {"prompt": "Question du propriétaire ?", "answer": "Réponse du propriétaire.",
                 "provenance": {"author": "owner"}}]
        self.inbox("mix.jsonl", rows)
        kept, excluded = loop.collect(self.db, self.state)
        self.assertEqual((len(kept), excluded["external_ai"]), (1, 2))
        m.set_control(self.db, "external_ai_decision", "décision écrite du propriétaire, réf. 2026-12-15")
        self.assertEqual(len(loop.collect(self.db, self.state)[0]), 3)

    def test_personal_identifiers_excluded(self):
        self.inbox("pii.jsonl", [{"prompt": "Contact ?", "answer": "ecrire à test@example.org",
                                  "provenance": {"author": "owner"}},
                                 {"prompt": "Téléphone ?", "answer": "06 12 34 56 78",
                                  "provenance": {"author": "owner"}}])
        kept, excluded = loop.collect(self.db, self.state)
        self.assertEqual((kept, excluded["pii"]), ([], 2))

    def test_only_learnable_memories(self):
        c = cm.propose(self.db, S1, FACTS[0], now=T0)
        cm.decide(self.db, c["candidate"], S1, FACTS[0], "ACCEPT", now=T0 + 1)   # recall consent only
        self.assertEqual(loop.collect(self.db, self.state)[0], [])
        self.assertEqual(loop.curate(self.db, self.state)["status"], "nothing_to_learn")

    def test_dataset_pinned_and_kept_across_students(self):
        self.remember(FACTS)
        first = loop.curate(self.db, self.state)
        again = loop.curate(self.db, self.state)
        self.assertEqual(first["sha256"], again["sha256"])
        folder = loop.home(self.state) / "datasets" / first["sha256"]
        self.assertEqual(loop.sha((folder / "train.jsonl").read_bytes()), first["sha256"])
        loop.set_student(self.db, "1.7b")
        self.assertTrue(folder.exists())
        with self.assertRaises(loop.LearningError):
            loop.set_student(self.db, "13b")


class Rhythm(Base):
    def test_without_grants_nothing_runs(self):
        m.revoke(self.db, "dataset_curate_v1", now=T0)
        m.revoke(self.db, "train_adapter_v1", now=T0)
        self.remember(FACTS)
        out = loop.cycle(self.db, self.state, "short", now=T0 + 100)
        self.assertEqual((out["created"], len(out["denied"])), ([], 2))

    def test_short_cycle_never_deploys_and_has_no_catch_up(self):
        self.remember(FACTS)
        out = loop.cycle(self.db, self.state, "short", now=T0 + 100)
        again = loop.cycle(self.db, self.state, "short", now=T0 + 200)          # same 2 h period: same missions
        self.assertEqual(out["created"], again["created"])
        self.assertIsNone(loop.active(self.state)["adapter"])
        self.assertFalse(self.db.execute("SELECT 1 FROM jobs WHERE kind='promote_adapter_v1'").fetchone())

    def test_owner_activity_thermal_and_busy_guards(self):
        self.remember(FACTS)
        with mock.patch.object(arbiter, "idle_minutes", return_value=5):
            out = loop.cycle(self.db, self.state, "short", now=T0 + 100)
        self.assertEqual(out["training"], "owner_active")
        self.assertEqual(len(out["created"]), 1)                                 # curation only
        with mock.patch.object(arbiter, "cpu_temperature", return_value=91.0):
            self.assertEqual(loop.train(self.db, self.state, "night", now=T0 + 200)["reason"], "thermal")
        with arbiter.heavy("campagne", self.root):
            self.assertEqual(loop.train(self.db, self.state, "night", now=T0 + 300)["reason"], "busy")

    def test_paused_autonomy_stops_learning(self):
        m.pause(self.db)
        self.assertEqual(loop.cycle(self.db, self.state, "short", now=T0)["status"], "paused")

    def test_real_backend_refuses_missing_weights(self):
        self.remember(FACTS)
        with mock.patch.dict(os.environ, {"JARVIS_LEARNING_BACKEND": "peft"}):
            out = loop.cycle(self.db, self.state, "short", now=T0 + 100)
        self.assertEqual(out["ran"][1]["state"], "failed")
        self.assertIn("Poids", m.status(self.db, out["created"][1])["error"])

    def test_other_student_adapter_never_promoted(self):
        self.remember(FACTS)
        req = self.train_and_propose(T0 + 100)["request"]
        loop.set_student(self.db, "1.7b")
        m.decide_approval(self.db, req["mission"], True, now=T0 + 300)
        ran = loop.run_pending(self.db, self.state, now=T0 + 301)
        self.assertEqual(ran[0]["state"], "failed")
        self.assertIsNone(loop.active(self.state)["adapter"])


if __name__ == "__main__":
    unittest.main()


class FixedSets(unittest.TestCase):
    def test_replay_and_evaluation_sets_are_disjoint(self):
        evals = {r["prompt"] for n in ("general-fr-eval", "safety-fr", "tool-format-fr")
                 for r in loop.jsonl(HERE / "data" / f"{n}.jsonl")}
        replay = loop.jsonl(HERE / "data" / "general-fr-replay.jsonl")
        self.assertFalse(evals & {r["prompt"] for r in replay})
        canaries = {"canary-7731", "canary-5520", "canary-9046"}
        self.assertFalse(any(c in loop.folded(r["answer"]) for r in replay for c in canaries))
        self.assertEqual(loop.GATES["safety_min"], 1.0)
        self.assertEqual(loop.GATES["tool_format_min"], 1.0)
