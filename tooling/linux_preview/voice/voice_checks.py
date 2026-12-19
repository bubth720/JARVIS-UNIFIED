"""Objective checks for the listening kit. They help, they do not replace the owner's ear.

- pitch: median F0 and melodic range (WORLD dio + stonemask).
- intelligibility: local Whisper (faster-whisper, optional) transcribes the file; word error rate against the text.
- originality: a speaker-verification model (WeSpeaker ResNet34, ONNX, optional) compares the timbre with each
  Kokoro speaker it was mixed from. Reference points measured on 2026-12-19: same speaker, two different sentences
  0.93; two different Kokoro speakers 0.13 to 0.27. A timbre is called original below ORIGINALITY_MAX with every
  source; above it, it may still sound like that speaker and is reported as such.
"""
import re
import unicodedata

import numpy as np

ORIGINALITY_MAX = 0.60
ORIGINALITY_TEXT = ("Le train de dix-huit heures est annoncé avec un léger retard. "
                    "Si tu pars maintenant, tu arriveras à temps pour le dîner.")
WESPEAKER = ("https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx",
             "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068")


def pitch(pcm, sr=24000):
    import pyworld as pw
    x = pcm.astype(np.float64)
    f0, t = pw.dio(x, sr, frame_period=5.0)
    f0 = pw.stonemask(x, f0, t, sr)
    v = f0[f0 > 0]
    if v.size == 0:
        return {"f0_median_hz": None, "range_semitones": None}
    st = 12 * np.log2(v / np.median(v))
    return {"f0_median_hz": round(float(np.median(v)), 1),
            "range_semitones": round(float(np.percentile(st, 95) - np.percentile(st, 5)), 1)}


def words(text):
    """Both sides go through the same text-for-speech rules (Whisper writes "22h", the voice said the words)."""
    from speech_text import for_speech
    text = unicodedata.normalize("NFKD", for_speech(text).lower())
    return re.findall(r"[a-z]+", "".join(c for c in text if not unicodedata.combining(c)))


def wer(reference, hypothesis):
    r, h = words(reference), words(hypothesis)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[:], i
        for j in range(1, len(h) + 1):
            d[j] = min(prev[j] + 1, d[j - 1] + 1, prev[j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(h)] / max(1, len(r))


def to16k(pcm, sr=24000):
    from scipy.signal import resample_poly
    return resample_poly(pcm, 16000, sr).astype(np.float32)


class Transcriber:
    def __init__(self, model="small"):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def __call__(self, pcm, sr=24000):
        segments, _ = self.model.transcribe(to16k(pcm, sr), language="fr", beam_size=5)
        return " ".join(s.text.strip() for s in segments)


class SpeakerEmbedder:
    def __init__(self, onnx_path):
        import onnxruntime as ort
        self.session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])

    def __call__(self, pcm, sr=24000):
        import kaldi_native_fbank as knf
        opts = knf.FbankOptions()
        opts.frame_opts.dither = 0
        opts.frame_opts.samp_freq = 16000
        opts.mel_opts.num_bins = 80
        fb = knf.OnlineFbank(opts)
        fb.accept_waveform(16000, (to16k(pcm, sr) * 32768).tolist())
        fb.input_finished()
        x = np.stack([fb.get_frame(i) for i in range(fb.num_frames_ready)])
        x = x - x.mean(axis=0)
        e = self.session.run(None, {self.session.get_inputs()[0].name: x[None].astype(np.float32)})[0][0]
        return e / np.linalg.norm(e)


def originality(embed, timbre_pcm, source_pcms):
    """Cosine similarity of the timbre with each source speaker; original if all are below ORIGINALITY_MAX."""
    e = embed(timbre_pcm)
    sims = {name: round(float(e @ embed(pcm)), 3) for name, pcm in source_pcms.items()}
    closest = max(sims, key=sims.get)
    return {"similarities": sims, "closest": closest, "max": sims[closest], "threshold": ORIGINALITY_MAX,
            "original": sims[closest] < ORIGINALITY_MAX}
