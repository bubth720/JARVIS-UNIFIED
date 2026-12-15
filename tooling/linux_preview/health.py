"""jarvis-health (GENESIS 1.1 lot 3): health documents (contracts/v1/health-status) and automatic guards.

Guards (pure code, applied every 5 minutes by jarvis-health.timer):
- disk nearly full  -> missions paused (control paused=1, paused_by=disk_full); resumed automatically only
                       when the disk recovers AND the pause was the guard's own (never an owner pause);
- CPU too hot       -> training paused (control learning_hold=thermal); released below the hysteresis.
The documents carry codes and booleans only (details_logged is always false).
"""
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "autonomy"))
import arbiter  # noqa: E402

DISK_MIN_FREE = 5 * 1024 ** 3          # below 5 GiB free: pause missions
DISK_RESUME_FREE = 8 * 1024 ** 3       # hysteresis
TEMP_HOLD = 85.0
TEMP_RELEASE = 75.0


def doc(module, state, reason, resident=None, heavy=None, qualified=None, now=None):
    return {"contract_version": "1.0.0", "module_id": module, "state": state,
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now)),
            "reason_code": reason,
            "diagnostic": {"model_resident": resident, "active_heavy_work": heavy, "qualified_hardware": qualified,
                           "details_logged": False}}


def llm_alive(root, timeout=2.0):
    path = Path(root) / "run" / "llm.sock"
    if not path.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(path))
        return True
    except OSError:
        return False


def qualified(root):
    """True only once the owner recorded the tower qualification (QUALIFICATION-TOUR.md checklist)."""
    return (Path(root) / "state" / "tower-qualified.json").exists() or None


def check(root, free_bytes=None, temperature=None, llm=None, now=None):
    root = Path(root)
    free = shutil.disk_usage(root).free if free_bytes is None else free_bytes
    temp = arbiter.cpu_temperature() if temperature is None else temperature
    heavy = arbiter.holder(root) is not None
    alive = llm_alive(root) if llm is None else llm
    degraded = (root / "run" / "llm-degraded").exists()
    q = qualified(root)
    docs = []
    if not alive:
        docs.append(doc("llm", "unavailable", "MODULE_ABSENT", False, heavy, q, now))
    elif degraded:
        docs.append(doc("llm", "degraded", "INSUFFICIENT_RESOURCES", True, heavy, q, now))
    else:
        docs.append(doc("llm", "available", "OK", True, heavy, q, now))
    if free < DISK_MIN_FREE or (temp is not None and temp >= TEMP_HOLD):
        overall = doc("unified", "degraded", "INSUFFICIENT_RESOURCES", alive, heavy, q, now)
    elif not alive:
        overall = doc("unified", "degraded", "MODULE_ABSENT", alive, heavy, q, now)
    elif degraded:
        overall = doc("unified", "degraded", "INSUFFICIENT_RESOURCES", alive, heavy, q, now)
    else:
        overall = doc("unified", "available", "OK", alive, heavy, q, now)
    docs.append(overall)
    return docs, {"free_bytes": free, "temperature": temp}


def guard(db, measures, now=None):
    from missions import get_control, set_control, transaction, log
    actions = []
    free, temp = measures["free_bytes"], measures["temperature"]
    if free < DISK_MIN_FREE and get_control(db, "paused") != "1":
        set_control(db, "paused", "1", now)
        set_control(db, "paused_by", "disk_full", now)
        actions.append("missions_paused_disk_full")
    elif free >= DISK_RESUME_FREE and get_control(db, "paused_by") == "disk_full":
        with transaction(db):
            db.execute("DELETE FROM control WHERE key IN ('paused','paused_by')")
            log(db, "control_resumed_disk_ok", now=now)
        actions.append("missions_resumed_disk_ok")
    if temp is not None and temp >= TEMP_HOLD and get_control(db, "learning_hold") != "thermal":
        set_control(db, "learning_hold", "thermal", now)
        actions.append("training_paused_thermal")
    elif temp is not None and temp <= TEMP_RELEASE and get_control(db, "learning_hold") == "thermal":
        with transaction(db):
            db.execute("DELETE FROM control WHERE key='learning_hold'")
            log(db, "learning_hold_released", now=now)
        actions.append("training_resumed")
    return actions


def write_status(root, docs, actions):
    run = Path(root) / "run"
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = run / "health.json.tmp"
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"documents": docs, "actions": actions}, fh, indent=1)
    os.replace(tmp, run / "health.json")


def main():
    from missions import connect
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    docs, measures = check(root)
    actions = []
    db_path = root / "state" / "missions.sqlite3"
    if db_path.exists():
        with connect(db_path) as db:
            actions = guard(db, measures)
    write_status(root, docs, actions)
    print(json.dumps({"documents": docs, "actions": actions}, ensure_ascii=False))
    return 0 if docs[-1]["state"] == "available" else 1


if __name__ == "__main__":
    sys.exit(main())
