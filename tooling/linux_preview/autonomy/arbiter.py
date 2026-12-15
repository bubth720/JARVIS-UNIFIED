"""Resource arbiter (GENESIS 1.1 lot 2): one heavy load at a time on the tower.

Heavy loads are model loading/inference bursts, LoRA training, GGUF export and endurance campaigns.
Each takes the same non-blocking lock; a busy arbiter means "skip now", never "wait and pile up".
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time


def lock_path(root=None):
    root = Path(root or os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    run = root / "run"
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    return run / "heavy.lock"


@contextmanager
def heavy(name, root=None):
    """Yield True when this process holds the heavy slot, False when another heavy load runs."""
    path = lock_path(root)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        os.ftruncate(fd, 0)
        os.write(fd, json.dumps({"holder": name, "pid": os.getpid(), "since": int(time.time())}).encode())
        try:
            yield True
        finally:
            os.ftruncate(fd, 0)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def holder(root=None):
    try:
        data = lock_path(root).read_text()
        return json.loads(data) if data else None
    except (OSError, ValueError):
        return None


def cpu_temperature():
    """Highest CPU package temperature in °C (k10temp/coretemp/thermal zones), or None if unreadable."""
    best = None
    for hw in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            name = (hw / "name").read_text().strip()
        except OSError:
            continue
        if name not in ("k10temp", "coretemp", "zenpower"):
            continue
        for sensor in hw.glob("temp*_input"):
            try:
                value = int(sensor.read_text()) / 1000
            except (OSError, ValueError):
                continue
            best = value if best is None else max(best, value)
    if best is None:
        for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
            try:
                if "x86_pkg" in (zone / "type").read_text() or "cpu" in (zone / "type").read_text().lower():
                    value = int((zone / "temp").read_text()) / 1000
                    best = value if best is None else max(best, value)
            except (OSError, ValueError):
                continue
    return best


def idle_minutes(root=None, now=None):
    """Minutes since the owner's last activity stamp ($R/run/last-activity), touched by the CLI and jarvis-llm."""
    stamp = lock_path(root).with_name("last-activity")
    try:
        last = stamp.stat().st_mtime
    except OSError:
        return None
    return max(0, ((time.time() if now is None else now) - last) / 60)


def touch_activity(root=None):
    stamp = lock_path(root).with_name("last-activity")
    fd = os.open(stamp, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    os.utime(stamp)
