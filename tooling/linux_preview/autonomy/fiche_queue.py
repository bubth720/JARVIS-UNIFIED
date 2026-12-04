"""One-purpose private JARVIS queue: generate an extractive fiche from a local ZIM."""
import argparse
from contextlib import contextmanager, closing
import hashlib
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import time
import unicodedata
import uuid

CLI = Path(__file__).resolve().parents[1] / "kiwix_search.py"
MAX_ATTEMPTS = 3
LEASE_SECONDS = 60
CHILD_SECONDS = 25
MAX_JOBS = 1000
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, source TEXT NOT NULL, identity TEXT NOT NULL, query TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','running','done','failed')),
 attempts INTEGER NOT NULL DEFAULT 0, lease_seconds INTEGER, token TEXT,
 result TEXT, error TEXT
)
"""


class QueueError(Exception):
    pass


@contextmanager
def connect(path):
    # This database stores the volunteered query, archive path and excerpts.
    if path.parent.stat().st_mode & 0o077:
        raise QueueError("Le dossier de la base doit être privé (0700).")
    fd = open_private(path)
    os.close(fd)
    with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute(SCHEMA)
        yield db


def open_private(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        os.close(fd)
        raise QueueError("Le fichier d'état doit être privé (0600) et appartenir à l'opérateur.")
    return fd


@contextmanager
def worker_lock(path):
    fd = open_private(path.with_name(path.name + ".worker.lock"))
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield fd
    finally:
        os.close(fd)


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def identity(path):
    data = path.stat()
    if path.suffix.casefold() != ".zim" or not stat.S_ISREG(data.st_mode):
        raise QueueError("La tâche accepte uniquement une archive .zim locale.")
    return encode([data.st_dev, data.st_ino, data.st_size, data.st_mtime_ns])


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def enqueue(db, path, raw):
    if not raw or len(raw) > 512:
        raise QueueError("La requête est vide ou dépasse 512 octets.")
    query = raw.decode("utf-8").strip()
    if not query or any(unicodedata.category(c).startswith("C") for c in query):
        raise QueueError("La requête doit tenir sur une ligne UTF-8.")
    path = path.resolve(strict=True)
    file_identity = identity(path)
    job = hashlib.sha256(encode(["extractive_fiche_v1", str(path), file_identity, query]).encode()).hexdigest()
    with transaction(db):
        existing = db.execute("SELECT id FROM jobs WHERE id=?", (job,)).fetchone()
        if existing:
            return job
        if db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= MAX_JOBS:
            raise QueueError("File pleine (1 000 missions maximum par base).")
        db.execute("INSERT INTO jobs(id,source,identity,query) VALUES(?,?,?,?)", (job, str(path), file_identity, query))
    return job


def claim(db, now=None):
    now = int(time.time()) if now is None else now
    with transaction(db):
        db.execute(
            """UPDATE jobs SET state=CASE WHEN attempts >= ? THEN 'failed' ELSE 'queued' END,
               token=NULL,lease_seconds=NULL,error='interrupted' WHERE state='running' AND lease_seconds<=?""",
            (MAX_ATTEMPTS, now),
        )
        row = db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        db.execute(
            """UPDATE jobs SET state='running',attempts=attempts+1,token=?,lease_seconds=?
               WHERE id=?""", (token, now + LEASE_SECONDS, row["id"]),
        )
    return dict(row, token=token, attempts=row["attempts"] + 1)


def finish(db, row, result=None, error=None, retry=True, now=None):
    now = int(time.time()) if now is None else now
    state = "done" if error is None else ("queued" if retry and row["attempts"] < MAX_ATTEMPTS else "failed")
    with transaction(db):
        saved = db.execute(
            """UPDATE jobs SET state=?,result=?,error=?,token=NULL,lease_seconds=NULL
               WHERE id=? AND state='running' AND token=? AND lease_seconds>?""",
            (state, encode(result) if result is not None else None, error, row["id"], row["token"], now),
        )
    return state if saved.rowcount == 1 else "lease_lost"


def validate_sources(data):
    if not isinstance(data, dict) or data.get("status") not in {"ok", "no_extractable_results"}:
        raise ValueError("invalid result status")
    results = data.get("results")
    if not isinstance(results, list) or len(results) > 3 or bool(results) != (data["status"] == "ok"):
        raise ValueError("invalid list")
    for item in results:
        if not isinstance(item, dict):
            raise ValueError("invalid citation")
        for key, bound in (("title", 200), ("entry_path", 1024), ("excerpt", 480)):
            if not isinstance(item.get(key), str) or not 1 <= len(item[key]) <= bound:
                raise ValueError("invalid excerpt")
    for key, bound in (("archive", 255), ("archive_uuid", 64)):
        if not isinstance(data.get(key), str) or not 1 <= len(data[key]) <= bound:
            raise ValueError("invalid source identifier")
    return {
        "kind": "extractive_fiche_v1",
        "status": data["status"],
        "archive": data["archive"],
        "archive_uuid": data["archive_uuid"],
        "sources": [
            {"citation": index, "title": item["title"], "entry_path": item["entry_path"], "excerpt": item["excerpt"]}
            for index, item in enumerate(results, start=1)
        ],
    }


def once(db, path):
    with worker_lock(path) as fd:
        return {"state": "worker_busy"} if fd is None else execute_one(db, fd)


def execute_one(db, lock_fd):
    row = claim(db)
    if row is None:
        return {"state": "idle"}
    path = Path(row["source"])
    try:
        changed = identity(path) != row["identity"]
    except (OSError, QueueError):
        changed = True
    if changed:
        state = finish(db, row, error="archive_changed", retry=False)
    else:
        try:
            # Always the same read-only action. Untrusted input is bytes, not a command, argument list or instruction.
            child = subprocess.run(
                ["/usr/bin/timeout", "--kill-after=3s", f"{CHILD_SECONDS}s",
                 sys.executable, "-B", str(CLI), "--zim", str(path), "--limit", "3"],
                input=row["query"].encode(), capture_output=True, timeout=CHILD_SECONDS + 5,
                pass_fds=(lock_fd,), check=True,
            )
            if len(child.stdout) > 32768:
                raise ValueError("output limit")
            fiche = validate_sources(json.loads(child.stdout))
            if identity(path) != row["identity"]:
                state = finish(db, row, error="archive_changed", retry=False)
            else:
                state = finish(db, row, result=fiche)
        except (OSError, QueueError, ValueError, subprocess.SubprocessError):
            state = finish(db, row, error="knowledge_search_failed")
    return {"id": row["id"], "attempt": row["attempts"], "state": state}


def run_bounded(db, path, seconds):
    end = time.monotonic() + seconds
    handled = []
    while time.monotonic() < end and len(handled) < 10:
        outcome = once(db, path)
        if "id" in outcome:
            handled.append(outcome)
        remaining = end - time.monotonic()
        if remaining > 0:
            time.sleep(min(1, remaining))
    return {"state": "stopped", "missions": handled}


def status(db, job):
    row = db.execute("SELECT id,state,attempts,result,error FROM jobs WHERE id=?", (job,)).fetchone()
    if row is None:
        raise QueueError("Mission introuvable.")
    value = dict(row)
    if value["result"] is not None:
        value["result"] = json.loads(value["result"])
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    subs = parser.add_subparsers(dest="action", required=True)
    enqueue_cmd = subs.add_parser("enqueue")
    enqueue_cmd.add_argument("--zim", type=Path, required=True)
    subs.add_parser("once")
    loop_cmd = subs.add_parser("run")
    loop_cmd.add_argument("--seconds", type=int, default=60, metavar="1..300")
    status_cmd = subs.add_parser("status")
    status_cmd.add_argument("id")
    args = parser.parse_args()
    if args.action == "run" and not 1 <= args.seconds <= 300:
        parser.error("--seconds doit être compris entre 1 et 300")
    try:
        with connect(args.db) as db:
            if args.action == "enqueue":
                result = {"id": enqueue(db, args.zim, sys.stdin.buffer.read(513))}
            elif args.action == "once":
                result = once(db, args.db)
            elif args.action == "run":
                result = run_bounded(db, args.db, args.seconds)
            else:
                result = status(db, args.id)
        print(encode(result))
        return 0
    except QueueError as error:
        print(f"JARVIS Autonomie : {error}", file=sys.stderr)
    except (OSError, sqlite3.Error, UnicodeError):
        print("JARVIS Autonomie : base ou archive inaccessible, ou entrée invalide.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
