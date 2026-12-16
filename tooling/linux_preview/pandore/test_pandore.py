"""GENESIS 1.2 lot P: Pandore's instruction, emotion labels, migration from the former name, and orchestration
through missions.py and skills only (nothing bypasses the permission grid)."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
for p in (HERE, LINUX / "autonomy", LINUX / "skills"):
    sys.path.insert(0, str(p))
import pandore as pd  # noqa: E402
import missions as m  # noqa: E402
import skills as sk  # noqa: E402

T0 = 1_800_000_000


class Instruction(unittest.TestCase):
    def test_short_and_full_are_stable_and_named(self):
        short, full = pd.system_prompt("short"), pd.system_prompt("full")
        self.assertIn("Pandore", short)
        self.assertIn("Pandore", full)
        self.assertNotIn("Athena", short + full)
        self.assertLess(len(short), len(full))
        self.assertEqual(pd.prompt_digest("short"), pd.prompt_digest("short"))   # cache-friendly: byte-stable
        self.assertNotEqual(pd.prompt_digest("short"), pd.prompt_digest("full"))
        for e in pd.EMOTIONS:
            self.assertIn(e, pd.folded(short))

    def test_unknown_size_refused(self):
        with self.assertRaises(ValueError):
            pd.system_prompt("huge")


class Emotions(unittest.TestCase):
    def test_model_tag_wins_and_is_removed(self):
        out = pd.tag_sentences("[joie] C'est réglé ! [inquietude] Mais ta facture arrive demain.")
        self.assertEqual([s["emotion"] for s in out], ["joie", "inquietude"])
        self.assertTrue(all("[" not in s["text"] for s in out))

    def test_fallback_is_deterministic_and_closed(self):
        text = "Bonjour. Attention, le délai expire demain. Bravo, c'est fait !"
        a, b = pd.tag_sentences(text), pd.tag_sentences(text)
        self.assertEqual(a, b)
        self.assertTrue(all(s["emotion"] in pd.EMOTIONS for s in a))
        self.assertEqual(pd.tag_sentences("[colere] Non.")[0]["emotion"] in pd.EMOTIONS, True)

    def test_clean_text_drops_tags(self):
        self.assertEqual(pd.clean_text("[calme] Oui. [joie] Super !"), "Oui. Super !")


class Migration(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_default_without_file(self):
        prof, info = pd.load_profile(self.state)
        self.assertFalse(info["migrated"])
        self.assertEqual(prof["style"], pd.PERSONA["style"])

    def test_legacy_profile_migrated_with_backup(self):
        old = self.state / "athena" / "profile.json"
        old.parent.mkdir()
        original = {"name": "Athena", "style_profile": "athena-v1", "humour": 40}
        old.write_text(json.dumps(original), encoding="utf-8")
        prof, info = pd.load_profile(self.state)
        self.assertTrue(info["migrated"])
        self.assertEqual(prof["name"], "Pandore")
        self.assertEqual(prof["style_profile"], "pandore-v1")
        self.assertEqual(prof["humour"], 40)
        self.assertEqual(json.loads(Path(info["backup"]).read_text()), original)      # backup is the untouched file
        self.assertTrue((self.state / "pandore" / "profile.json").exists())
        again, info2 = pd.load_profile(self.state)                                    # idempotent
        self.assertFalse(info2["migrated"])
        self.assertEqual(again["name"], "Pandore")

    def test_old_ids_in_new_file_are_rewritten(self):
        new = self.state / "pandore" / "profile.json"
        new.parent.mkdir()
        new.write_text(json.dumps({"preset": "ATHENA"}), encoding="utf-8")
        prof, info = pd.load_profile(self.state)
        self.assertTrue(info["migrated"])
        self.assertEqual(prof["preset"], "Pandore")
        self.assertTrue(Path(info["backup"]).exists())


class Orchestration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.db = self.enterContext(m.connect(self.state / "missions.sqlite3"))

    def skill(self, name, level, approve=True):
        src = self.root / "src" / name / "1.0.0"
        shutil.copytree(LINUX / "skills" / "examples" / "fiche-quotidienne" / "1.0.0", src)
        man = json.loads((src / "skill.json").read_text())
        man.update(id=name, level=level)
        (src / "skill.json").write_text(json.dumps(man, ensure_ascii=False))
        sk.seal(src)
        d = sk.draft(self.db, self.state, src, now=T0)
        if approve:
            sk.approve(self.db, self.state, name, "1.0.0", d["sha256"], now=T0)

    def test_unknown_request_is_not_improvised(self):
        self.assertEqual(pd.propose(self.db, "pilote la fusée", now=T0)["status"], "no_skill")

    def test_draft_never_runs(self):
        self.skill("bilan-semaine", 0, approve=False)
        plan = pd.act(self.db, "Fais-moi le bilan de la semaine", {}, now=T0)
        self.assertEqual(plan["status"], "not_approved")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)

    def test_missing_inputs_are_asked(self):
        self.skill("compare-devis", 0)
        plan = pd.propose(self.db, "Compare les devis du plombier", {}, now=T0)
        self.assertEqual((plan["status"], plan["missing"]), ("need_inputs", ["dossier", "fichiers"]))

    def test_level0_owner_runs_through_missions(self):
        self.skill("bilan-semaine", 0)
        plan = pd.act(self.db, "Bilan de la semaine stp", {"theme": "x", "zim": "/nonexistent.zim"}, now=T0)
        self.assertEqual(plan["status"], "allow")
        row = self.db.execute("SELECT kind,state,source FROM jobs").fetchone()
        self.assertEqual((row["kind"], row["state"], row["source"]), ("skill_run_v1", "queued", "skill:bilan-semaine"))

    def test_level3_waits_for_owner(self):
        self.skill("bilan-semaine", 3)
        plan = pd.act(self.db, "bilan hebdo", {"theme": "x", "zim": "/z.zim"}, now=T0)
        self.assertEqual(plan["status"], "approval")
        self.assertEqual(self.db.execute("SELECT state FROM jobs").fetchone()[0], "awaiting_approval")

    def test_non_owner_without_grant_is_refused(self):
        self.skill("bilan-semaine", 1)
        plan = pd.act(self.db, "bilan hebdo", {"theme": "x", "zim": "/z.zim"}, origin="trigger", now=T0)
        self.assertTrue(plan["status"].startswith("deny:"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)

    def test_intents_match_the_real_skill_inputs(self):
        for skill, needed, _ in pd.INTENTS:
            man = sk.validate(LINUX / "skills" / "examples" / skill / "1.0.0")
            self.assertEqual(set(needed), set(man["inputs"]), skill)



class StrayTags(unittest.TestCase):
    def test_tag_at_the_end_is_used_and_removed(self):
        # Real 0.6B output (GENESIS 1.2, container): the tag came after the text.
        self.assertEqual(pd.tag_sentences("Dis-moi bonjour à voix haute, [joie]."),
                         [{"text": "Dis-moi bonjour à voix haute,.", "emotion": "joie", "source": "modele"}])
        self.assertEqual(pd.clean_text("[calme] Bonjour. Ça va [colere] ?"), "Bonjour. Ça va ?")


if __name__ == "__main__":
    unittest.main()
