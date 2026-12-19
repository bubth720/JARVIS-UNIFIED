"""Pandore's original voice, rendered locally from the voice contract (voice_contract.CoreVoiceRequestV1).

The voice is a *timbre file* (voice/timbres/<id>.json), interchangeable without touching the rest of the chain:

- engine "kokoro": an original synthetic timbre. A weighted mix of Kokoro-82M speaker styles (Apache 2.0), lowered
  in pitch and formants, so that it is no single real speaker (checked with voice_checks.originality).
- engine "pocket": a Pocket TTS profile made by the owner from a recording he has the rights to (JARVIS-VOICE
  prototype, same path as palette.py). Added later; nothing else changes.

What the orchestrator applies from the contract, for every engine: sentence split (pandore's splitter), text for
speech (speech_text.for_speech), silence between sentences (pauseMs). For the kokoro engine it also applies, with
explicit signal processing and never by rewriting the text:

- speedRequested -> Kokoro's own speaking rate;
- intensity      -> how much the melody moves: the F0 contour is scaled around its median (WORLD vocoder),
                    0.5 = as synthesised, lower = smoother, higher = livelier;
- expressionIntent -> a small fixed colour (pitch offset in semitones, spectral tilt above 2.5 kHz), table INTENT_COLOUR.

Generated audio is returned to the caller; this module never writes it anywhere by itself.
"""
from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import urllib.request
import wave

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "pandore"))
import voice_contract as vc  # noqa: E402
from speech_text import for_speech  # noqa: E402

TIMBRES = HERE / "timbres"
TIMBRE_SCHEMA = "jarvis.pandore-timbre/1"
SAMPLE_RATE = 24000
SENTENCE = re.compile(r"(?<=[.!?…])\s+")          # same splitter as pandore.SENTENCE

# Kokoro-82M v1.0 (Apache 2.0) as ONNX, from the kokoro-onnx project's release. Pinned by SHA-256.
MODELS = {
    "kokoro-v1.0.onnx": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
                         "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
    "voices-v1.0.bin": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
                        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}

# expressionIntent -> (semitones, tilt dB above 2.5 kHz). Small on purpose: the voice must stay the same person.
INTENT_COLOUR = {"NEUTRAL": (0.0, 0.0), "CONVERSATION": (-0.5, -2.5), "INFORMATIVE": (0.0, 0.0),
                 "SERIOUS": (-0.3, -1.0), "URGENT": (0.8, 2.0), "CURIOUS": (0.3, 0.5), "SURPRISED": (0.6, 1.0),
                 "HUMOROUS": (0.2, 0.5)}
KOKORO_CAPABILITIES = frozenset({"intent", "intensity", "speed", "pause"})
POCKET_CAPABILITIES = frozenset({"pause"})       # Pocket keeps the recorded voice untouched (policy 005I)


class VoiceError(ValueError):
    pass


@dataclass(frozen=True)
class Timbre:
    id: str
    label: str
    identity_id: str
    engine: str
    description: str = ""
    origin: str = ""
    lang: str = "fr-fr"
    blend: dict = field(default_factory=dict)       # kokoro: speaker style -> weight (sum 1)
    pitch_semitones: float = 0.0                    # kokoro: fixed part of the timbre
    formant: float = 1.0                            # kokoro: < 1 lowers the formants (larger, warmer resonance)
    profile_id: str | None = None                   # pocket: profile of an authorised recording
    authorized: bool = False

    @property
    def capabilities(self):
        return KOKORO_CAPABILITIES if self.engine == "kokoro" else POCKET_CAPABILITIES


def load_timbre(name_or_path):
    p = Path(name_or_path)
    if not p.suffix:
        p = TIMBRES / f"{name_or_path}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.pop("schema", None) != TIMBRE_SCHEMA:
        raise VoiceError("Fichier de timbre d'un autre format.")
    t = Timbre(**data)
    vc._uuid(t.identity_id, "Identité")
    if not re.fullmatch(r"[a-z0-9-]{1,32}", t.id):
        raise VoiceError("Identifiant de timbre invalide.")
    if t.engine == "kokoro":
        if not t.blend or abs(sum(t.blend.values()) - 1) > 1e-6 or min(t.blend.values()) <= 0:
            raise VoiceError("Mélange Kokoro invalide : poids positifs de somme 1.")
        if not (-4 <= t.pitch_semitones <= 4 and 0.85 <= t.formant <= 1.15):
            raise VoiceError("Hauteur ou formants hors limites.")
    elif t.engine == "pocket":
        if not (t.authorized and t.profile_id):
            raise VoiceError("Un timbre enregistré exige un profil et la déclaration de droits (authorized).")
    else:
        raise VoiceError("Moteur inconnu : kokoro ou pocket.")
    return t


def list_timbres():
    return sorted(p.stem for p in TIMBRES.glob("*.json"))


# ---------------------------------------------------------------- models
def model_dir(root):
    return Path(root) / "models" / "voice" / "kokoro"


def fetch_models(dest, opener=None):
    """Download the pinned Kokoro files into dest (outside any Git checkout), verifying SHA-256."""
    import palette as pal
    dest = Path(dest)
    if pal.inside_git(dest):
        raise VoiceError("Les modèles ne vont jamais dans un dépôt Git.")
    dest.mkdir(parents=True, exist_ok=True)
    opener = opener or urllib.request.build_opener()
    done = {}
    for name, (url, sha) in MODELS.items():
        target = dest / name
        if not (target.exists() and _sha256(target) == sha):
            tmp = target.with_suffix(".part")
            with opener.open(url, timeout=120) as resp, open(tmp, "wb") as out:
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
            if _sha256(tmp) != sha:
                tmp.unlink()
                raise VoiceError(f"Empreinte incorrecte pour {name} : fichier refusé.")
            os.replace(tmp, target)
        done[name] = sha
    return done


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- engines
class KokoroBackend:
    def __init__(self, models, verify=True):
        models = Path(models)
        for name, (_, sha) in MODELS.items():
            if not (models / name).exists():
                raise VoiceError(f"Modèle absent : {models / name} (voice_audition.py modeles).")
            if verify and _sha256(models / name) != sha:
                raise VoiceError(f"Empreinte incorrecte : {name}.")
        from kokoro_onnx import Kokoro
        self.kokoro = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
        self._styles = {}

    def style(self, timbre):
        key = tuple(sorted(timbre.blend.items()))            # by content: two timbres may share an id, never a mix
        if key not in self._styles:
            self._styles[key] = sum(w * self.kokoro.get_voice_style(v) for v, w in timbre.blend.items()).astype(np.float32)
        return self._styles[key]

    def synthesize(self, timbre, text, speed):
        pcm, sr = self.kokoro.create(text, voice=self.style(timbre), speed=speed, lang=timbre.lang)
        if sr != SAMPLE_RATE:
            raise VoiceError("Fréquence inattendue.")
        return np.asarray(pcm, dtype=np.float32)


class PocketBackend:
    """An authorised recording through the JARVIS-VOICE prototype server (speaker.PocketEngine)."""

    def __init__(self, engine):
        self.engine = engine

    def synthesize(self, timbre, text, speed):
        pcm, sr = wav_to_pcm(self.engine.synthesize(timbre.profile_id, text))
        if sr != SAMPLE_RATE:
            from scipy.signal import resample_poly
            pcm = resample_poly(pcm, SAMPLE_RATE, sr).astype(np.float32)
        return pcm


# ---------------------------------------------------------------- signal
def trim(pcm, keep_ms=40, floor_db=-45.0):
    """Cut leading/trailing silence, keeping keep_ms on each side."""
    frame = SAMPLE_RATE // 100
    n = len(pcm) // frame
    if n == 0:
        return pcm
    rms = np.sqrt(np.mean(pcm[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    active = np.nonzero(20 * np.log10(rms / (np.max(np.abs(pcm)) + 1e-9)) > floor_db)[0]
    if active.size == 0:
        return pcm
    keep = keep_ms * SAMPLE_RATE // 1000
    return pcm[max(0, active[0] * frame - keep): min(len(pcm), (active[-1] + 1) * frame + keep)]


def prosody(pcm, semitones=0.0, formant=1.0, range_scale=1.0, tilt_db=0.0):
    """WORLD analysis/resynthesis: F0 shift and range scaling around the median, formant warp, spectral tilt."""
    if semitones == 0 and formant == 1 and range_scale == 1 and tilt_db == 0:
        return pcm
    import pyworld as pw
    x = pcm.astype(np.float64)
    f0, t = pw.harvest(x, SAMPLE_RATE, f0_floor=70.0, f0_ceil=500.0, frame_period=5.0)
    sp = pw.cheaptrick(x, f0, t, SAMPLE_RATE)
    ap = pw.d4c(x, f0, t, SAMPLE_RATE)
    voiced = f0 > 0
    if voiced.any():
        lf = np.log2(f0[voiced])
        centre = np.median(lf)
        f0[voiced] = 2 ** (centre + (lf - centre) * range_scale + semitones / 12)
    bins = sp.shape[1]
    if formant != 1.0:
        src, idx = np.arange(bins) / formant, np.arange(bins)
        sp = np.stack([np.interp(src, idx, row, right=row[-1]) for row in sp])
        ap = np.stack([np.interp(src, idx, row, right=row[-1]) for row in ap])
    if tilt_db:
        hz = np.linspace(0, SAMPLE_RATE / 2, bins)
        ramp = np.clip((hz - 2500) / 3500, 0, 1)                      # 0 below 2.5 kHz, full above 6 kHz
        sp = sp * (10 ** (tilt_db * ramp / 10))[None, :]               # sp is a power spectrum
    y = pw.synthesize(f0, sp, ap, SAMPLE_RATE, frame_period=5.0)[: len(pcm)]
    return y.astype(np.float32)


def level(pcm, target_dbfs=-20.0, peak=0.89):
    """Same loudness for every file (RMS of the active part), so styles and timbres compare fairly."""
    frame = SAMPLE_RATE // 50
    n = len(pcm) // frame
    if n == 0:
        return pcm
    rms = np.sqrt(np.mean(pcm[: n * frame].reshape(n, frame) ** 2, axis=1))
    active = rms[rms > np.max(rms) * 0.1]
    gain = 10 ** (target_dbfs / 20) / (np.sqrt(np.mean(active ** 2)) + 1e-9)
    gain = min(gain, peak / (np.max(np.abs(pcm)) + 1e-9))
    return (pcm * gain).astype(np.float32)


def pcm_to_wav(pcm, sr=SAMPLE_RATE):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def wav_to_pcm(data):
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2:
            raise VoiceError("WAV 16 bits attendu.")
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        if w.getnchannels() > 1:
            raw = raw.reshape(-1, w.getnchannels()).mean(axis=1)
        return raw, w.getframerate()


# ---------------------------------------------------------------- render
def sentences(text):
    out = []
    for raw in SENTENCE.split(text.strip()):
        spoken = for_speech(raw)
        if spoken:
            out.append(spoken)
    return out


def render(request, timbre, backend):
    """One contract request -> (pcm float32 24 kHz, report). The request must name this timbre's identity."""
    if request.identityId != timbre.identity_id:
        raise VoiceError("Identité de la demande différente du timbre.")
    caps = timbre.capabilities
    speed = request.speedRequested if ("speed" in caps and request.speedRequested is not None) else 1.0
    pause = request.pauseMs if ("pause" in caps and request.allowSentencePauses and request.pauseMs) else 0
    parts = sentences(request.utteranceText) if request.allowSentencePauses else [for_speech(request.utteranceText)]
    if not parts:
        raise VoiceError("Rien à dire.")
    gap = np.zeros(pause * SAMPLE_RATE // 1000, dtype=np.float32)
    chunks = []
    for i, text in enumerate(parts):
        if i:
            chunks.append(gap)
        chunks.append(trim(backend.synthesize(timbre, text, speed)))
    pcm = np.concatenate(chunks)
    if timbre.engine == "kokoro":
        colour_st, tilt = INTENT_COLOUR[request.intent]
        intensity = 0.5 if request.intensity is None else request.intensity
        pcm = prosody(pcm, semitones=timbre.pitch_semitones + colour_st, formant=timbre.formant,
                      range_scale=0.6 + 0.8 * intensity, tilt_db=tilt)
    pcm = level(pcm)
    report = {"timbre": timbre.id, "engine": timbre.engine, "intent": request.intent, "sentences": len(parts),
              "speed": speed, "pause_ms": pause, "duration_s": round(len(pcm) / SAMPLE_RATE, 2),
              "effects": vc.effects(request, caps)}
    return pcm, report


class OriginalVoiceEngine:
    """For speaker.Speaker: speaks a sentence with the timbre, in the way of speaking its emotion calls for.
    Opt-in only (speaker.py --voix-originale TIMBRE): without it, Pandore keeps her current voice."""
    speaks_emotions = True

    def __init__(self, timbre, backend):
        self.timbre, self.backend = timbre, backend

    def speak(self, text, emotion=None, urgent=False):
        style = vc.style_for(emotion, urgent)
        request = vc.request_for(text[:300], self.timbre.identity_id, style)
        pcm, _ = render(request, self.timbre, self.backend)
        return pcm_to_wav(pcm), style.id
