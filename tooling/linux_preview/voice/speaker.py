"""GENESIS 1.2 lot V, step 1: Pandore speaks sentence by sentence while the model is still writing.

question -> llm_server (1.7B: the router keeps voice on the fast model) -> each finished sentence with its emotion
(pandore.answer) -> text for speech -> palette profile for that emotion -> Pocket TTS (local prototype server)
-> playback queue. Synthesis of sentence n+1 overlaps playback of sentence n.

Measured for each turn: first word (model), first audio ready, first sound (player started), total. The target
of the mission is first sound < 1.5 s with the 1.7B; it is measured on the tower only (bench below). Generated
audio is played and dropped: it is never written to disk, Git or a log.
"""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import urllib.request

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(LINUX / "pandore"))
import palette as pal  # noqa: E402
from speech_text import for_speech  # noqa: E402


class PocketEngine:
    """Client of the JARVIS-VOICE Pocket TTS prototype server (127.0.0.1 only, bearer token from a 0600 file)."""

    def __init__(self, url="http://127.0.0.1:8765", token_file=None, timeout=30):
        if not url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise ValueError("Serveur de voix local uniquement.")
        self.url, self.timeout = url.rstrip("/"), timeout
        token_file = Path(token_file or Path.home() / ".local/share/jarvis-voice/server-token")
        self.token = token_file.read_text(encoding="ascii").strip()

    def synthesize(self, profile_id, text):
        body = json.dumps({"profile_id": profile_id, "text": text[:500]}).encode()
        req = urllib.request.Request(self.url + "/v1/speech", data=body, method="POST",
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy
        with opener.open(req, timeout=self.timeout) as resp:
            return resp.read()


class CommandPlayer:
    """Plays WAV bytes with a local command reading stdin (pw-play -, aplay -q -, paplay)."""

    def __init__(self, command=("aplay", "-q", "-")):
        self.command = list(command)

    def play(self, audio, started):
        proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started()
        proc.communicate(audio, timeout=120)


class Speaker:
    def __init__(self, engine, player, palette, base_profile=None, clock=time.monotonic):
        self.engine, self.player, self.palette = engine, player, palette
        self.base_profile, self.clock = base_profile, clock
        self.texts, self.audio = queue.Queue(), queue.Queue(maxsize=4)
        self.marks, self.spoken, self.errors = {}, [], []
        self.t0 = None
        self._synth = threading.Thread(target=self._synthesize_loop, daemon=True)
        self._play = threading.Thread(target=self._play_loop, daemon=True)

    def start(self, t0=None):
        self.t0 = self.clock() if t0 is None else t0
        self._synth.start()
        self._play.start()
        return self

    def _mark(self, name):
        self.marks.setdefault(name, round((self.clock() - self.t0) * 1000))

    def feed(self, sentence):
        """sentence: {"text", "emotion"} from pandore.tag_sentences / pandore.answer(on_sentence=...)."""
        spoken = for_speech(sentence["text"])
        if spoken:
            self.texts.put((spoken, sentence.get("emotion")))

    def _synthesize_loop(self):
        while True:
            item = self.texts.get()
            if item is None:
                self.audio.put(None)
                return
            text, emotion = item
            try:
                if getattr(self.engine, "speaks_emotions", False):    # original voice: style from the emotion
                    wav, used = self.engine.speak(text, emotion)
                else:
                    profile, used = pal.profile_for(self.palette, emotion, self.base_profile)
                    if profile is None:
                        self.errors.append("no_voice_profile")
                        continue
                    wav = self.engine.synthesize(profile, text)
            except Exception as exc:          # one failed sentence must not stop the turn
                self.errors.append(type(exc).__name__)
                continue
            self._mark("first_audio_ready_ms")
            self.audio.put((wav, emotion, used, len(text)))

    def _play_loop(self):
        while True:
            item = self.audio.get()
            if item is None:
                return
            wav, emotion, used, chars = item
            self.player.play(wav, lambda: self._mark("first_sound_ms"))
            self.spoken.append({"emotion": emotion, "profile_emotion": used, "chars": chars})

    def finish(self, timeout=300):
        self.texts.put(None)
        self._synth.join(timeout)
        self._play.join(timeout)
        self._mark("done_ms")
        return {"marks": dict(self.marks), "sentences": self.spoken, "errors": list(self.errors)}


def ask(root, question, speaker):
    """One spoken turn: streams the 1.7B answer through the speaker. Returns timings (no text, no audio)."""
    import pandore
    t0 = time.monotonic()
    speaker.start(t0)
    reply = pandore.answer(root, question, size="short", on_sentence=speaker.feed, channel="voice")
    out = speaker.finish()
    out["first_word_ms"] = reply.get("first_token_ms")
    out["model"] = reply.get("model")
    return out


BENCH = ("Quelle heure est-il à peu près quand le soleil se couche en hiver ?",
         "Dis-moi bonjour en une phrase.",
         "Rappelle-moi pourquoi on range les factures par année.",
         "Donne-moi une idée de dîner rapide.",
         "Comment vas-tu ce matin ?")


def bench(root, make_speaker, repeat=1):
    rows = []
    for _ in range(repeat):
        for q in BENCH:
            r = ask(root, q, make_speaker())
            rows.append({"first_word_ms": r["first_word_ms"], "first_sound_ms": r["marks"].get("first_sound_ms"),
                         "first_audio_ready_ms": r["marks"].get("first_audio_ready_ms"), "done_ms": r["marks"]["done_ms"],
                         "sentences": len(r["sentences"]), "errors": r["errors"]})
    sounds = sorted(r["first_sound_ms"] for r in rows if r["first_sound_ms"] is not None)
    median = sounds[len(sounds) // 2] if sounds else None
    return {"turns": rows, "first_sound_median_ms": median, "target_ms": 1500,
            "target_met": median is not None and median < 1500,
            "where": "tour" if (Path(root) / "state" / "tower-qualified.json").exists() else "hors tour qualifiée"}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Pandore parle : réponse lue phrase par phrase (Pocket TTS local).")
    parser.add_argument("cmd", choices=("ask", "bench"))
    parser.add_argument("question", nargs="?")
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--token-file")
    parser.add_argument("--player", default="aplay -q -")
    parser.add_argument("--base-profile", help="profil de la voix de base si la palette est vide")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--voix-originale", metavar="TIMBRE",
                        help="essayer une voix originale (voice/timbres) au lieu de la voix actuelle, pour cette commande seulement")
    parser.add_argument("--modeles", help="dossier des fichiers Kokoro (défaut : $JARVIS_ROOT/models/voice/kokoro)")
    args = parser.parse_args(argv)
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    data = pal.load(root)
    if args.voix_originale:
        import voice_original as vo
        engine = vo.OriginalVoiceEngine(vo.load_timbre(args.voix_originale),
                                        vo.KokoroBackend(args.modeles or vo.model_dir(root)))
    else:
        engine = PocketEngine(args.url, args.token_file)

    def make():
        return Speaker(engine, CommandPlayer(args.player.split()), data, args.base_profile)
    if args.cmd == "ask":
        if not args.question:
            parser.error("question manquante")
        out = ask(root, args.question, make())
    else:
        out = bench(root, make, args.repeat)
        dest = root / "state" / "voice" / f"bench-{time.strftime('%Y%m%d-%H%M%S')}.json"
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
