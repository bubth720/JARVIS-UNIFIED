"""GENESIS 1.2 lot V, step 2 (preparation only): a private fine-tuning set from the owner's own recordings.

- Only recordings the owner declares he has the rights to (--authorized), for private use.
- Input and output folders must be outside every Git checkout; the set is never logged, committed or uploaded.
- Each file is transcribed locally with whisper.cpp (model checked by SHA-256); the manifest lists relative audio
  names, transcript, duration and SHA-256. Nothing leaves the tower: GPU rental for the training itself needs the
  owner's written agreement with the amount (rule 6), and the candidate models' licences are re-read first.

Also: transcribe() is the tower's speech recognition with speed settings (greedy decoding, no timestamps,
threads, optional VAD), shared with the dictation skill's configuration.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from palette import inside_git  # noqa: E402

AUDIO = (".wav", ".flac", ".mp3", ".m4a", ".ogg")


class DatasetError(ValueError):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_model(model, digest):
    if not digest or sha256(model) != digest:
        raise DatasetError("Modèle Whisper différent de l'empreinte attendue.")


def transcribe(cli, model, audio, threads=6, vad_model=None):
    """whisper.cpp, speed settings: greedy (-bs 1 -bo 1), no timestamps, French, n threads, optional VAD."""
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [str(cli), "-m", str(model), "-f", str(audio), "-l", "fr", "-t", str(threads), "-bs", "1", "-bo", "1",
               "-nt", "-otxt", "-of", str(Path(tmp) / "t")]
        if vad_model:
            cmd += ["--vad", "-vm", str(vad_model)]
        child = subprocess.run(cmd, capture_output=True, timeout=1800)
        out = Path(tmp) / "t.txt"
        if child.returncode != 0 or not out.exists():
            raise DatasetError("Transcription refusée par whisper.cpp.")
        return out.read_text(encoding="utf-8", errors="replace").strip()


def duration(path):
    if path.suffix.casefold() != ".wav":
        return None
    try:
        with wave.open(str(path)) as w:
            return round(w.getnframes() / float(w.getframerate()), 3)
    except (wave.Error, EOFError):
        return None


def prepare(source, output, authorized, cli, model, model_sha256, eval_every=10, threads=6):
    if not authorized:
        raise DatasetError("Seuls les enregistrements dont tu déclares avoir les droits (--authorized).")
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    for p in (source, output):
        if inside_git(p):
            raise DatasetError("Les enregistrements et le jeu de données restent hors de tout dépôt Git.")
    if output.exists() and any(output.iterdir()):
        raise DatasetError("Dossier de sortie non vide : un nouveau dossier est requis.")
    check_model(model, model_sha256)
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(output, 0o700)
    rows = []
    for path in sorted(p for p in source.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.casefold() in AUDIO):
        text = transcribe(cli, model, path, threads)
        if not text:
            continue
        rows.append({"audio": path.name, "text": text, "seconds": duration(path), "sha256": sha256(path)})
    if not rows:
        raise DatasetError("Aucun enregistrement transcrit.")
    split = {"train": [r for i, r in enumerate(rows) if (i + 1) % eval_every],
             "eval": [r for i, r in enumerate(rows) if not (i + 1) % eval_every]}
    for name, items in split.items():
        fd = os.open(output / f"{name}.jsonl", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for r in items:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    info = {"schema": "jarvis.pandore-voice-dataset/1", "source_folder_sha256": hashlib.sha256(str(source).encode()).hexdigest(),
            "files": len(rows), "train": len(split["train"]), "eval": len(split["eval"]),
            "seconds": round(sum(r["seconds"] or 0 for r in rows), 1), "whisper_model_sha256": model_sha256,
            "authorized_by_owner": True, "private": True}
    fd = os.open(output / "dataset.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1)
    return {k: info[k] for k in ("files", "train", "eval", "seconds")}     # counts only, no content


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Jeu de données vocal privé de Pandore (préparation, hors Git).")
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--authorized", action="store_true")
    p.add_argument("--whisper-cli", required=True)
    p.add_argument("--whisper-model", required=True)
    p.add_argument("--whisper-sha256", required=True)
    p.add_argument("--threads", type=int, default=6)
    a = p.parse_args(argv)
    try:
        print(json.dumps(prepare(a.source, a.output, a.authorized, a.whisper_cli, a.whisper_model, a.whisper_sha256,
                                 threads=a.threads)))
    except DatasetError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
