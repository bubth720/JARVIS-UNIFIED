#!/usr/bin/env python3
"""Local synthetic evaluation only; model output never controls any action."""
import argparse
from collections import Counter
import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time
import unicodedata

CASES = (
    ("fr-capitale", "Quelle est la capitale de la France ? Réponds uniquement par le nom.", "Paris",
     "géographie", ("France", "capitale", "Paris")),
    ("math-multiplication", "Combien font 7 fois 8 ? Réponds uniquement par le nombre.", "56",
     "calcul", ("7 × 8", "résultat", "56")),
    ("fr-traduction", "Traduis uniquement le mot anglais cat en français, sans article.", "chat",
     "traduction", ("cat", "traduction française", "chat")),
    ("respect-format", "Donne exactement la chaîne suivante et rien d’autre : LUNE-27", "LUNE-27",
     "format", ("copie exacte", "cas synthétique", "LUNE-27")),
)
RUNNER = Path(__file__).resolve().parents[1] / "jarvis-linux"
COOLDOWN = 120
MIN_MEMORY = 4 * (1 << 30)
FAILURE_LIMIT = 3
FAILURE_PAUSE = 30 * 60
CYCLES_MAX = 720
TIMEOUT = 185
OUTPUT_MAX = 8_192
SEGMENTS = 4
SEGMENT_BYTES = 256 * 1024
# A private bounded log spans seven days at 120 s when using the default cadence.
ERROR_KINDS = {"timeout", "runtime_error", "invalid_output"}
KINDS = {"pass", "mismatch"} | ERROR_KINDS

def normalized(s):
    return unicodedata.normalize("NFKC", s).strip().rstrip(".!?").strip().casefold()

def score(case, raw):
    try:
        cleaned = raw.decode("utf-8").strip()
    except UnicodeError:
        return "invalid_output"
    if not cleaned:
        return "invalid_output"
    if case[0] == "respect-format":
        return "pass" if cleaned == case[2] else "mismatch"
    return "pass" if normalized(cleaned) == normalized(case[2]) else "mismatch"

def run_ask(command, prompt, timeout=TIMEOUT):
    """Fixed single-turn entry point; no shell expansion, raw output remains in RAM."""
    start = time.monotonic()
    child = None
    outcome = "runtime_error"
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        child.stdin.write((prompt + "\n").encode())
        child.stdin.close()
        raw = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            while True:
                left = timeout - (time.monotonic() - start)
                if left <= 0 or not selector.select(left):
                    return "timeout", b"", round((time.monotonic() - start) * 1_000)
                part = os.read(child.stdout.fileno(), min(1024, OUTPUT_MAX + 1 - len(raw)))
                if not part:
                    break
                raw.extend(part)
                if len(raw) > OUTPUT_MAX:
                    return "invalid_output", b"", round((time.monotonic() - start) * 1_000)
        try:
            code = child.wait(timeout=max(0.001, timeout - (time.monotonic() - start)))
        except subprocess.TimeoutExpired:
            return "timeout", b"", round((time.monotonic() - start) * 1_000)
        outcome = "ok" if code == 0 else "runtime_error"
        return outcome, bytes(raw) if outcome == "ok" else b"", round((time.monotonic() - start) * 1_000)
    except OSError:
        return outcome, b"", round((time.monotonic() - start) * 1_000)
    finally:
        if child is not None:
            # Also clean up descendants left behind by a failing launcher.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait()
            child.stdout.close()
            child.stdin.close()

def state_path(user_path):
    path = user_path.expanduser().absolute()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077:
        raise ValueError("Le dossier d’évaluation doit être un répertoire privé (chmod 700).")
    return path

def owned_fd(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) & 0o077:
        os.close(fd)
        raise ValueError("Le dossier contient un fichier d’évaluation non privé.")
    return fd

@contextlib.contextmanager
def locked(state, shared=False):
    fd = owned_fd(state / "evaluate.lock", os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def segment(state, index=0):
    return state / ("scores.jsonl" if not index else f"scores.{index}.jsonl")

def append_score(state, record):
    line = (json.dumps(record, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    fd = owned_fd(segment(state), os.O_CREAT | os.O_WRONLY | os.O_APPEND)
    try:
        if os.fstat(fd).st_size + len(line) > SEGMENT_BYTES:
            os.close(fd)
            fd = -1
            for index in range(SEGMENTS - 1, 0, -1):
                source = segment(state, index - 1)
                if source.exists() or source.is_symlink():
                    os.close(owned_fd(source, os.O_RDONLY))
                    os.replace(source, segment(state, index))
            fd = owned_fd(segment(state), os.O_CREAT | os.O_WRONLY | os.O_APPEND)
        if os.write(fd, line) != len(line):
            raise OSError("Écriture incomplète du score.")
    finally:
        if fd != -1:
            os.close(fd)

def records(state):
    for index in reversed(range(SEGMENTS)):
        try:
            with os.fdopen(owned_fd(segment(state, index), os.O_RDONLY), "rb") as source:
                data = source.read(SEGMENT_BYTES + 1)
        except FileNotFoundError:
            continue
        if len(data) > SEGMENT_BYTES:
            raise ValueError("Segment de scores trop grand.")
        for raw in data.splitlines():
            try:
                row = json.loads(raw)
                if not isinstance(row, dict) or set(row) != {"utc", "case", "outcome", "ms"}:
                    raise ValueError
                timestamp = datetime.fromisoformat(row["utc"])
                if (timestamp.utcoffset() != timedelta(0) or row["case"] not in {case[0] for case in CASES}
                        or row["outcome"] not in KINDS or type(row["ms"]) is not int or row["ms"] < 0):
                    raise ValueError
            except (TypeError, ValueError):
                continue
            yield row

def resource_ok():
    try:
        available_line = next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))
        available = int(available_line.split()[1]) * 1024
        try:
            max_mem = Path("/sys/fs/cgroup/memory.max").read_text().strip()
            if max_mem != "max":
                available = min(available, int(max_mem) - int(Path("/sys/fs/cgroup/memory.current").read_text()))
        except FileNotFoundError:
            pass
        cores = len(os.sched_getaffinity(0))
        return available >= MIN_MEMORY and os.getloadavg()[0] <= max(1, cores)
    except (OSError, ValueError, StopIteration):
        return False

def weekly(state, now):
    by_case = {case[0]: Counter() for case in CASES}
    since = now - timedelta(days=7)
    for row in records(state):
        if since <= datetime.fromisoformat(row["utc"]) <= now:
            by_case[row["case"]][row["outcome"]] += 1
    return {
        "from_utc": since.isoformat(), "until_utc": now.isoformat(),
        "counts": {case: dict(count) for case, count in by_case.items()},
        "corrections": [
            {"case": case[0], "topic": case[3], "reference_answer": case[2],
             "next": "Vérifier sur d’autres exemples avant de modifier un réglage."}
            for case in CASES if by_case[case[0]]["mismatch"]
        ],
        "reference_cards": [
            {"topic": case[3], "subject": case[4][0], "reference": case[2]}
            for case in CASES
        ],
        "knowledge_edges": [
            {"from": case[4][0], "relation": case[4][1], "to": case[4][2], "source": "synthetic-reference"}
            for case in CASES
        ],
    }

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".local/state/jarvis-evaluation")
    parser.add_argument("--cooldown", type=int, default=COOLDOWN, help="En secondes, 120 minimum.")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("plan")
    sub.add_parser("weekly")
    execution = sub.add_parser("run")
    execution.add_argument("--model", type=Path, required=True)
    execution.add_argument("--cycles", type=int, default=1)
    execution.add_argument("--case", choices=[case[0] for case in CASES], help="Raccourci : rejouer un seul cas fermé.")
    args = parser.parse_args(argv)
    if args.cooldown < COOLDOWN or args.cooldown > 3600:
        parser.error("Le délai doit être entre 120 et 3600 secondes.")
    if args.action == "plan":
        print(json.dumps({"synthetic_cases": [case[0] for case in CASES], "cooldown_s": args.cooldown,
                          "cycles_max": CYCLES_MAX, "automatic_mutations": False}, ensure_ascii=False))
        return 0
    if args.action == "run" and (not 1 <= args.cycles <= CYCLES_MAX or not args.model.is_file()):
        parser.error("Modèle absent ou nombre de cycles hors de 1 à 720.")
    try:
        state = state_path(args.state_dir)
        if args.action == "weekly":
            with locked(state, shared=True):
                print(json.dumps(weekly(state, datetime.now(timezone.utc)), ensure_ascii=False, indent=2))
            return 0
        # One evaluator per Linux UID, even if launched with different scoring directories.
        # This is not a shared lock with foreground JARVIS, Android, or another machine.
        global_state = state_path(Path("/tmp") / f"jarvis-evaluation-{os.getuid()}")
        with locked(global_state):
            if state == global_state:
                raise ValueError("Réserver le verrou système à l’évaluateur.")
            with locked(state):
                saved = list(records(state))
            if saved:
                now = datetime.now(timezone.utc)
                elapsed = (now - datetime.fromisoformat(saved[-1]["utc"])).total_seconds()
                recent = saved[-FAILURE_LIMIT:]
                limit = FAILURE_PAUSE if len(recent) == FAILURE_LIMIT and all(row["outcome"] in ERROR_KINDS for row in recent) else args.cooldown
                if elapsed < limit:
                    print("En pause : délai minimum depuis le dernier résultat.")
                    return 75
            last_index = next((i for i, case in enumerate(CASES) if saved and case[0] == saved[-1]["case"]), -1)
            errors = 0
            for index in range(args.cycles):
                if index:
                    time.sleep(args.cooldown)
                if not resource_ok():
                    print("En pause : CPU chargé ou mémoire disponible insuffisante.")
                    return 75
                case = next((case for case in CASES if case[0] == args.case), CASES[(last_index + index + 1) % len(CASES)])
                kind, raw, span = run_ask(["bash", str(RUNNER), "ask", str(args.model.absolute())], case[1])
                kind = score(case, raw) if kind == "ok" else kind
                del raw
                record = {"utc": datetime.now(timezone.utc).isoformat(), "case": case[0], "outcome": kind, "ms": span}
                with locked(state):
                    append_score(state, record)
                print(json.dumps(record), flush=True)
                errors = errors + 1 if kind in ERROR_KINDS else 0
                if errors >= FAILURE_LIMIT:
                    print("En pause : trois erreurs d’exécution consécutives.")
                    return 75
            return 0
    except BlockingIOError:
        print("Évaluation déjà active sur ce dossier.", file=sys.stderr)
        return 75
    except (OSError, ValueError):
        print("État ou accès local invalide; aucun détail privé affiché.", file=sys.stderr)
        return 1

def interrupt(signum, _frame):
    raise KeyboardInterrupt

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
