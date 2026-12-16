"""GENESIS 1.2 lot V, step 1: Pandore's emotion palette (private, on the tower only).

One Pocket TTS voice profile per emotion, each made by the owner from his own recording with the JARVIS-VOICE
prototype (prepare -> export --authorized --reviewed). This file stores only which profile id speaks which
emotion and the SHA-256 of the clip it came from: never the audio, never a path inside a Git checkout.

Stored at $R/state/voice/palette.json (0600, folder 0700). Rule 4 of the mission: recordings, voice profiles,
fine-tuned models and generated audio never go to Git, to a log or to public evidence.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pandore"))
from pandore import DEFAULT_EMOTION, EMOTIONS  # noqa: E402

SCHEMA = "jarvis.pandore-palette/1"
VARIANTS = ("french", "french_24l")       # french_24l: Pocket TTS variant to try (lot V step 1)
PROFILE = re.compile(r"[A-Za-z0-9_-]{1,64}")


class PaletteError(ValueError):
    pass


def path(root):
    return Path(root) / "state" / "voice" / "palette.json"


def inside_git(p):
    """True if p is inside a Git work tree (the palette and any voice data must stay out of every checkout)."""
    p = Path(p).resolve()
    probe = p if p.is_dir() else p.parent
    while not probe.exists():
        probe = probe.parent
    out = subprocess.run(["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
                         capture_output=True, text=True)
    return out.returncode == 0 and out.stdout.strip() == "true"


def empty():
    return {"schema": SCHEMA, "engine": "pocket", "model_variant": "french", "profiles": {}}


def load(root):
    p = path(root)
    if not p.exists():
        return empty()
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or data.get("model_variant") not in VARIANTS:
        raise PaletteError("Palette illisible ou d'un autre format.")
    for emotion, entry in data["profiles"].items():
        if emotion not in EMOTIONS or not PROFILE.fullmatch(entry.get("profile_id", "")) or not entry.get("authorized"):
            raise PaletteError(f"Entrée de palette invalide : {emotion}.")
    return data


def save(root, data):
    p = path(root)
    if inside_git(p.parent if p.parent.exists() else p.parent.parent):
        raise PaletteError("La palette ne doit jamais se trouver dans un dépôt Git.")
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(p.parent, 0o700)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def set_profile(root, emotion, profile_id, clip_sha256, authorized, now=None):
    if not authorized:
        raise PaletteError("Seuls les enregistrements dont tu déclares avoir les droits (--authorized).")
    if emotion not in EMOTIONS:
        raise PaletteError("Émotion inconnue : " + ", ".join(EMOTIONS))
    if not PROFILE.fullmatch(profile_id) or not re.fullmatch(r"[0-9a-f]{64}", clip_sha256):
        raise PaletteError("Identifiant de profil ou empreinte du clip invalide.")
    data = load(root)
    data["profiles"][emotion] = {"profile_id": profile_id, "clip_sha256": clip_sha256, "authorized": True,
                                 "added_at": int(time.time()) if now is None else now}
    save(root, data)
    return data


def set_variant(root, variant):
    if variant not in VARIANTS:
        raise PaletteError("Variante inconnue : " + ", ".join(VARIANTS))
    data = load(root)
    data["model_variant"] = variant
    save(root, data)
    return data


def profile_for(data, emotion, fallback=None):
    """Profile id for a sentence's emotion: that emotion, else calme, else the fallback (the base voice)."""
    for e in (emotion, DEFAULT_EMOTION):
        entry = data["profiles"].get(e)
        if entry:
            return entry["profile_id"], e
    return fallback, None


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Palette d'émotions de Pandore (privée, sur la tour).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    s = sub.add_parser("set")
    s.add_argument("emotion", choices=EMOTIONS)
    s.add_argument("profile_id")
    s.add_argument("--clip-sha256", required=True)
    s.add_argument("--authorized", action="store_true")
    v = sub.add_parser("variant")
    v.add_argument("name", choices=VARIANTS)
    args = parser.parse_args(argv)
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    try:
        if args.cmd == "set":
            data = set_profile(root, args.emotion, args.profile_id, args.clip_sha256, args.authorized)
        elif args.cmd == "variant":
            data = set_variant(root, args.name)
        else:
            data = load(root)
    except PaletteError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps({"model_variant": data["model_variant"],
                      "emotions": {e: data["profiles"].get(e, {}).get("profile_id") for e in EMOTIONS}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
