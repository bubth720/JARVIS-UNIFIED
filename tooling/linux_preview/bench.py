"""jarvis-linux bench (GENESIS 1.2 lot M): speed bench of the A02 engine on the tower.

For every combination of model x threads x acceleration it starts one resident engine ("jarvis-linux serve"),
then sends the same fixed questions with Pandore's fixed instruction, in streaming mode, and records:
load time, first-word delay (cold, then with the instruction in cache), words per second, peak memory (VmHWM)
and CPU temperature (before, maximum). The power setting (default, 35-45 W) is a BIOS choice: it is recorded as a
label given by the owner, never guessed. Every result says where it was measured; only a run on a qualified tower
($R/state/tower-qualified.json) is labelled "tour".

Usage: bench.py --model ALIAS=PATH [--model ...] [--threads 4,6,8,12] [--gpu cpu,vulkan] [--power defaut]
                [--repeat 3] [--context 8192] [--out FICHIER.json]
"""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "autonomy"))
import arbiter  # noqa: E402
import llm_server  # noqa: E402

QUESTIONS = ["Quelle est la capitale de la France ?", "Combien font douze fois douze ?",
             "Donne-moi une idée de dîner rapide."]
SYSTEM = ("Tu es Pandore, l'amie conseillère du propriétaire. Tu le tutoies, avec chaleur et un brin d'humour. "
          "Réponds en français, brièvement et clairement. Si tu ne sais pas, dis-le.")
ALIASES = {"0.6b", "1.7b", "4b", "gemma4-26b", "qwen3.6-35b"}
TARGETS = {"1.7b": {"short_answer_s": 3.0, "first_word_s": 1.0}, "gemma4-26b": {"first_word_s": 2.0}}


def descendants(pid):
    out, todo = [], [pid]
    while todo:
        current = todo.pop()
        try:
            children = Path(f"/proc/{current}/task/{current}/children").read_text().split()
        except OSError:
            continue
        for child in children:
            out.append(int(child))
            todo.append(int(child))
    return out


def peak_kib(pid):
    best = 0
    for p in [pid, *descendants(pid)]:
        try:
            for line in Path(f"/proc/{p}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    best = max(best, int(line.split()[1]))
        except (OSError, ValueError):
            continue
    return best


class Thermal(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.max, self.stop = None, threading.Event()

    def run(self):
        while not self.stop.wait(1.0):
            t = arbiter.cpu_temperature()
            if t is not None:
                self.max = t if self.max is None else max(self.max, t)


def catalog_entry(alias, path):
    """Size and SHA-256 for a catalogued alias (models-linux.json or labs/v3 sources.json), never computed blind."""
    entries = json.loads((HERE / "models-linux.json").read_text())["models"]
    for e in entries:
        if e.get("alias") == alias:
            return e["bytes"], e["sha256"]
    sources = json.loads((HERE.parent.parent / "modules/interface/labs/v3/sources.json").read_text())["models"]
    ident = {"0.6b": "qwen3-0.6b-q4_k_m-unsloth", "1.7b": "qwen3-1.7b-q4_k_m-unsloth"}.get(alias)
    for e in sources:
        if e["id"] == ident:
            return e["bytes"], e["sha256"]
    raise SystemExit(f"Modèle {alias} absent du catalogue.")


def run_one(alias, path, threads, gpu, context, repeat):
    size, sha = catalog_entry(alias, path)
    if Path(path).stat().st_size != size:
        raise SystemExit(f"{path} : taille différente du catalogue.")
    env = dict(os.environ, JARVIS_LINUX_ENGINE="tower", JARVIS_LINUX_MODEL=alias, JARVIS_LINUX_THREADS=str(threads),
               JARVIS_LINUX_CONTEXT=str(context), JARVIS_LINUX_MODEL_SHA256=sha, JARVIS_LINUX_MODEL_BYTES=str(size))
    if gpu == "vulkan":
        env["JARVIS_LINUX_GPU"] = "vulkan"
    thermal = Thermal()
    before = arbiter.cpu_temperature()
    thermal.start()
    start = time.monotonic()
    child = llm_server.Child(["bash", str(HERE / "jarvis-linux"), "serve", str(path)], env)
    load_s = time.monotonic() - start
    rows = []
    try:
        for r in range(repeat):
            for q in QUESTIONS:
                t0 = time.monotonic()
                reply = child.ask_json({"prompt": q, "system": SYSTEM, "stream": True, "max_tokens": 128})
                total = time.monotonic() - t0
                if "error" in reply:
                    rows.append({"question": q, "error": reply["error"]})
                    continue
                first = reply["first_token_ms"] / 1000
                rate = (reply["chunks"] - 1) / (total - first) if total > first and reply["chunks"] > 1 else None
                rows.append({"round": r, "question": q, "first_word_s": round(first, 3), "total_s": round(total, 3),
                             "chunks": reply["chunks"], "chunks_per_s": round(rate, 2) if rate else None,
                             "prompt_tokens": reply["prompt_tokens"], "cached_tokens": reply["cached_tokens"],
                             "answer_chars": len(reply["answer"])})
        rss = peak_kib(child.proc.pid)
    finally:
        child.close()
        thermal.stop.set()
        thermal.join(2)
    ok = [r for r in rows if "error" not in r]
    warm = [r for r in ok if r is not ok[0]] if ok else []
    summary = {
        "model": alias, "threads": threads, "gpu": gpu, "context": context, "load_s": round(load_s, 2),
        "first_word_cold_s": ok[0]["first_word_s"] if ok else None,
        "first_word_warm_median_s": median([r["first_word_s"] for r in warm]),
        "total_warm_median_s": median([r["total_s"] for r in warm]),
        "chunks_per_s_median": median([r["chunks_per_s"] for r in ok if r["chunks_per_s"]]),
        "peak_rss_mib": round(rss / 1024, 1), "temp_before_c": before, "temp_max_c": thermal.max,
        "errors": len(rows) - len(ok),
    }
    return summary, rows


def median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else round((values[mid - 1] + values[mid]) / 2, 3)


def verdict(summaries):
    """Targets of the mission, checked only on measured numbers; Vulkan is kept only when it is faster."""
    out = {}
    for alias, target in TARGETS.items():
        mine = [s for s in summaries if s["model"] == alias and not s["errors"]]
        if not mine:
            out[alias] = "non mesuré"
            continue
        best = min(mine, key=lambda s: s["first_word_warm_median_s"] or 1e9)
        checks = []
        if "first_word_s" in target:
            checks.append(best["first_word_warm_median_s"] is not None and best["first_word_warm_median_s"] < target["first_word_s"])
        if "short_answer_s" in target:
            checks.append(best["total_warm_median_s"] is not None and best["total_warm_median_s"] < target["short_answer_s"])
        out[alias] = {"atteint": all(checks), "meilleur": {k: best[k] for k in ("threads", "gpu")}}
    for alias in {s["model"] for s in summaries}:
        cpu = [s for s in summaries if s["model"] == alias and s["gpu"] == "cpu" and not s["errors"]]
        vk = [s for s in summaries if s["model"] == alias and s["gpu"] == "vulkan" and not s["errors"]]
        if cpu and vk:
            faster = min(v["chunks_per_s_median"] or 0 for v in vk) > max(c["chunks_per_s_median"] or 0 for c in cpu)
            out.setdefault("vulkan", {})[alias] = "garder" if faster else "écarter"
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", required=True, help="ALIAS=CHEMIN_GGUF")
    parser.add_argument("--threads", default="4,6,8,12")
    parser.add_argument("--gpu", default="cpu")
    parser.add_argument("--power", default="non renseigné", help="réglage BIOS choisi par le propriétaire")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--context", type=int, default=8192)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    models = []
    for item in args.model:
        alias, _, path = item.partition("=")
        if alias not in ALIASES or not Path(path).is_file():
            raise SystemExit(f"Modèle invalide : {item}")
        models.append((alias, path))
    threads = [int(t) for t in args.threads.split(",")]
    gpus = args.gpu.split(",")
    if any(t < 1 or t > 16 for t in threads) or set(gpus) - {"cpu", "vulkan"} or not 1 <= args.repeat <= 10:
        raise SystemExit("Réglages du banc hors bornes.")
    root = Path(os.environ.get("JARVIS_ROOT", Path.home() / ".local/share/jarvis"))
    where = "tour" if (root / "state" / "tower-qualified.json").exists() else "machine non qualifiée"
    report = {"bench": "jarvis-linux bench/1", "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "where": where,
              "cpu": platform.processor() or platform.machine(), "kernel": platform.release(),
              "cores": os.cpu_count(), "power": args.power, "summaries": [], "rows": []}
    with arbiter.heavy("bench", root) as held:
        if not held:
            raise SystemExit("Une charge lourde est en cours : banc reporté.")
        for alias, path in models:
            for gpu in gpus:
                for t in threads:
                    summary, rows = run_one(alias, path, t, gpu, args.context, args.repeat)
                    report["summaries"].append(summary)
                    report["rows"] += [dict(r, model=alias, threads=t, gpu=gpu) for r in rows]
                    print(json.dumps(summary, ensure_ascii=False), flush=True)
    report["verdict"] = verdict(report["summaries"])
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(json.dumps(report["verdict"], ensure_ascii=False))
    return report


if __name__ == "__main__":
    main()
