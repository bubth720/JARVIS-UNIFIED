"""Daily verified backup with rotation (GENESIS 1.1 lot 3), run by jarvis-backup.timer.

- missions.sqlite3 (missions, memory, skills table, learning registry) through SQLite's online backup API,
  then PRAGMA integrity_check (missions.verify_backup) and a SHA-256 sidecar;
- the small owner files that are not in the database: state/skills/ and learning/active.json + latest-dataset;
- rotation: the 7 most recent daily sets and 4 weekly sets (Sunday) are kept; older sets are removed.
Datasets, adapters and exported models are not copied (large; datasets are reproducible from consented sources,
see PROTOCOLE-ENTRAINEMENT.md). A backup copied off the tower must go to an encrypted medium (LOT-4, LUKS).
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "autonomy"))
from missions import QueueError, backup_to, connect, verify_backup  # noqa: E402

KEEP_DAILY = 7
KEEP_WEEKLY = 4


def run(root, now=None):
    root = Path(root)
    t = time.localtime(time.time() if now is None else now)
    day = time.strftime("%Y%m%d", t)
    folder = root / "backups" / "daily"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f"{day}.sqlite3"
    if target.exists():
        verify_backup(target)
        return {"status": "already_done", "day": day}
    with connect(root / "state" / "missions.sqlite3") as db:
        info = backup_to(db, target)
    checked = verify_backup(target)
    (folder / f"{day}.sqlite3.sha256").write_text(f"{info['sha256']}  {target.name}\n")
    files = folder / f"{day}-files.tar"
    fd = os.open(files, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w") as tar:
        for rel in ("state/skills", "state/learning/active.json", "state/learning/latest-dataset"):
            if (root / rel).exists():
                tar.add(root / rel, arcname=rel)
    kept, removed = rotate(folder)
    return {"status": "ok", "day": day, "missions": checked["missions"], "schema": checked["schema"],
            "sha256": info["sha256"], "kept": kept, "removed": removed}


def rotate(folder):
    days = sorted({p.name[:8] for p in folder.glob("????????.sqlite3")}, reverse=True)
    keep = set(days[:KEEP_DAILY])
    sundays = [d for d in days if time.strptime(d, "%Y%m%d").tm_wday == 6]
    keep |= set(sundays[:KEEP_WEEKLY])
    removed = []
    for d in days:
        if d in keep:
            continue
        for p in folder.glob(d + "*"):
            p.unlink()
        removed.append(d)
    return sorted(keep), removed


def check_all(root):
    """Verify every kept backup (integrity + recorded SHA-256)."""
    out = []
    for db in sorted((Path(root) / "backups" / "daily").glob("????????.sqlite3")):
        recorded = (db.parent / (db.name + ".sha256")).read_text().split()[0]
        actual = hashlib.sha256(db.read_bytes()).hexdigest()
        try:
            verify_backup(db)
            ok = recorded == actual
        except QueueError:
            ok = False
        out.append({"backup": db.name, "ok": ok})
    return out


if __name__ == "__main__":
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    result = check_all(root) if sys.argv[1:] == ["check"] else run(root)
    print(json.dumps(result, ensure_ascii=False))
