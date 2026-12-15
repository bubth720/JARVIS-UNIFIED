"""One-purpose private JARVIS queue: generate an extractive fiche from a local ZIM."""
import argparse
import json
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import time
import unicodedata

from missions import (  # noqa: F401  (re-exported: the queue API is the mission engine)
    MAX_ACTIVE, MAX_ATTEMPTS, LEASE_SECONDS, QueueError, add_mission, backup_to, claim, connect, create_objective,
    decide_approval, details, disable_trigger, emergency_stop, encode, finish, grant, journal, mission_id,
    objective_status, open_private, overview, pause, restore, resume, retention_apply, retention_preview, revoke,
    set_objective_state, status, tick, transaction, worker_lock, add_trigger, verify_backup,
)

CLI = Path(__file__).resolve().parents[1] / "kiwix_search.py"
CHILD_SECONDS = 25
KIND = "extractive_fiche_v1"
MAX_JOBS = MAX_ACTIVE


def identity(path):
    data = path.stat()
    if path.suffix.casefold() != ".zim" or not stat.S_ISREG(data.st_mode):
        raise QueueError("La tâche accepte uniquement une archive .zim locale.")
    return encode([data.st_dev, data.st_ino, data.st_size, data.st_mtime_ns])


def parse_query(raw):
    if not raw or len(raw) > 512:
        raise QueueError("La requête est vide ou dépasse 512 octets.")
    query = raw.decode("utf-8").strip()
    if not query or any(unicodedata.category(c).startswith("C") for c in query):
        raise QueueError("La requête doit tenir sur une ligne UTF-8.")
    return query


def enqueue(db, path, raw, priority=50, objective=None, deadline=None):
    query = parse_query(raw)
    path = path.resolve(strict=True)
    return add_mission(db, KIND, str(path), identity(path), query, priority=priority, objective=objective,
                       deadline=deadline)


def schedule(db, path, raw, interval_seconds, objective=None):
    path = path.resolve(strict=True)
    return add_trigger(db, KIND, str(path), identity(path), parse_query(raw), interval_seconds, objective)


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


# Other mission kinds are handled by their own module (GENESIS 1.1): (folder, module, function).
HANDLERS = {"skill_run_v1": ("skills", "skills", "execute")}   # learning kinds: learning/loop.py (own service)


def dispatch(db, row, state_dir):
    folder, module, function = HANDLERS[row["kind"]]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / folder))
    return getattr(__import__(module), function)(db, row, state_dir)


def once(db, path):
    with worker_lock(path) as fd:
        return {"state": "worker_busy"} if fd is None else execute_one(db, fd, Path(path).parent)


AUTONOMY_KINDS = (KIND, "skill_run_v1")       # learning missions run in jarvis-learning.service, not here


def execute_one(db, lock_fd, state_dir=None):
    row = claim(db, kinds=AUTONOMY_KINDS)
    if row is None:
        return {"state": "idle"}
    if row["kind"] in HANDLERS and state_dir is not None:
        return {"id": row["id"], "attempt": row["attempts"], "state": dispatch(db, row, state_dir)}
    if row["kind"] != KIND:
        return {"id": row["id"], "attempt": row["attempts"], "state": finish(db, row, error="no_handler", retry=False)}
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    subs = parser.add_subparsers(dest="action", required=True)
    cmd = subs.add_parser("enqueue")
    cmd.add_argument("--zim", type=Path, required=True)
    cmd.add_argument("--priority", type=int, default=50, choices=range(0, 101), metavar="0..100")
    cmd.add_argument("--objective")
    cmd.add_argument("--deadline-seconds", type=int, metavar="SECONDS")
    subs.add_parser("once")
    cmd = subs.add_parser("run")
    cmd.add_argument("--seconds", type=int, default=60, metavar="1..300")
    cmd = subs.add_parser("status")
    cmd.add_argument("id")
    # Supervision (GENESIS §4, §15): everything below is an owner command; no mission handler can call it.
    subs.add_parser("overview")
    cmd = subs.add_parser("journal")
    cmd.add_argument("--limit", type=int, default=50, choices=range(1, 501), metavar="1..500")
    subs.add_parser("pause")
    subs.add_parser("stop")
    subs.add_parser("resume")
    cmd = subs.add_parser("grant")
    cmd.add_argument("--kind", default=KIND)
    cmd.add_argument("--level", type=int, default=0)
    cmd.add_argument("--days", type=int, required=True)
    cmd = subs.add_parser("revoke")
    cmd.add_argument("--kind", default=KIND)
    for name in ("approve", "refuse"):
        subs.add_parser(name).add_argument("id")
    cmd = subs.add_parser("objective-add")
    cmd.add_argument("description")
    cmd.add_argument("--priority", type=int, default=50, choices=range(0, 101), metavar="0..100")
    cmd.add_argument("--budget", type=int, default=20, choices=range(1, 1001), metavar="1..1000")
    cmd.add_argument("--success-done", type=int)
    cmd.add_argument("--stop-failed", type=int)
    cmd.add_argument("--parent")
    cmd = subs.add_parser("objective")
    cmd.add_argument("id")
    cmd.add_argument("--set", choices=("active", "paused", "achieved", "stopped"))
    cmd = subs.add_parser("schedule")
    cmd.add_argument("--zim", type=Path, required=True)
    cmd.add_argument("--every-hours", type=int, required=True, choices=range(1, 24 * 31 + 1), metavar="1..744")
    cmd.add_argument("--objective")
    cmd = subs.add_parser("unschedule")
    cmd.add_argument("id")
    subs.add_parser("tick")
    cmd = subs.add_parser("retention")
    cmd.add_argument("--older-than-days", type=int, required=True)
    cmd.add_argument("--confirm")
    cmd = subs.add_parser("backup")
    cmd.add_argument("--to", type=Path, required=True)
    cmd = subs.add_parser("restore")
    cmd.add_argument("--from", dest="source", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run" and not 1 <= args.seconds <= 300:
        parser.error("--seconds doit être compris entre 1 et 300")
    try:
        if args.action == "restore":
            print(encode(restore(args.db, args.source)))
            return 0
        with connect(args.db) as db:
            a = args.action
            if a == "enqueue":
                deadline = int(time.time()) + args.deadline_seconds if args.deadline_seconds else None
                result = {"id": enqueue(db, args.zim, sys.stdin.buffer.read(513), args.priority, args.objective, deadline)}
            elif a == "once":
                result = once(db, args.db)
            elif a == "run":
                result = run_bounded(db, args.db, args.seconds)
            elif a == "status":
                result = details(db, args.id)
            elif a == "overview":
                result = overview(db)
            elif a == "journal":
                result = journal(db, args.limit)
            elif a in ("pause", "stop", "resume"):
                {"pause": pause, "stop": emergency_stop, "resume": resume}[a](db)
                result = {"autonomy": overview(db)["autonomy"]}
            elif a == "grant":
                grant(db, args.kind, args.level, args.days)
                result = {"granted": args.kind, "level": args.level, "days": args.days}
            elif a == "revoke":
                revoke(db, args.kind)
                result = {"revoked": args.kind}
            elif a in ("approve", "refuse"):
                decide_approval(db, args.id, a == "approve")
                result = details(db, args.id)
            elif a == "objective-add":
                result = {"objective": create_objective(db, args.description, args.priority, args.budget,
                                                        success_done=args.success_done, stop_failed=args.stop_failed,
                                                        parent=args.parent)}
            elif a == "objective":
                if args.set:
                    set_objective_state(db, args.id, args.set)
                result = objective_status(db, args.id)
            elif a == "schedule":
                result = {"trigger": schedule(db, args.zim, sys.stdin.buffer.read(513), args.every_hours * 3600, args.objective)}
            elif a == "unschedule":
                disable_trigger(db, args.id)
                result = {"disabled": args.id}
            elif a == "tick":
                result = tick(db)
            elif a == "retention":
                result = retention_preview(db, args.older_than_days)
                if args.confirm:
                    result = retention_apply(db, args.older_than_days, args.confirm)
            else:
                result = backup_to(db, args.to)
        print(encode(result))
        return 0
    except QueueError as error:
        print(f"JARVIS Autonomie : {error}", file=sys.stderr)
    except (OSError, sqlite3.Error, UnicodeError):
        print("JARVIS Autonomie : base ou archive inaccessible, ou entrée invalide.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
