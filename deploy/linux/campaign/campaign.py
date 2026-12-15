"""Endurance and fault campaigns for the tower (GENESIS 1.1 lot 3). Nothing here is declared done by itself:
each campaign writes a JSON evidence file that the owner reviews (CAMPAGNE-ENDURANCE.md).

  snapshot  OUT.json            before a power cut: integrity, mission counts, journal position, unit states
  verify    BEFORE.json OUT.json after reboot: nothing lost, interrupted missions recovered, units back
  kill9     OUT.json            kill -9 a worker holding a mission, then prove recovery (no loss, no duplicate)
  endurance HOURS OUT.jsonl     sample health/resources every --interval s; summary on the last line
"""
import argparse
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

REPO_LINUX = Path(__file__).resolve().parents[3] / "tooling" / "linux_preview"


def root():
    return Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))


def code_dir():
    installed = root() / "current"
    return installed if (installed / "autonomy" / "missions.py").exists() else REPO_LINUX


def db_path():
    return root() / "state" / "missions.sqlite3"


def units():
    names = ("jarvis-llm.service", "jarvis-autonomy.timer", "jarvis-learning.timer", "jarvis-update.timer",
             "jarvis-health.timer", "jarvis-backup.timer")
    out = {}
    for n in names:
        try:
            r = subprocess.run(["systemctl", "--user", "is-active", n], capture_output=True, text=True, timeout=10)
            out[n] = r.stdout.strip() or "unknown"
        except (OSError, subprocess.TimeoutExpired):
            out[n] = "not_checked"            # no systemd here (container): never reported as active
    return out


def state_summary():
    with sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True) as db:
        return {"integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
                "schema": db.execute("PRAGMA user_version").fetchone()[0],
                "missions": dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state").fetchall()),
                "total": db.execute("SELECT count(*) FROM jobs").fetchone()[0],
                "memories": db.execute("SELECT count(*) FROM memories").fetchone()[0],
                "journal_seq": db.execute("SELECT COALESCE(max(seq),0) FROM journal").fetchone()[0]}


def snapshot(out):
    data = {"at": int(time.time()), "state": state_summary(), "units": units(), "boot_id": boot_id()}
    Path(out).write_text(json.dumps(data, indent=1))
    return data


def boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return None


def verify(before, out):
    b = json.loads(Path(before).read_text())
    now = state_summary()
    checks = {
        "rebooted": boot_id() != b["boot_id"],
        "integrity_ok": now["integrity"] == "ok",
        "no_mission_lost": now["total"] >= b["state"]["total"],
        "no_memory_lost": now["memories"] >= b["state"]["memories"],
        "journal_continues": now["journal_seq"] >= b["state"]["journal_seq"],
        "nothing_left_running": now["missions"].get("running", 0) == 0,
        "units_back": all(v == "active" for v in units().values()),
    }
    result = {"before": b, "after": now, "checks": checks, "passed": all(checks.values())}
    Path(out).write_text(json.dumps(result, indent=1))
    return result


def kill9(out, fast=False):
    """Real SIGKILL of a real worker process that has claimed a mission and not finished it."""
    sys.path.insert(0, str(code_dir() / "autonomy"))
    import missions as m
    child = subprocess.Popen([sys.executable, "-c", (
        "import sys, time; sys.path.insert(0, %r); import missions as m\n"
        "with m.connect(%r) as db:\n"
        "    row = m.claim(db, kinds=('extractive_fiche_v1','skill_run_v1'))\n"
        "    print(row['id'] if row else '', flush=True)\n"
        "    time.sleep(600)\n") % (str(code_dir() / "autonomy"), str(db_path()))],
        stdout=subprocess.PIPE, text=True)
    job = child.stdout.readline().strip()
    if not job:
        child.kill()
        raise SystemExit("Aucune mission en file : planifiez-en une avant la campagne.")
    os.kill(child.pid, signal.SIGKILL)
    child.wait()
    with m.connect(db_path()) as db:
        state_after_kill = m.status(db, job)["state"]
        if fast:   # container acceleration only: let the 60 s lease expire immediately (recorded in the evidence)
            db.execute("UPDATE jobs SET lease_seconds=0 WHERE id=? AND state='running'", (job,))
        else:
            time.sleep(m.LEASE_SECONDS + 2)
    worker = subprocess.run([sys.executable, "-B", str(code_dir() / "autonomy" / "fiche_queue.py"), "--db",
                             str(db_path()), "run", "--seconds", "5"], capture_output=True, text=True, timeout=120)
    with m.connect(db_path()) as db:
        final = m.status(db, job)
        dup = db.execute("SELECT count(*) FROM jobs WHERE id=?", (job,)).fetchone()[0]
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    result = {"job": job, "after_kill": state_after_kill, "final": final["state"], "attempts": final["attempts"],
              "duplicates": dup - 1, "integrity": integrity, "accelerated_lease": fast,
              "worker_rc": worker.returncode,
              "passed": state_after_kill == "running" and final["state"] == "done" and dup == 1 and integrity == "ok"}
    Path(out).write_text(json.dumps(result, indent=1))
    return result


def rss_of(pattern):
    total = 0
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if pattern in (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore"):
                for line in (proc / "status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        total += int(line.split()[1]) * 1024
        except OSError:
            continue
    return total


def endurance(hours, out, interval=300, probe=False, seconds=None):
    sys.path.insert(0, str(code_dir()))
    import health
    import llm_server
    end = time.time() + (seconds if seconds is not None else hours * 3600)
    samples, failures = [], 0
    with open(out, "a", encoding="utf-8") as fh:
        while time.time() < end:
            docs, measures = health.check(root())
            sample = {"t": int(time.time()), "unified": docs[-1]["state"], "llm": docs[0]["state"],
                      "free_bytes": measures["free_bytes"], "temp_c": measures["temperature"],
                      "llm_rss": rss_of("llm_server.py") + rss_of("LinuxConversation"),
                      "load1": os.getloadavg()[0]}
            if probe and docs[0]["state"] != "unavailable":
                start = time.time()
                try:
                    reply = llm_server.ask(root(), "Réponds par OK.", timeout=120)
                    sample["probe_s"] = round(time.time() - start, 2)
                    sample["probe_ok"] = "answer" in reply
                except OSError:
                    sample["probe_ok"] = False
            failures += sample["unified"] != "available" or sample.get("probe_ok") is False
            samples.append(sample)
            fh.write(json.dumps(sample) + "\n")
            fh.flush()
            time.sleep(max(0, min(interval, end - time.time())))
        rss = [s["llm_rss"] for s in samples if s["llm_rss"]]
        temps = [s["temp_c"] for s in samples if s["temp_c"] is not None]
        summary = {"summary": True, "hours_planned": hours, "samples": len(samples), "not_available": failures,
                   "llm_rss_first": rss[0] if rss else None, "llm_rss_last": rss[-1] if rss else None,
                   "temp_max_c": max(temps) if temps else None,
                   "complete": seconds is None and len(samples) >= max(1, int(hours * 3600 / interval) - 1)}
        fh.write(json.dumps(summary) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("snapshot").add_argument("out")
    x = sub.add_parser("verify"); x.add_argument("before"); x.add_argument("out")
    x = sub.add_parser("kill9"); x.add_argument("out"); x.add_argument("--fast", action="store_true")
    x = sub.add_parser("endurance"); x.add_argument("hours", type=float, choices=(24, 72, 168)); x.add_argument("out")
    x.add_argument("--interval", type=int, default=300); x.add_argument("--probe", action="store_true")
    x.add_argument("--seconds", type=int, help="test only: shortened run, never marked complete")
    a = p.parse_args()
    if a.cmd == "snapshot":
        r = snapshot(a.out)
    elif a.cmd == "verify":
        r = verify(a.before, a.out)
    elif a.cmd == "kill9":
        r = kill9(a.out, a.fast)
    else:
        r = endurance(a.hours, a.out, a.interval, a.probe, a.seconds)
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("passed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
