"""Read-only preflight for an operator-selected JARVIS Linux tower."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import platform

from kiwix_search import visible


def memory_mib():
    values = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, _, tail = line.partition(":")
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(tail.split()[0]) // 1024
    except (OSError, UnicodeError, IndexError, ValueError):
        pass
    return {"total_mib": values.get("MemTotal"), "available_mib": values.get("MemAvailable")}


def cpu_flags():
    try:
        rows = [set(line.split(":", 1)[1].split())
                for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines()
                if line.partition(":")[0].strip() == "flags" and ":" in line]
        return sorted(set.intersection(*rows) & {"avx", "avx2", "sse4_2", "fma"}) if rows else []
    except OSError:
        return []


def preflight(zim):
    info = {"system": platform.system(), "architecture": platform.machine(),
            "memory": memory_mib(), "cpu_flags": cpu_flags(), "libzim": None,
            "archive": {"status": "not_selected"}, "model": "not_tested",
            "android_access": "not_tested", "service_at_boot": "not_tested"}
    try:
        from libzim.reader import Archive
        info["libzim"] = importlib.metadata.version("libzim")
    except (ImportError, OSError):
        if zim is not None:
            info["archive"] = {"status": "libzim_unavailable"}
        return info
    if zim is None:
        return info
    info["archive"] = {"name": visible(zim.name)[:255]}
    try:
        if zim.suffix.casefold() != ".zim" or not zim.is_file():
            info["archive"]["status"] = "invalid_path"
        else:
            archive = Archive(zim)
            info["archive"]["status"] = "indexed" if archive.has_fulltext_index else "missing_index"
            info["archive"]["uuid"] = str(archive.uuid)
    except (OSError, RuntimeError, ValueError):
        info["archive"]["status"] = "unreadable"
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--zim", type=Path)
    args = parser.parse_args()
    info = preflight(args.zim)
    # ASCII escapes produce portable JSON even when the owner’s terminal uses the C locale.
    print(json.dumps(info, indent=2))
    return int(args.zim is not None and info["archive"]["status"] != "indexed")


if __name__ == "__main__":
    raise SystemExit(main())
