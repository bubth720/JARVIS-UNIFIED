"""Pandore's original voice: contract mirror, ways of speaking, interchangeable timbres, listening kit, opt-in speaker.
Fake engines only (tones), no model download and no real voice."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pandore"))
import palette as pal  # noqa: E402
import pandore  # noqa: E402
import speaker as spk  # noqa: E402
import voice_contract as vc  # noqa: E402

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
HAVE_WORLD = HAVE_NUMPY and importlib.util.find_spec("pyworld") is not None
REPO = HERE.parents[2]
ID = "00000000-0000-0000-0000-000000000001"
# The synthetic example of modules/voice/docs/mission005i/CONTRAT-CORE-VOICE.md, byte for byte.
KOTLIN_EXAMPLE = ('{"version":1,"utteranceText":"Demain, je prendrai le train pour Paris.","identityId":"00000000-0000-'
                  '0000-0000-000000000001","personaId":null,"expressionIntent":"CONVERSATION","intensity":null,"priority":0,'
                  '"speedRequested":null,"pauseMs":null,"flags":{"allowSentencePauses":false}}')


class Contract(unittest.TestCase):
    def test_reads_the_android_contract_example_and_round_trips(self):
        r = vc.CoreVoiceRequestV1.parse(KOTLIN_EXAMPLE)
        self.assertEqual((r.identityId, r.intent, r.pauseMs, r.allowSentencePauses), (ID, "CONVERSATION", None, False))
        self.assertEqual(r.json(), KOTLIN_EXAMPLE)
        full = vc.CoreVoiceRequestV1("Bonjour. Ça va ?", ID, None, "URGENT", 0.8, 2, 1.1, 0, True)
        self.assertEqual(vc.CoreVoiceRequestV1.parse(full.json()), full)

    def test_fails_closed_like_kotlin(self):
        base = json.loads(KOTLIN_EXAMPLE)
        bad = [dict(base, extra=1), dict(base, flags={"allowSentencePauses": False, "x": True}),
               dict(base, version=2), dict(base, identityId="not-a-uuid"), dict(base, identityId="ABCDEF00-0000-0000-0000-000000000001"),
               dict(base, speedRequested=2.5), dict(base, intensity=-0.1), dict(base, pauseMs=1501),
               dict(base, pauseMs=1.5), dict(base, priority=4), dict(base, utteranceText="x" * 301),
               dict(base, utteranceText="  "), dict(base, utteranceText="a <unk> b"), dict(base, utteranceText="a\tb"),
               dict(base, expressionIntent="joie"), dict(base, flags={"allowSentencePauses": 1})]
        for b in bad:
            with self.assertRaises(vc.ContractError, msg=b):
                vc.CoreVoiceRequestV1.parse(json.dumps(b))
        for raw in (KOTLIN_EXAMPLE + " {}", KOTLIN_EXAMPLE.replace('"priority":0', '"priority":0,"priority":1'),
                    KOTLIN_EXAMPLE.replace("null,\"priority\"", "NaN,\"priority\""), "[]", "x" * 9000):
            with self.assertRaises(vc.ContractError):
                vc.CoreVoiceRequestV1.parse(raw)

    def test_errors_never_carry_the_text(self):
        secret = "Mon code est 4242."
        with self.assertRaises(vc.ContractError) as ctx:
            vc.CoreVoiceRequestV1.parse(json.dumps(dict(json.loads(KOTLIN_EXAMPLE), utteranceText=secret, version=3)))
        self.assertNotIn("4242", str(ctx.exception))

    def test_unknown_intent_degrades_to_neutral(self):
        r = vc.CoreVoiceRequestV1("Bonjour.", ID, expressionIntent="WHISPER")
        self.assertEqual(r.intent, "NEUTRAL")
        self.assertIn({"field": "intent", "status": "degraded", "reason": "Intention inconnue : repli NEUTRAL"},
                      vc.effects(r, {"intent"}))


class Styles(unittest.TestCase):
    def test_four_ways_of_speaking_are_contract_values(self):
        self.assertEqual(list(vc.STYLES), ["neutre", "chaleureuse", "explicative", "alerte"])
        for s in vc.STYLES.values():
            r = vc.request_for("Bonjour. Je suis là.", ID, s)
            self.assertEqual(vc.CoreVoiceRequestV1.parse(r.json()), r)
            self.assertIn(r.expressionIntent, vc.INTENTS)
        # Pauses reuse pandore-v1 (ExpressionStyleProfiles.kt): DAILY 500, WORK 250, URGENT 0.
        self.assertEqual((vc.STYLES["chaleureuse"].pause_ms, vc.STYLES["neutre"].pause_ms, vc.STYLES["alerte"].pause_ms),
                         (500, 250, 0))

    def test_every_pandore_emotion_has_a_way_of_speaking(self):
        self.assertEqual(set(vc.EMOTION_STYLE), set(pandore.EMOTIONS))
        self.assertEqual(vc.style_for("inquietude").id, "alerte")
        self.assertEqual(vc.style_for("tendresse").id, "chaleureuse")
        self.assertEqual(vc.style_for("inconnue").id, "neutre")
        self.assertEqual(vc.style_for("tendresse", urgent=True).id, "alerte")

    def test_effects_say_what_each_engine_really_applies(self):
        r = vc.request_for("Bonjour. Je suis là.", ID, "alerte")
        pocket = {e["field"]: e["status"] for e in vc.effects(r, {"pause"})}
        self.assertEqual(pocket, {"intent": "unsupported", "intensity": "unsupported", "speed": "unsupported", "pause": "applied"})
        self.assertTrue(all(e["status"] == "applied" for e in vc.effects(r, {"intent", "intensity", "speed", "pause"})))


@unittest.skipUnless(HAVE_NUMPY, "numpy absent")
class Timbres(unittest.TestCase):
    def setUp(self):
        import voice_original as vo
        self.vo = vo
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, **data):
        p = self.tmp / "t.json"
        p.write_text(json.dumps({"schema": self.vo.TIMBRE_SCHEMA, "id": "essai", "label": "Essai", "identity_id": ID, **data}))
        return p

    def test_shipped_timbres_are_original_kokoro_mixes_with_their_own_identity(self):
        names = self.vo.list_timbres()
        self.assertGreaterEqual(len(names), 3)
        timbres = [self.vo.load_timbre(n) for n in names]
        self.assertEqual(len({t.identity_id for t in timbres}), len(timbres))
        for t in timbres:
            self.assertEqual(t.engine, "kokoro")
            self.assertGreaterEqual(len(t.blend), 3)                 # a mix, never one speaker
            self.assertLess(max(t.blend.values()), 0.6)
            self.assertLess(t.pitch_semitones, 0)                    # slightly lower than the mix

    def test_a_recorded_voice_needs_the_rights_declaration(self):
        with self.assertRaisesRegex(self.vo.VoiceError, "droits"):
            self.vo.load_timbre(self.write(engine="pocket", profile_id="p1"))
        t = self.vo.load_timbre(self.write(engine="pocket", profile_id="p1", authorized=True))
        self.assertEqual(t.capabilities, {"pause"})
        with self.assertRaises(self.vo.VoiceError):
            self.vo.load_timbre(self.write(engine="kokoro", blend={"ff_siwis": 0.5}))
        with self.assertRaises(self.vo.VoiceError):
            self.vo.load_timbre(self.write(engine="kokoro", blend={"a": 0.5, "b": 0.5}, formant=0.5))

    def test_models_are_pinned_and_never_go_into_git(self):
        with self.assertRaisesRegex(self.vo.VoiceError, "Git"):
            self.vo.fetch_models(REPO / "tmp-models")

        class Opener:
            def open(self, url, timeout):
                import io
                return io.BytesIO(b"pas le bon fichier")
        with self.assertRaisesRegex(self.vo.VoiceError, "Empreinte"):
            self.vo.fetch_models(self.tmp / "m", opener=Opener())
        self.assertEqual(list((self.tmp / "m").iterdir()), [])

    def test_style_cache_follows_the_mix_not_the_name(self):
        import numpy as np

        class FakeKokoro:
            def get_voice_style(self, name):
                return np.full((2, 1, 4), {"a": 1.0, "b": 3.0}[name], dtype=np.float32)
        backend = self.vo.KokoroBackend.__new__(self.vo.KokoroBackend)
        backend.kokoro, backend._styles = FakeKokoro(), {}
        same_name = [self.vo.Timbre(id="source", label=n, identity_id=ID, engine="kokoro", blend={n: 1.0}) for n in "ab"]
        self.assertEqual([float(backend.style(t)[0, 0, 0]) for t in same_name], [1.0, 3.0])
        mix = self.vo.Timbre(id="m", label="M", identity_id=ID, engine="kokoro", blend={"a": 0.25, "b": 0.75})
        self.assertAlmostEqual(float(backend.style(mix)[0, 0, 0]), 2.5)

    def test_missing_model_is_a_clear_refusal(self):
        with self.assertRaisesRegex(self.vo.VoiceError, "Modèle absent"):
            self.vo.KokoroBackend(self.tmp)


class ToneBackend:
    """Fake engine: one harmonic tone per sentence, length proportional to the text and inversely to the speed."""

    def __init__(self, hz=180.0, vibrato=0.0):
        self.hz, self.vibrato, self.calls = hz, vibrato, []

    def synthesize(self, timbre, text, speed):
        import numpy as np
        self.calls.append((timbre.id, text, speed))
        n = int(24000 * (0.05 * len(text)) / speed)
        t = np.arange(n) / 24000
        f = self.hz * 2 ** (self.vibrato / 12 * np.sin(2 * np.pi * 3 * t))
        phase = 2 * np.pi * np.cumsum(f) / 24000
        tone = 0.3 * sum(np.sin(k * phase) / k for k in range(1, 9))   # harmonic, like a voice
        silence = np.zeros(2400)
        return np.concatenate([silence, tone, silence]).astype(np.float32)


@unittest.skipUnless(HAVE_NUMPY, "numpy absent")
class Render(unittest.TestCase):
    def setUp(self):
        import voice_original as vo
        self.vo = vo
        self.pocket = vo.Timbre(id="enreg", label="Enregistrement", identity_id=ID, engine="pocket",
                                profile_id="p1", authorized=True)

    def test_identity_must_match_the_timbre(self):
        other = vc.request_for("Bonjour.", "00000000-0000-0000-0000-000000000002", "neutre")
        with self.assertRaisesRegex(self.vo.VoiceError, "Identité"):
            self.vo.render(other, self.pocket, ToneBackend())

    def test_sentences_text_for_speech_and_pauses_from_the_contract(self):
        b = ToneBackend()
        text = "Il est 22 h. Tout va bien."
        pcm_short, rep = self.vo.render(vc.request_for(text, ID, "alerte"), self.pocket, b)
        self.assertEqual([c[1] for c in b.calls], ["Il est vingt-deux heures.", "Tout va bien."])
        self.assertEqual(rep["pause_ms"], 0)
        self.assertEqual(rep["speed"], 1.0)                         # Pocket never changes the speed
        pcm_long, rep = self.vo.render(vc.request_for(text, ID, "explicative"), self.pocket, ToneBackend())
        self.assertEqual(rep["pause_ms"], 650)
        self.assertEqual(len(pcm_long) - len(pcm_short), 650 * 24)

    def test_no_pause_without_the_flag(self):
        r = vc.CoreVoiceRequestV1("Un. Deux.", ID, pauseMs=800, allowSentencePauses=False)
        b = ToneBackend()
        _, rep = self.vo.render(r, self.pocket, b)
        self.assertEqual((len(b.calls), rep["pause_ms"]), (1, 0))
        self.assertIn("unsupported", [e["status"] for e in rep["effects"] if e["field"] == "pause"])

    @unittest.skipUnless(HAVE_WORLD, "pyworld absent")
    def test_kokoro_timbre_applies_speed_pitch_and_melody(self):
        import voice_checks as chk
        t = self.vo.Timbre(id="k", label="K", identity_id=ID, engine="kokoro", blend={"a": 0.5, "b": 0.5},
                           pitch_semitones=-2.0, formant=1.0)
        b = ToneBackend(hz=200.0, vibrato=2.0)
        calm, _ = self.vo.render(vc.CoreVoiceRequestV1("Une phrase assez longue pour mesurer.", ID, intensity=0.2), t, b)
        lively, _ = self.vo.render(vc.CoreVoiceRequestV1("Une phrase assez longue pour mesurer.", ID, intensity=0.9,
                                                         speedRequested=1.25), t, b)
        self.assertEqual(b.calls[1][2], 1.25)
        p_calm, p_lively = chk.pitch(calm), chk.pitch(lively)
        self.assertAlmostEqual(p_calm["f0_median_hz"], 200 * 2 ** (-2 / 12), delta=6)
        source = chk.pitch(b.synthesize(t, "Une phrase assez longue pour mesurer.", 1.0))["range_semitones"]
        # intensity i scales the melody by 0.6 + 0.8 i around its median: 0.76 (calm) and 1.32 (lively).
        self.assertAlmostEqual(p_calm["range_semitones"] / source, 0.76, delta=0.1)
        self.assertAlmostEqual(p_lively["range_semitones"] / source, 1.32, delta=0.12)


@unittest.skipUnless(HAVE_WORLD, "numpy/pyworld absents")
class Audition(unittest.TestCase):
    def setUp(self):
        import voice_audition as va
        import voice_original as vo
        self.va, self.vo = va, vo
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.tmp / "jarvis"

    def test_output_folder_rules(self):
        with self.assertRaisesRegex(self.va.AuditionError, "Git"):
            self.va.check_out(REPO / "ecoute", self.root)
        with self.assertRaisesRegex(self.va.AuditionError, "état vocal"):
            self.va.check_out(self.root / "state" / "voice" / "ecoute", self.root)
        (self.tmp / "plein").mkdir()
        (self.tmp / "plein" / "x").write_text("x")
        with self.assertRaisesRegex(self.va.AuditionError, "pas vide"):
            self.va.check_out(self.tmp / "plein", self.root)

    def test_same_sentences_every_timbre_and_style_and_nothing_else_touched(self):
        timbres = [self.vo.Timbre(id=i, label=i.title(), identity_id=u, engine="kokoro", blend={"a": 0.5, "b": 0.5},
                                  pitch_semitones=-1.0, formant=0.95)
                   for i, u in (("un", ID), ("deux", "00000000-0000-0000-0000-000000000002"))]
        out = self.va.check_out(self.tmp / "ecoute", self.root)
        phrases = {"p1": "Bonjour. Tout va bien.", "p2": "Il est 8 h."}
        rep = self.va.build(out, timbres, ToneBackend(vibrato=1.0), phrases=phrases, seed=1, log=lambda *_: None)
        self.assertEqual(len(rep["files"]), 2 * 4 * 2)
        for f in rep["files"]:
            self.assertTrue((out / f["file"]).is_file())
            self.assertEqual(f["contract"]["utteranceText"], phrases[f["phrase"]])   # same words everywhere
            self.assertNotIn(f["timbre"], f["file"])                                   # blind: letters only
        page = (out / "ecoute.html").read_text(encoding="utf-8")
        self.assertIn("Voix A", page)
        self.assertIn("Révéler les noms", page)
        self.assertFalse(self.root.exists())                       # no palette, no state, no model touched

    def test_speaker_uses_the_original_voice_only_when_asked(self):
        class FakeOriginal:
            speaks_emotions = True

            def __init__(self):
                self.calls = []

            def speak(self, text, emotion=None):
                self.calls.append((text, emotion))
                return b"RIFF", vc.style_for(emotion).id

        class Player:
            def play(self, audio, started):
                started()

        engine = FakeOriginal()
        s = spk.Speaker(engine, Player(), pal.empty()).start()     # empty palette: no Pocket profile needed
        for sentence in pandore.tag_sentences("[joie] C'est fait ! [inquietude] Attention au disque."):
            s.feed(sentence)
        out = s.finish()
        self.assertEqual(out["errors"], [])
        self.assertEqual([x["profile_emotion"] for x in out["sentences"]], ["chaleureuse", "alerte"])
        self.assertEqual(engine.calls[0], ("C'est fait !", "joie"))


if __name__ == "__main__":
    unittest.main()
