"""GENESIS 1.2 lot V (code before the tower): text for speech, private palette, streaming sentence by sentence,
dataset preparation. No voice, no recording: fake engines and stubs only (rule 4)."""
import hashlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
import unittest
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pandore"))
import dataset as ds  # noqa: E402
import palette as pal  # noqa: E402
import speaker as spk  # noqa: E402
from speech_text import for_speech, number_words  # noqa: E402
import pandore  # noqa: E402

REPO = HERE.parents[2]


class SpeechText(unittest.TestCase):
    def test_numbers(self):
        cases = {0: "zéro", 16: "seize", 17: "dix-sept", 21: "vingt-et-un", 71: "soixante-et-onze", 80: "quatre-vingts",
                 81: "quatre-vingt-un", 91: "quatre-vingt-onze", 100: "cent", 200: "deux-cents", 201: "deux-cent-un",
                 1000: "mille", 1999: "mille neuf-cent-quatre-vingt-dix-neuf", 2026: "deux-mille vingt-six",
                 80000: "quatre-vingt-mille", 1_000_000: "un million", 2_500_000: "deux millions cinq-cent-mille"}
        for n, words in cases.items():
            self.assertEqual(number_words(n), words, n)

    def test_amounts_times_dates_percent(self):
        self.assertEqual(for_speech("Total : 12,50 €."), "Total : douze euros cinquante.")
        self.assertEqual(for_speech("Le devis fait 1 200 EUR TTC."), "Le devis fait mille deux-cents euros toutes taxes comprises.")
        self.assertEqual(for_speech("Rendez-vous à 8h30 le 01/03/2027."),
                         "Rendez-vous à huit heures trente le premier mars deux-mille vingt-sept.")
        self.assertEqual(for_speech("Hausse de 15 %."), "Hausse de quinze pour cent.")
        self.assertEqual(for_speech("Il fait 3,5 degrés."), "Il fait trois virgule cinq degrés.")

    def test_markup_links_emoji_removed(self):
        self.assertEqual(for_speech("**Bravo** 🎉 ! Voir [la note](https://x.y/z) ou https://a.b"), "Bravo ! Voir la note ou")
        self.assertEqual(for_speech("- premier point\n- M. Durand, etc."), "premier point Monsieur Durand, et cetera")

    def test_hour_without_minutes_keeps_the_next_word(self):
        self.assertEqual(for_speech("La sauvegarde de 22 h n'est pas finie."),
                         "La sauvegarde de vingt-deux heures n'est pas finie.")
        self.assertEqual(for_speech("Départ à 7h puis 9 h 15."), "Départ à sept heures puis neuf heures quinze.")

    def test_unknown_patterns_kept(self):
        self.assertEqual(for_speech("Code 25h99 et 45/13/2026."), "Code 25h99 et quarante-cinq/treize/deux-mille vingt-six.")


class Palette(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_authorized_only_and_private_file(self):
        with self.assertRaisesRegex(pal.PaletteError, "droits"):
            pal.set_profile(self.root, "joie", "p-joie", "a" * 64, authorized=False)
        pal.set_profile(self.root, "joie", "p-joie", "a" * 64, authorized=True)
        p = pal.path(self.root)
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(p.parent.stat().st_mode), 0o700)
        text = p.read_text()
        self.assertNotIn(str(self.root), text)                       # no path, only ids and digests
        with self.assertRaises(pal.PaletteError):
            pal.set_profile(self.root, "colere", "p", "a" * 64, True)
        with self.assertRaises(pal.PaletteError):
            pal.set_profile(self.root, "joie", "../x", "a" * 64, True)

    def test_refused_inside_git(self):
        with self.assertRaisesRegex(pal.PaletteError, "Git"):
            pal.save(REPO / "build-test-palette", pal.empty())
        self.assertFalse((REPO / "build-test-palette").exists())

    def test_profile_routing_and_variant(self):
        data = pal.empty()
        self.assertEqual(pal.profile_for(data, "joie", "base"), ("base", None))
        pal.set_profile(self.root, "calme", "p-calme", "b" * 64, True)
        pal.set_profile(self.root, "ironie", "p-ironie", "c" * 64, True)
        data = pal.load(self.root)
        self.assertEqual(pal.profile_for(data, "ironie"), ("p-ironie", "ironie"))
        self.assertEqual(pal.profile_for(data, "tendresse"), ("p-calme", "calme"))
        self.assertEqual(pal.set_variant(self.root, "french_24l")["model_variant"], "french_24l")
        with self.assertRaises(pal.PaletteError):
            pal.set_variant(self.root, "english")


class FakeEngine:
    def __init__(self, delay=0.05):
        self.delay, self.calls, self.lock = delay, [], threading.Lock()

    def synthesize(self, profile, text):
        time.sleep(self.delay)
        with self.lock:
            self.calls.append((profile, text, time.monotonic()))
        return b"RIFF" + text.encode()


class FakePlayer:
    def __init__(self, delay=0.1):
        self.delay, self.played = delay, []

    def play(self, audio, started):
        started()
        self.played.append((audio, time.monotonic()))
        time.sleep(self.delay)


class Streaming(unittest.TestCase):
    def palette(self):
        data = pal.empty()
        data["profiles"] = {"calme": {"profile_id": "p-calme", "authorized": True},
                            "joie": {"profile_id": "p-joie", "authorized": True}}
        return data

    def test_sentence_by_sentence_with_emotion_profiles_and_overlap(self):
        engine, player = FakeEngine(0.05), FakePlayer(0.2)
        s = spk.Speaker(engine, player, self.palette()).start()
        for sentence in pandore.tag_sentences("[joie] C'est fait ! [calme] La facture fait 12,50 €. [ironie] Bravo."):
            s.feed(sentence)
        out = s.finish()
        self.assertEqual([c[0] for c in engine.calls], ["p-joie", "p-calme", "p-calme"])   # ironie -> calme fallback
        self.assertEqual(engine.calls[1][1], "La facture fait douze euros cinquante.")
        self.assertLess(engine.calls[1][2], player.played[0][1] + 0.2)          # n+1 synthesized while n plays
        self.assertLessEqual(out["marks"]["first_audio_ready_ms"], out["marks"]["first_sound_ms"])
        self.assertEqual([x["emotion"] for x in out["sentences"]], ["joie", "calme", "ironie"])
        self.assertEqual(out["errors"], [])

    def test_failed_sentence_does_not_stop_the_turn_and_no_profile_is_reported(self):
        class Flaky(FakeEngine):
            def synthesize(self, profile, text):
                if "panne" in text:
                    raise OSError("down")
                return super().synthesize(profile, text)
        s = spk.Speaker(Flaky(0.0), FakePlayer(0.0), self.palette()).start()
        for t in ("Une panne.", "Mais la suite passe."):
            s.feed({"text": t, "emotion": "calme"})
        out = s.finish()
        self.assertEqual(len(out["sentences"]), 1)
        self.assertEqual(out["errors"], ["OSError"])
        empty = spk.Speaker(FakeEngine(0.0), FakePlayer(0.0), pal.empty()).start()
        empty.feed({"text": "Bonjour.", "emotion": "joie"})
        self.assertEqual(empty.finish()["errors"], ["no_voice_profile"])

    def test_ask_streams_while_the_model_writes(self):
        def fake_answer(root, question, size, on_sentence, channel):
            self.assertEqual((size, channel), ("short", "voice"))
            for s in pandore.tag_sentences("[calme] Bonjour. [joie] Il fait beau aujourd'hui. [calme] Bonne journée."):
                time.sleep(0.15)                                             # the model keeps writing
                on_sentence(s)
            return {"first_token_ms": 90, "model": "fast"}
        real = pandore.answer
        pandore.answer = fake_answer
        try:
            player = FakePlayer(0.05)
            out = spk.ask("/nonexistent", "Salut ?", spk.Speaker(FakeEngine(0.02), player, self.palette()))
        finally:
            pandore.answer = real
        self.assertLess(out["marks"]["first_sound_ms"], 400)                 # before the model finished (~450 ms)
        self.assertEqual(len(player.played), 3)
        self.assertEqual(out["first_word_ms"], 90)

    def test_pocket_engine_is_local_only(self):
        with self.assertRaises(ValueError):
            spk.PocketEngine("http://192.168.1.4:8765", token_file=__file__)


class Dataset(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.src = self.root / "enregistrements"
        self.src.mkdir()
        for i in range(3):
            with wave.open(str(self.src / f"clip{i}.wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 8000)
        self.model = self.root / "ggml-base.bin"
        self.model.write_bytes(b"whisper")
        self.cli = self.root / "whisper-cli"
        self.cli.write_text("#!/usr/bin/env python3\nimport sys\na=sys.argv\nassert a[a.index('-bs')+1]=='1' and '-nt' in a\n"
                            "open(a[a.index('-of')+1]+'.txt','w').write('Phrase dite pour '+a[a.index('-f')+1].split('/')[-1])\n")
        self.cli.chmod(0o700)
        self.digest = hashlib.sha256(b"whisper").hexdigest()

    def test_private_set_counts_only(self):
        out = ds.prepare(self.src, self.root / "jeu", True, self.cli, self.model, self.digest, eval_every=3)
        self.assertEqual(out, {"files": 3, "train": 2, "eval": 1, "seconds": 1.5})
        rows = [json.loads(l) for l in (self.root / "jeu" / "train.jsonl").read_text().splitlines()]
        self.assertEqual(rows[0]["text"], "Phrase dite pour clip0.wav")
        self.assertEqual(stat.S_IMODE((self.root / "jeu" / "train.jsonl").stat().st_mode), 0o600)
        self.assertNotIn("Phrase", json.dumps(out))

    def test_refusals(self):
        with self.assertRaisesRegex(ds.DatasetError, "droits"):
            ds.prepare(self.src, self.root / "a", False, self.cli, self.model, self.digest)
        with self.assertRaisesRegex(ds.DatasetError, "empreinte"):
            ds.prepare(self.src, self.root / "b", True, self.cli, self.model, "0" * 64)
        with self.assertRaisesRegex(ds.DatasetError, "Git"):
            ds.prepare(self.src, REPO / "build-test-dataset", True, self.cli, self.model, self.digest)
        self.assertFalse((REPO / "build-test-dataset").exists())
        (self.root / "plein").mkdir()
        (self.root / "plein" / "x").write_text("x")
        with self.assertRaisesRegex(ds.DatasetError, "non vide"):
            ds.prepare(self.src, self.root / "plein", True, self.cli, self.model, self.digest)


if __name__ == "__main__":
    unittest.main()
