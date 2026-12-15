"""Read-only preflight for an operator-selected JARVIS Linux tower."""
import argparse
import importlib.metadata
import json
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys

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


AVX512 = ("avx512f", "avx512bw", "avx512vl", "avx512_vnni", "avx512_bf16", "avx512vbmi")


def cpu_details():
    """CPU model, logical cores and the vector extensions the native build profile can use."""
    model, flags = None, set()
    try:
        for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name" and model is None:
                model = visible(value.strip())[:120]
            elif key.strip() == "flags" and not flags:
                flags = set(value.split())
    except OSError:
        pass
    avx512 = [f for f in AVX512 if f in flags]
    return {"model": model, "logical_cpus": os.cpu_count(), "avx2": "avx2" in flags, "avx512": avx512,
            "recommended_cpu_profile": "native" if "avx512f" in flags else ("standard" if "avx2" in flags
                                                                             else "portable")}


def run_tool(command, timeout=10):
    if shutil.which(command[0]) is None:
        return None
    try:
        child = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return child.stdout if child.returncode == 0 else None


def gpu():
    """Vulkan device (vulkaninfo --summary) and ROCm agents (rocminfo); absent tools are reported as such."""
    out = {"vulkan": "tool_absent", "vulkan_devices": [], "rocm": "tool_absent", "rocm_gfx": []}
    summary = run_tool(["vulkaninfo", "--summary"])
    if summary is not None:
        out["vulkan"] = "ok"
        out["vulkan_devices"] = sorted({visible(line.split("=", 1)[1].strip())[:120] for line in summary.splitlines()
                                        if line.strip().startswith("deviceName")})
    rocm = run_tool(["rocminfo"])
    if rocm is not None:
        out["rocm"] = "ok"
        out["rocm_gfx"] = sorted({word for line in rocm.splitlines() for word in line.split()
                                  if word.startswith("gfx") and word[3:].isalnum()})
    return out


def disk(path):
    path = Path(path)
    while not path.exists():
        path = path.parent
    usage = shutil.disk_usage(path)
    return {"path_checked": "jarvis_root" if path.name == "jarvis" else "parent", "total_gib": usage.total >> 30,
            "free_gib": usage.free >> 30}


def thermal():
    sys.path.insert(0, str(Path(__file__).resolve().parent / "autonomy"))
    try:
        import arbiter
        temp = arbiter.cpu_temperature()
    except ImportError:
        temp = None
    return {"cpu_c": temp, "sensor": "found" if temp is not None else "not_found"}


def os_release():
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return visible(line.split("=", 1)[1].strip('"'))[:80]
    except OSError:
        pass
    return None


def preflight(zim):
    info = {"system": platform.system(), "architecture": platform.machine(),
            "memory": memory_mib(), "cpu_flags": cpu_flags(), "libzim": None,
            "archive": {"status": "not_selected"}, "model": "not_tested",
            "android_access": "not_tested", "service_at_boot": "not_tested",
            # GENESIS 1.1 lot 1: facts for QUALIFICATION-TOUR.md; never a qualification by themselves.
            "os": os_release(), "cpu": cpu_details(), "gpu": gpu(),
            "disk": disk(Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))),
            "thermal": thermal(), "qualified": False}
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
