"""Explicit, separate download of a pinned student (GENESIS rule 3). Never called by a service.

  python3 fetch_student.py 1.7b /home/<user>/.local/share/jarvis/models/hf/1.7b
Each file is fetched from the pinned Hugging Face revision and checked against its SHA-256 before it is kept.
"""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

STUDENTS = json.loads((Path(__file__).resolve().parent / "students.json").read_text(encoding="utf-8"))


def fetch(key, dest):
    spec = STUDENTS["students"][key]
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, meta in spec["files"].items():
        path = dest / name
        if path.exists() and path.stat().st_size == meta["bytes"]:
            continue
        url = f"https://huggingface.co/{spec['hf_repo']}/resolve/{spec['revision']}/{name}"
        tmp = path.with_name(name + ".part")
        h = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as src, open(tmp, "wb") as out:
            for block in iter(lambda: src.read(1 << 20), b""):
                h.update(block)
                out.write(block)
        if h.hexdigest() != meta["sha256"] or tmp.stat().st_size != meta["bytes"]:
            tmp.unlink()
            raise SystemExit(f"Empreinte différente pour {name} : fichier rejeté.")
        tmp.rename(path)
    print(json.dumps({"student": key, "revision": spec["revision"], "dir": str(dest)}))


if __name__ == "__main__":
    fetch(sys.argv[1], sys.argv[2])
