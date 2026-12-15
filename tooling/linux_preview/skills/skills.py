"""JARVIS skills (GENESIS 1.1 lot 5): owner-approved, versioned procedures run step by step as missions.

A skill is data, not code: a manifest (skill.json) lists a closed set of tools and the steps that call them.
- Store: $R/state/skills/<name>/<version>/ with SKILL.md, skill.json and tests/ (sealed by SHA-256).
- A new skill or version is a DRAFT: it never runs until the owner approves that exact digest.
- Approving a version makes it active; older approved versions stay on disk for rollback.
- A skill may only call tools whose level is <= its own level; the mission engine applies the skill's level
  to the permission decision (missions.decide), never a language model.
- Each run is a skill_run_v1 mission. Every step is journaled; an interrupted run resumes after the last
  completed step instead of redoing it.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
LINUX = HERE.parent
sys.path.insert(0, str(LINUX / "autonomy"))
sys.path.insert(0, str(LINUX / "memory"))
from missions import (  # noqa: E402
    QueueError, add_mission, add_trigger, approved_skill, encode, finish, get_control, log, renew, set_control,
    transaction,
)

KIND = "skill_run_v1"
NAME = re.compile(r"[a-z][a-z0-9-]{1,47}")
VERSION = re.compile(r"\d{1,3}\.\d{1,3}\.\d{1,3}")
REF = re.compile(r"\$\{(input|steps|run)\.([A-Za-z0-9_.]+)\}")
RUN_KEYS = ("date",)
MAX_STEPS = 8
MAX_OUTPUT = 32768
MAX_FILE = 2 * 1024 * 1024
CHILD_SECONDS = 25


class SkillError(QueueError):
    pass


# ---------------------------------------------------------------- closed tool registry
def _folder_file(db, folder, name):
    """A regular file directly inside a folder the owner authorized; no traversal, no symlink escape."""
    allowed = [Path(p) for p in json.loads(get_control(db, "skill_folders", "[]"))]
    base = Path(folder).resolve(strict=True)
    if base not in allowed:
        raise SkillError("Dossier non autorisé par le propriétaire.")
    if name is None:
        return base
    if "/" in name or name in ("", ".", "..") or name.startswith("."):
        raise SkillError("Nom de fichier invalide.")
    path = (base / name)
    if path.is_symlink() or not path.is_file() or path.resolve().parent != base:
        raise SkillError("Fichier absent ou hors du dossier autorisé.")
    if path.stat().st_size > MAX_FILE:
        raise SkillError("Fichier trop volumineux (2 Mio).")
    return path


def tool_kiwix_fiche(db, args, ctx):
    sys.path.insert(0, str(LINUX / "autonomy"))
    from fiche_queue import validate_sources
    zim = Path(args["zim"]).resolve(strict=True)
    if zim.suffix.casefold() != ".zim" or not zim.is_file():
        raise SkillError("Archive .zim locale attendue.")
    child = subprocess.run(["/usr/bin/timeout", "--kill-after=3s", f"{CHILD_SECONDS}s", sys.executable, "-B",
                            str(LINUX / "kiwix_search.py"), "--zim", str(zim), "--limit", "3"],
                           input=str(args["query"]).encode(), capture_output=True, timeout=CHILD_SECONDS + 5, check=True)
    return validate_sources(json.loads(child.stdout))


def tool_files_latest(db, args, ctx):
    base = _folder_file(db, args["folder"], None)
    suffix = args.get("suffix", ".pdf").casefold()
    files = sorted((p for p in base.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.casefold() == suffix),
                   key=lambda p: (p.stat().st_mtime_ns, p.name))
    if not files:
        return {"status": "empty"}
    latest = files[-1]
    return {"status": "ok", "file": latest.name, "sha256": hashlib.sha256(latest.read_bytes()).hexdigest()}


def tool_document_read(db, args, ctx):
    """SERVICES pilot (Java, PDFBox), read-only: jarvis-linux document-read."""
    if args.get("file") is None:
        return {"status": "empty"}
    path = _folder_file(db, args["folder"], args["file"])
    env = dict(os.environ)
    build = get_control(db, "services_build_dir")
    if build:
        env["JARVIS_LINUX_BUILD_DIR"] = build
    child = subprocess.run(["bash", str(LINUX / "jarvis-linux"), "document-read", str(path.parent), path.name],
                           capture_output=True, timeout=40, env=env)
    if child.returncode != 0:
        raise SkillError("Lecture du document refusée par le pilote SERVICES.")
    report = json.loads(child.stdout)
    return {"status": report["status"], "file": report["file"], "source_sha256": report["source_sha256"],
            "pages": [{"page": p.get("page"), "excerpt": p["excerpt"]} for p in report.get("pages", [])][:20]}


def tool_summary_extractive(db, args, ctx):
    """Deterministic extractive summary (no model): the first sentences, with their page as citation."""
    pages = args.get("pages") or []
    out, used = [], 0
    for page in pages:
        for sentence in re.split(r"(?<=[.!?])\s+", page.get("excerpt", "").strip()):
            if len(sentence) >= 20 and used + len(sentence) <= int(args.get("max_chars", 600)):
                out.append({"text": sentence, "page": page.get("page")})
                used += len(sentence)
    return {"status": "ok" if out else "empty", "sentences": out, "method": "extractive"}


def tool_memory_recall(db, args, ctx):
    import consented_memory as cm
    return cm.context_block(db, args["session"], args["question"])


def tool_outbox_write(db, args, ctx):
    """Write a Markdown note into JARVIS's own outbox ($R/state/outbox/<skill>/). Never overwrites."""
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", str(args["name"]))[:80].strip(".-") or "note"
    folder = ctx["state"] / "outbox" / ctx["skill"]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / f"{name}.md"
    if path.exists():
        return {"status": "exists", "note": str(path.relative_to(ctx["state"]))}
    body = render_note(args.get("title", name), args.get("content"))
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(body)
    return {"status": "written", "note": str(path.relative_to(ctx["state"])),
            "sha256": hashlib.sha256(body.encode()).hexdigest()}


def tool_folder_write(db, args, ctx):
    """Delegated, reversible: create (never replace) a note in a folder the owner authorized."""
    base = _folder_file(db, args["folder"], None)
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", str(args["name"]))[:80].strip(".-") or "note"
    path = base / f"{name}.md"
    if path.exists():
        return {"status": "exists", "file": path.name}
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(render_note(args.get("title", name), args.get("content")))
    return {"status": "written", "file": path.name}


def render_note(title, content):
    lines = [f"# {title}", ""]
    if isinstance(content, dict) and content.get("sources") is not None:
        for s in content["sources"]:
            lines += [f"- [{s['citation']}] **{s['title']}** — {s['excerpt']}"]
        if not content["sources"]:
            lines.append("Aucun extrait trouvé dans l'archive locale.")
    elif isinstance(content, dict) and content.get("sentences") is not None:
        for s in content["sentences"]:
            lines.append(f"- {s['text']} (p. {s['page']})")
        if not content["sentences"]:
            lines.append("Aucune phrase exploitable.")
    elif isinstance(content, dict) and content.get("quotes") is not None:
        for q in content["quotes"]:
            lines.append(f"- **{q['file']}** : {q['total_eur']} € (p. {q['page']}, « {q['quote']} ») ; écart au moins cher : {q['above_lowest_eur']} €")
        lines.append("" if content.get("lowest") else "Égalité : aucun devis n'est classé premier.")
    elif isinstance(content, dict) and content.get("clauses") is not None:
        for c in content["clauses"]:
            lines.append(f"- {c['kind']} : « {c['match']} » (p. {c['page']})")
        if content.get("traps"):
            lines += ["", "**Points d'attention :** " + ", ".join(content["traps"])]
        if content.get("missing"):
            lines += ["", "**Non trouvé :** " + ", ".join(content["missing"])]
    elif isinstance(content, dict) and content.get("categories") is not None:
        for c in content["categories"]:
            lines.append(f"- {c['category']} : {c['total_eur']} €")
        for a in content.get("alerts", []):
            lines.append(f"- ⚠ {a['category']} : {a['spent_eur']} € pour une limite de {a['limit_eur']} € (+{a['over_eur']} €)")
    elif isinstance(content, dict) and content.get("missions_24h") is not None:
        h = content["health"]
        lines.append(f"- Tour : {h['state']} ({h['reason']}), disque libre {h['disk_free_gib']} Gio")
        lines.append(f"- Missions des dernières 24 h : {content['missions_24h'] or 'aucune'}")
        lines.append(f"- En attente de ton accord : {content['awaiting_approval']}")
        for f in content["failed_24h"]:
            lines.append(f"- Échec : {f['kind']} ({f['error']})")
        for r in content["reminders_today"]:
            lines.append(f"- Rappel {r['date']} : {r['kind']} — {r['line']}")
    elif isinstance(content, dict) and content.get("adapters") is not None:
        for a in content["adapters"]:
            lines.append(f"- Adaptateur {a['report']} : {a['verdict']}")
        lines.append(f"- Missions réussies : {content['done'] or 'aucune'}")
        for f in content["failed"]:
            lines.append(f"- Échecs {f['kind']} ({f['error']}) : {f['count']}")
    else:
        lines.append(json.dumps(content, ensure_ascii=False))
    return "\n".join(lines) + "\n\n_Généré par un skill approuvé de JARVIS, sans modèle de langue._\n"


# ---------------------------------------------------------------- GENESIS 1.2 lot S tools (closed, deterministic)
def _names(value, low=1, high=5):
    names = [n.strip() for n in str(value).split(",") if n.strip()]
    if not low <= len(names) <= high or len(set(names)) != len(names):
        raise SkillError(f"{low} à {high} noms de fichiers distincts attendus.")
    return names


def _services(db, command, folder, *argv):
    """SERVICES pilot (Java, PDFBox), read-only: jarvis-linux pdf-find | quote-compare | table-analyze."""
    env = dict(os.environ)
    build = get_control(db, "services_build_dir")
    if build:
        env["JARVIS_LINUX_BUILD_DIR"] = build
    child = subprocess.run(["bash", str(LINUX / "jarvis-linux"), command, str(folder), *argv],
                           capture_output=True, timeout=40, env=env)
    if child.returncode != 0:
        raise SkillError(f"{command} refusé par le pilote SERVICES.")
    return json.loads(child.stdout)


def _cents(text):
    whole, _, frac = str(text).partition(".")
    return int(whole) * 100 + int((frac + "00")[:2]) * (-1 if whole.startswith("-") else 1)


def tool_quote_compare(db, args, ctx):
    """2 to 5 quotes: every file is compared with the first by the pilot (exact cents, cited page and line)."""
    names = _names(args["files"], 2, 5)
    base = _folder_file(db, args["folder"], None)
    for n in names:
        _folder_file(db, args["folder"], n)
    docs, refused = {}, []
    for other in names[1:]:
        out = _services(db, "quote-compare", base, names[0], other)
        if out.get("status") != "ok":
            refused.append({"file": other, "status": out.get("status")})
            continue
        for d in out["documents"]:
            docs[d["file"]] = {"file": d["file"], "total_eur": d["total_eur"], "page": d["page"], "quote": d["quote"],
                               "source_sha256": d["source_sha256"]}
    if len(docs) < 2:
        return {"status": "empty", "refused": refused}
    ranked = sorted(docs.values(), key=lambda d: (_cents(d["total_eur"]), d["file"]))
    low = _cents(ranked[0]["total_eur"])
    for d in ranked:
        diff = _cents(d["total_eur"]) - low
        d["above_lowest_eur"] = f"{diff // 100}.{diff % 100:02d}"
    tie = len(ranked) > 1 and _cents(ranked[1]["total_eur"]) == low
    return {"status": "ok", "quotes": ranked, "lowest": None if tie else ranked[0]["file"], "tie": tie,
            "refused": refused, "method": "pilote SERVICES, centimes exacts"}


CLAUSES = (  # (kind, regex) — deterministic; a match is a citation, never a legal opinion
    ("duree", r"dur[ée]e\s+(?:de\s+|d'|minimale\s+de\s+)?\d+\s*(?:mois|ans?|ann[ée]es?)"),
    ("preavis", r"pr[ée]avis\s+(?:de\s+)?\d+\s*(?:jours?|mois|semaines?)"),
    ("montant", r"\d[\d  .]*(?:,\d{2})?\s*(?:€|EUR|euros?)"),
    ("reconduction", r"(?:tacite\s+)?reconduction|renouvel\w+\s+automatiquement"),
    ("resiliation", r"r[ée]siliation|r[ée]silier"),
    ("penalite", r"p[ée]nalit[ée]s?|indemnit[ée]s?\s+de\s+r[ée]siliation|frais\s+de\s+r[ée]siliation|d[ée]dit"),
    ("engagement", r"engagement\s+(?:de\s+|minimum\s+de\s+)?\d+\s*(?:mois|ans?)"),
)
TRAPS = ("reconduction", "penalite", "engagement")


def tool_contract_clauses(db, args, ctx):
    pages = args.get("pages") or []
    found = []
    for page in pages:
        text = page.get("excerpt", "")
        for kind, rx in CLAUSES:
            for m in re.finditer(rx, text, re.I):
                start = max(0, m.start() - 60)
                found.append({"kind": kind, "match": m.group(0).strip(), "page": page.get("page"),
                              "context": text[start:m.end() + 60].replace("\n", " ").strip()})
    kinds = sorted({f["kind"] for f in found})
    return {"status": "ok" if found else "empty", "clauses": found[:40], "kinds": kinds,
            "traps": [k for k in TRAPS if k in kinds], "missing": [k for k in ("duree", "preavis", "montant") if k not in kinds],
            "method": "repérage déterministe, avec page ; ce n'est pas un avis juridique"}


def tool_table_analyze(db, args, ctx):
    path = _folder_file(db, args["folder"], args["file"])
    extra = [args["group"]] if args.get("group") else []
    return dict(_services(db, "table-analyze", path.parent, path.name, args["operation"], args["column"], *extra),
                status="ok")


def tool_budget_check(db, args, ctx):
    """Owner limits "Categorie=400;Loisirs=150" against the exact group sums (negative amounts = spending)."""
    groups = (args.get("groups") or {}).get("groups") or {}
    limits = {}
    for part in str(args.get("limits", "")).split(";"):
        if part.strip():
            name, _, value = part.partition("=")
            if not value.strip():
                raise SkillError("Limite invalide : Categorie=montant.")
            limits[name.strip()] = _cents(value.strip().replace(",", "."))
    alerts, lines = [], []
    for name, total in sorted(groups.items()):
        spent = abs(_cents(total))
        lines.append({"category": name, "total_eur": total})
        if name in limits and spent > limits[name]:
            over = spent - limits[name]
            alerts.append({"category": name, "spent_eur": f"{spent // 100}.{spent % 100:02d}",
                           "limit_eur": f"{limits[name] // 100}.{limits[name] % 100:02d}",
                           "over_eur": f"{over // 100}.{over % 100:02d}"})
    return {"status": "ok" if groups else "empty", "categories": lines, "alerts": alerts,
            "unknown_limits": sorted(set(limits) - set(groups))}


DATE = re.compile(r"\b(?:(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})|(\d{4})-(\d{2})-(\d{2}))\b")
DEADLINE_WORDS = {"garantie": "garantie", "abonnement": "abonnement", "renouvel": "abonnement", "impot": "impots",
                  "impôt": "impots", "echeance": "echeance", "échéance": "echeance", "expire": "echeance",
                  "resiliation": "resiliation", "résiliation": "resiliation", "assurance": "assurance"}


def tool_deadlines_scan(db, args, ctx):
    """Dates near deadline words in .txt/.md/.csv files of an authorized folder (PDF: through document.read)."""
    import datetime
    base = _folder_file(db, args["folder"], None)
    today = datetime.date.fromisoformat(ctx.get("today") or time.strftime("%Y-%m-%d"))
    horizon = today + datetime.timedelta(days=int(args.get("days", "60")))
    items = []
    sources = [(p.name, p.read_text(encoding="utf-8", errors="replace")) for p in sorted(base.iterdir())
               if p.is_file() and not p.is_symlink() and p.suffix.casefold() in (".txt", ".md", ".csv")
               and p.stat().st_size <= MAX_FILE]
    for page in (args.get("pages") or []):
        sources.append((page.get("file", "document") + f" p.{page.get('page')}", page.get("excerpt", "")))
    for name, text in sources:
        for line in text.splitlines():
            low = line.casefold()
            kinds = sorted({k for w, k in DEADLINE_WORDS.items() if w in low})
            if not kinds:
                continue
            for m in DATE.finditer(line):
                try:
                    d = (datetime.date(int(m[3]), int(m[2]), int(m[1])) if m[1]
                         else datetime.date(int(m[4]), int(m[5]), int(m[6])))
                except ValueError:
                    continue
                if today <= d <= horizon:
                    items.append({"date": d.isoformat(), "kind": kinds[0], "source": name, "line": line.strip()[:160]})
    items.sort(key=lambda i: (i["date"], i["source"]))
    return {"status": "ok" if items else "empty", "deadlines": items[:50], "horizon": horizon.isoformat()}


def tool_reminders_add(db, args, ctx):
    """Level 1: record reminders in JARVIS's own file ($R/state/reminders.jsonl). Nothing is sent anywhere."""
    path = ctx["state"] / "reminders.jsonl"
    known = set()
    if path.exists():
        known = {json.loads(l)["id"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}
    added = []
    for item in (args.get("items") or {}).get("deadlines", []):
        rid = hashlib.sha256(f"{item['date']}|{item['kind']}|{item['source']}|{item['line']}".encode()).hexdigest()[:16]
        if rid in known:
            continue
        added.append(dict(item, id=rid, skill=ctx["skill"]))
        known.add(rid)
    if added:
        fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            for a in added:
                fh.write(json.dumps(a, ensure_ascii=False) + "\n")
    return {"status": "written" if added else "exists", "added": len(added), "reminders": added}


def reminders_due(state, today, days=1):
    import datetime
    path = Path(state) / "reminders.jsonl"
    if not path.exists():
        return []
    end = (datetime.date.fromisoformat(today) + datetime.timedelta(days=days)).isoformat()
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [r for r in rows if today <= r["date"] <= end]


def tool_status_digest(db, args, ctx):
    """Missions of the last 24 h, approvals waiting, tower health and today's reminders. Read-only."""
    sys.path.insert(0, str(LINUX))
    import health
    now = int(time.time()) if ctx.get("now") is None else ctx["now"]
    since = now - 86400
    states = {r[0]: r[1] for r in db.execute(
        "SELECT state,COUNT(*) FROM jobs WHERE COALESCE(finished_at,created_at)>=? GROUP BY state", (since,))}
    failed = [{"kind": r["kind"], "error": r["error"]} for r in db.execute(
        "SELECT kind,error FROM jobs WHERE state='failed' AND finished_at>=? ORDER BY finished_at DESC LIMIT 5", (since,))]
    waiting = db.execute("SELECT COUNT(*) FROM jobs WHERE state='awaiting_approval'").fetchone()[0]
    docs, measures = health.check(ctx["state"].parent, llm=ctx.get("llm_alive"))
    overall = docs[-1]
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    return {"status": "ok", "missions_24h": states, "failed_24h": failed, "awaiting_approval": waiting,
            "health": {"state": overall["state"], "reason": overall["reason_code"],
                       "disk_free_gib": round(measures["free_bytes"] / 2 ** 30, 1), "temperature": measures["temperature"]},
            "reminders_today": reminders_due(ctx["state"], today, 1)}


def tool_learning_report(db, args, ctx):
    """Week summary from the lot-6 reports and the mission journal (what was learned, what failed)."""
    now = int(time.time()) if ctx.get("now") is None else ctx["now"]
    since = now - 7 * 86400
    reports = sorted((ctx["state"] / "learning" / "reports").glob("*.md")) if (ctx["state"] / "learning").exists() else []
    recent = [p for p in reports if p.stat().st_mtime >= since]
    verdicts = []
    for p in recent[-10:]:
        text = p.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(promu|rejet[ée]|promoted|rejected)[^\n]{0,80}", text, re.I)
        verdicts.append({"report": p.name, "verdict": m.group(0).strip() if m else "voir le rapport"})
    done = db.execute("SELECT kind,COUNT(*) n FROM jobs WHERE state='done' AND finished_at>=? GROUP BY kind", (since,)).fetchall()
    failed = db.execute("SELECT kind,error,COUNT(*) n FROM jobs WHERE state='failed' AND finished_at>=? "
                        "GROUP BY kind,error ORDER BY n DESC LIMIT 8", (since,)).fetchall()
    return {"status": "ok", "adapters": verdicts, "done": {r["kind"]: r["n"] for r in done},
            "failed": [{"kind": r["kind"], "error": r["error"], "count": r["n"]} for r in failed]}


PAPER_TYPES = (("factures", ("facture", "invoice")), ("devis", ("devis",)), ("contrats", ("contrat", "bail")),
               ("impots", ("impot", "impôt", "taxe", "avis-d-imposition")), ("banque", ("releve", "relevé", "banque")),
               ("assurances", ("assurance", "mutuelle")), ("garanties", ("garantie",)),
               ("sante", ("ordonnance", "medical", "médical", "analyse")), ("salaires", ("salaire", "bulletin", "paie")))


def tool_files_plan(db, args, ctx):
    """Level 0: propose Type/Year for each file of the inbox folder. Nothing moves here."""
    base = _folder_file(db, args["folder"], None)
    plan = []
    for p in sorted(base.iterdir()):
        if not p.is_file() or p.is_symlink() or p.name.startswith("."):
            continue
        low = p.name.casefold()
        kind = next((k for k, words in PAPER_TYPES if any(w in low for w in words)), "divers")
        m = re.search(r"(20\d{2})[-_.]?(\d{2})?", p.name)
        year = m.group(1) if m else time.strftime("%Y", time.localtime(p.stat().st_mtime))
        plan.append({"file": p.name, "to": f"{kind}/{year}/{p.name}", "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    return {"status": "ok" if plan else "empty", "plan": plan[:200]}


def tool_files_move(db, args, ctx):
    """Level 2 (delegated, reversible): rename within the same disk, never overwrite, never delete; every move is
    written first to an undo journal ($R/state/undo/<skill>/<stamp>.json) that undo_moves() replays backwards."""
    src = _folder_file(db, args["folder"], None)
    dest = _folder_file(db, args["destination"], None)
    plan = (args.get("plan") or {}).get("plan") or []
    journal_dir = ctx["state"] / "undo" / ctx["skill"]
    journal_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + hashlib.sha256(json.dumps(plan).encode()).hexdigest()[:8]
    journal = journal_dir / f"{stamp}.json"
    moves, skipped = [], []
    for item in plan:
        f = src / item["file"]
        target = (dest / item["to"]).resolve()
        if not target.is_relative_to(dest) or "/" in item["file"] or not f.is_file() or f.is_symlink():
            skipped.append({"file": item["file"], "reason": "invalide"}); continue
        if hashlib.sha256(f.read_bytes()).hexdigest() != item["sha256"]:
            skipped.append({"file": item["file"], "reason": "modifié depuis le plan"}); continue
        if target.exists():
            skipped.append({"file": item["file"], "reason": "existe déjà"}); continue
        if os.stat(src).st_dev != os.stat(dest).st_dev:
            skipped.append({"file": item["file"], "reason": "autre disque"}); continue
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        moves.append({"from": str(f), "to": str(target), "sha256": item["sha256"]})
        journal.write_text(json.dumps({"moves": moves, "complete": False}, ensure_ascii=False), encoding="utf-8")
        os.rename(f, target)
    journal.write_text(json.dumps({"moves": moves, "complete": True}, ensure_ascii=False), encoding="utf-8")
    return {"status": "written" if moves else "empty", "moved": len(moves), "skipped": skipped,
            "undo": str(journal.relative_to(ctx["state"]))}


def undo_moves(state, journal):
    """Owner command: put every file of a journal back where it was (only if unchanged and the place is free)."""
    path = (Path(state) / journal).resolve()
    if not path.is_relative_to((Path(state) / "undo").resolve()) or not path.is_file():
        raise SkillError("Journal d'annulation introuvable.")
    data = json.loads(path.read_text(encoding="utf-8"))
    restored, kept = 0, []
    for m in reversed(data["moves"]):
        here, back = Path(m["to"]), Path(m["from"])
        if here.is_file() and not back.exists() and hashlib.sha256(here.read_bytes()).hexdigest() == m["sha256"]:
            os.rename(here, back)
            restored += 1
        else:
            kept.append(m["to"])
    path.rename(path.with_suffix(".undone.json"))
    return {"restored": restored, "not_restored": kept}


AUDIO = (".wav", ".mp3", ".m4a", ".ogg", ".flac")


def tool_audio_transcribe(db, args, ctx):
    """Level 1: whisper.cpp on the tower (binary and model configured by the owner, model checked by SHA-256).
    The audio is read in place; the transcript goes to the mission journal and the private outbox only."""
    base = _folder_file(db, args["folder"], None)
    path = base / args["file"]
    if "/" in args["file"] or path.is_symlink() or not path.is_file() or path.suffix.casefold() not in AUDIO:
        raise SkillError("Fichier audio absent ou format non pris en charge.")
    cli, model, digest = (get_control(db, k) for k in ("whisper_cli", "whisper_model", "whisper_model_sha256"))
    if not (cli and model and digest):
        raise SkillError("Transcription non configurée : whisper_cli, whisper_model, whisper_model_sha256.")
    h = hashlib.sha256()
    with open(model, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != digest:
        raise SkillError("Modèle Whisper différent de l'empreinte enregistrée.")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        child = subprocess.run([cli, "-m", model, "-f", str(path), "-l", "fr", "-nt", "-otxt", "-of", str(Path(tmp) / "t")],
                               capture_output=True, timeout=900)
        out = Path(tmp) / "t.txt"
        if child.returncode != 0 or not out.exists():
            raise SkillError("Transcription refusée par whisper.cpp.")
        text = out.read_text(encoding="utf-8", errors="replace").strip()
    return {"status": "ok" if text else "empty", "pages": [{"page": 1, "excerpt": text[:20000]}], "chars": len(text)}


STUDIO_PRESETS = (("debruitage", ("bruit", "souffle", "grésille", "gresille", "débruit", "debruit")),
                  ("nettete", ("flou", "net", "netteté", "nettete", "piqué")),
                  ("couleurs", ("couleur", "coloris", "délavé", "delave", "noir et blanc")),
                  ("stabilisation", ("tremble", "stabilis", "secoue")),
                  ("agrandissement", ("agrandi", "résolution", "resolution", "4k", "hd")))


def tool_studio_restore(db, args, ctx):
    """Level 2: STUDIO PERSONA restoration through its CLI (studio-ia), by process and JSON job file.
    The phrase picks presets from a closed table; the source is never modified; output goes to an authorized
    folder under a new name. The CLI path is configured by the owner (control studio_ia_cli)."""
    src = _folder_file(db, args["folder"], args["file"])
    out_dir = _folder_file(db, args["destination"], None)
    cli = get_control(db, "studio_ia_cli")
    if not cli:
        raise SkillError("STUDIO PERSONA non configuré : studio_ia_cli.")
    low = str(args["phrase"]).casefold()
    presets = [name for name, words in STUDIO_PRESETS if any(w in low for w in words)]
    if not presets:
        return {"status": "empty", "reason": "Aucune restauration reconnue dans la phrase.",
                "known": [n for n, _ in STUDIO_PRESETS]}
    target = out_dir / f"{src.stem}.restaure{src.suffix}"
    if target.exists():
        return {"status": "exists", "file": target.name}
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job.json"
        job.write_text(json.dumps({"schema": "jarvis.studio-job/1", "source": str(src), "output": str(target),
                                   "presets": presets, "overwrite": False}, ensure_ascii=False), encoding="utf-8")
        before = hashlib.sha256(src.read_bytes()).hexdigest()
        child = subprocess.run([cli, "--job", str(job)], capture_output=True, timeout=3600)
        if child.returncode != 0 or not target.is_file():
            raise SkillError("Restauration refusée par studio-ia.")
        if hashlib.sha256(src.read_bytes()).hexdigest() != before:
            raise SkillError("La source a changé pendant la restauration : résultat rejeté.")
    return {"status": "written", "file": target.name, "presets": presets,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}


# name -> (level, required args, implementation). 0 local, 1 Internet read, 2 delegated reversible, 3 sensitive.
TOOLS = {
    "kiwix.fiche": (0, ("zim", "query"), tool_kiwix_fiche),
    "files.latest": (0, ("folder",), tool_files_latest),
    "document.read": (0, ("folder", "file"), tool_document_read),
    "summary.extractive": (0, ("pages",), tool_summary_extractive),
    "memory.recall": (0, ("session", "question"), tool_memory_recall),
    "outbox.write": (0, ("name", "content"), tool_outbox_write),
    "folder.write": (2, ("folder", "name", "content"), tool_folder_write),
    # GENESIS 1.2 lot S
    "status.digest": (0, (), tool_status_digest),
    "quote.compare": (0, ("folder", "files"), tool_quote_compare),
    "contract.clauses": (0, ("pages",), tool_contract_clauses),
    "table.analyze": (0, ("folder", "file", "operation", "column"), tool_table_analyze),
    "budget.check": (0, ("groups", "limits"), tool_budget_check),
    "deadlines.scan": (0, ("folder",), tool_deadlines_scan),
    "reminders.add": (1, ("items",), tool_reminders_add),
    "files.plan": (0, ("folder",), tool_files_plan),
    "files.move": (2, ("folder", "destination", "plan"), tool_files_move),
    "learning.report": (0, (), tool_learning_report),
    "audio.transcribe": (1, ("folder", "file"), tool_audio_transcribe),
    "studio.restore": (2, ("folder", "file", "destination", "phrase"), tool_studio_restore),
}


# ---------------------------------------------------------------- manifests
def files_digest(folder):
    """SHA-256 over SKILL.md, skill.json (without its sha256 field) and tests/, in a canonical order."""
    folder = Path(folder)
    h = hashlib.sha256()
    manifest = json.loads((folder / "skill.json").read_text(encoding="utf-8"))
    manifest.pop("sha256", None)
    parts = [("SKILL.md", (folder / "SKILL.md").read_bytes()),
             ("skill.json", json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode())]
    for path in sorted((folder / "tests").rglob("*")):
        if path.is_file():
            parts.append(("tests/" + path.relative_to(folder / "tests").as_posix(), path.read_bytes()))
    for name, data in parts:
        h.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def validate(folder):
    """Return the manifest of a sealed, well-formed skill folder, or raise SkillError."""
    folder = Path(folder)
    for need in ("SKILL.md", "skill.json", "tests"):
        if not (folder / need).exists():
            raise SkillError(f"Élément manquant : {need}.")
    if any(p.is_symlink() for p in folder.rglob("*")):
        raise SkillError("Liens symboliques interdits dans un skill.")
    m = json.loads((folder / "skill.json").read_text(encoding="utf-8"))
    if set(m) - {"id", "version", "level", "description", "inputs", "tools", "trigger", "success", "steps", "sha256"}:
        raise SkillError("Champ inconnu dans skill.json.")
    if not NAME.fullmatch(str(m.get("id"))) or not VERSION.fullmatch(str(m.get("version"))):
        raise SkillError("Identifiant ou version invalide.")
    if m.get("level") not in (0, 1, 2, 3):
        raise SkillError("Niveau invalide.")
    tools = m.get("tools")
    if not isinstance(tools, list) or not tools or set(tools) - set(TOOLS):
        raise SkillError("Outil hors du registre fermé.")
    if any(TOOLS[t][0] > m["level"] for t in tools):
        raise SkillError("Un outil dépasse le niveau du skill.")
    inputs = m.get("inputs")
    if not isinstance(inputs, dict) or any(not isinstance(v, dict) or v.get("type") != "string" for v in inputs.values()):
        raise SkillError("Entrées : chaînes déclarées uniquement.")
    steps = m.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise SkillError(f"1 à {MAX_STEPS} étapes.")
    for i, step in enumerate(steps):
        if set(step) != {"tool", "args"} or step["tool"] not in tools or not isinstance(step["args"], dict):
            raise SkillError(f"Étape {i} : outil non déclaré ou forme invalide.")
        missing = set(TOOLS[step["tool"]][1]) - set(step["args"])
        if missing:
            raise SkillError(f"Étape {i} : arguments manquants {sorted(missing)}.")
        for ref, key in _refs(step["args"]):
            if ref == "input" and key not in inputs:
                raise SkillError(f"Étape {i} : entrée non déclarée {key}.")
            if ref == "run" and key not in RUN_KEYS:
                raise SkillError(f"Étape {i} : variable d'exécution inconnue {key}.")
            if ref == "steps" and int(key.split(".")[0]) >= i:
                raise SkillError(f"Étape {i} : référence à une étape non encore exécutée.")
    success = m.get("success")
    if not isinstance(success, dict) or set(success) - {"step", "status_in", "empty_is_done"} or \
            success.get("step") not in range(len(steps)) or not isinstance(success.get("status_in"), list):
        raise SkillError("Critère de réussite invalide.")
    trigger = m.get("trigger")
    if trigger is not None and (not isinstance(trigger, dict) or int(trigger.get("interval_seconds", 0)) < 3600):
        raise SkillError("Déclencheur : intervalle minimal 1 heure.")
    if m.get("sha256") != files_digest(folder):
        raise SkillError("Empreinte SHA-256 absente ou différente : skill modifié ou non scellé.")
    for case in sorted((folder / "tests").glob("*.json")):
        _check_case(m, json.loads(case.read_text(encoding="utf-8")), case.name)
    return m


def _refs(value):
    if isinstance(value, str):
        for match in REF.finditer(value):
            yield match.group(1), match.group(2)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _refs(v)
    elif isinstance(value, list):
        for v in value:
            yield from _refs(v)


def check_inputs(manifest, inputs):
    if not isinstance(inputs, dict) or set(inputs) != set(manifest["inputs"]):
        raise SkillError("Entrées différentes de celles déclarées.")
    for key, spec in manifest["inputs"].items():
        value = inputs[key]
        if not isinstance(value, str) or not value.strip() or len(value) > int(spec.get("max", 200)) or \
                any(ord(c) < 32 for c in value):
            raise SkillError(f"Entrée {key} invalide.")


def _check_case(manifest, case, name):
    """tests/*.json: {"inputs": {...}, "valid": true|false}. Checks inputs and that every step resolves."""
    try:
        check_inputs(manifest, case["inputs"])
        ok = True
    except SkillError:
        ok = False
    if ok != bool(case.get("valid", True)):
        raise SkillError(f"Test {name} du skill en échec.")
    if ok:
        for step in manifest["steps"]:
            resolve(step["args"], case["inputs"], None)


def _lookup(outputs, key):
    parts = key.split(".")
    value = outputs[int(parts[0])]
    for part in parts[1:]:
        value = value[int(part)] if isinstance(value, list) else value.get(part)
    return value


def _value(kind, key, inputs, outputs, run):
    if kind == "input":
        return inputs[key]
    if kind == "run":
        return run[key]
    return None if outputs is None else _lookup(outputs, key)


def resolve(args, inputs, outputs, run=None):
    """Substitute ${input.x}, ${run.date} and ${steps.N.field}. Values stay data: no shell, no eval, no new tool."""
    run = run or {"date": "1970-01-01"}
    if isinstance(args, str):
        whole = REF.fullmatch(args)
        if whole:
            return _value(whole.group(1), whole.group(2), inputs, outputs, run)
        return REF.sub(lambda mt: str(_value(mt.group(1), mt.group(2), inputs, outputs, run) or ""), args)
    if isinstance(args, dict):
        return {k: resolve(v, inputs, outputs, run) for k, v in args.items()}
    if isinstance(args, list):
        return [resolve(v, inputs, outputs, run) for v in args]
    return args


# ---------------------------------------------------------------- lifecycle (owner commands)
def store(state):
    return Path(state) / "skills"


def draft(db, state, source, now=None):
    """Copy a sealed skill folder into the store as an inactive draft."""
    m = validate(source)
    dest = store(state) / m["id"] / m["version"]
    with transaction(db):
        if db.execute("SELECT 1 FROM skills WHERE name=? AND version=?", (m["id"], m["version"])).fetchone():
            raise SkillError("Cette version existe déjà : une modification crée une nouvelle version.")
        if dest.exists():
            raise SkillError("Dossier de version déjà présent.")
        shutil.copytree(source, dest, symlinks=False)
        os.chmod(dest, 0o700)
        db.execute("INSERT INTO skills(name,version,sha256,level,state,registered_at) VALUES(?,?,?,?, 'draft', ?)",
                   (m["id"], m["version"], m["sha256"], m["level"], int(time.time()) if now is None else now))
        log(db, "skill_draft", detail={"name": m["id"], "version": m["version"], "level": m["level"]}, now=now)
    return {"name": m["id"], "version": m["version"], "sha256": m["sha256"], "level": m["level"], "state": "draft"}


def approve(db, state, name, version, sha256, now=None):
    """The owner approves the exact digest shown; the version becomes the active one."""
    row = db.execute("SELECT * FROM skills WHERE name=? AND version=?", (name, version)).fetchone()
    if row is None or row["state"] not in ("draft", "retired"):
        raise SkillError("Aucun brouillon de skill avec cette version.")
    if sha256 != row["sha256"] or validate(store(state) / name / version)["sha256"] != row["sha256"]:
        raise SkillError("Empreinte différente de celle affichée : approbation refusée.")
    with transaction(db):
        db.execute("UPDATE skills SET active=0 WHERE name=?", (name,))
        db.execute("UPDATE skills SET state='approved',active=1,decided_at=? WHERE name=? AND version=?",
                   (int(time.time()) if now is None else now, name, version))
        log(db, "skill_approved", detail={"name": name, "version": version}, now=now)


def refuse(db, name, version, now=None):
    with transaction(db):
        if db.execute("UPDATE skills SET state='refused',active=0,decided_at=? WHERE name=? AND version=? "
                      "AND state='draft'", (int(time.time()) if now is None else now, name, version)).rowcount != 1:
            raise SkillError("Aucun brouillon à refuser.")
        log(db, "skill_refused", detail={"name": name, "version": version}, now=now)


def rollback(db, name, now=None):
    """Activate the previous approved version; the current one is retired, never deleted."""
    rows = db.execute("SELECT version,active,state FROM skills WHERE name=?", (name,)).fetchall()
    cur = [r["version"] for r in rows if r["active"]]
    older = sorted((r["version"] for r in rows if r["state"] == "approved" and not r["active"]),
                   key=lambda v: tuple(map(int, v.split("."))))
    if not cur or not older:
        raise SkillError("Aucune version précédente approuvée.")
    with transaction(db):
        db.execute("UPDATE skills SET active=0,state='retired' WHERE name=? AND version=?", (name, cur[0]))
        db.execute("UPDATE skills SET active=1 WHERE name=? AND version=?", (name, older[-1]))
        log(db, "skill_rollback", detail={"name": name, "from": cur[0], "to": older[-1]}, now=now)
    return {"name": name, "active": older[-1], "retired": cur[0]}


def set_learnable(db, name, version, sha256, allowed, now=None):
    """Lot-4 style consent: successful runs of this exact version may feed the learning loop (lot 6)."""
    row = db.execute("SELECT sha256 FROM skills WHERE name=? AND version=? AND state='approved'",
                     (name, version)).fetchone()
    if row is None or row["sha256"] != sha256:
        raise SkillError("Skill approuvé introuvable ou empreinte différente.")
    with transaction(db):
        db.execute("UPDATE skills SET learnable=? WHERE name=? AND version=?", (1 if allowed else 0, name, version))
        log(db, "skill_learnable_" + ("granted" if allowed else "withdrawn"), detail={"name": name, "version": version},
            now=now)


def allow_folder(db, folder, now=None):
    path = Path(folder).resolve(strict=True)
    if not path.is_dir():
        raise SkillError("Dossier attendu.")
    folders = set(json.loads(get_control(db, "skill_folders", "[]"))) | {str(path)}
    set_control(db, "skill_folders", json.dumps(sorted(folders)), now)


def listing(db):
    return [dict(r) for r in db.execute("SELECT name,version,sha256,level,state,active,learnable FROM skills "
                                        "ORDER BY name,version")]


# ---------------------------------------------------------------- runs
def run(db, name, inputs, version="active", origin="owner", priority=50, now=None):
    skill = approved_skill(db, "skill:" + name, version)
    if skill is None:
        raise SkillError("Skill non approuvé : un brouillon ne s'exécute jamais.")
    return add_mission(db, KIND, "skill:" + name, version, encode(inputs), origin=origin, priority=priority, now=now)


def attach_trigger(db, state, name, inputs, interval_seconds=None, now=None):
    """Attach an approved skill to a periodic trigger (add_trigger); the active version is resolved at run time."""
    skill = approved_skill(db, "skill:" + name, "active")
    if skill is None:
        raise SkillError("Seul un skill approuvé peut être rattaché à un déclencheur.")
    m = validate(store(state) / name / skill["version"])
    check_inputs(m, inputs)
    interval = interval_seconds or (m.get("trigger") or {}).get("interval_seconds")
    if not interval:
        raise SkillError("Intervalle du déclencheur manquant.")
    return add_trigger(db, KIND, "skill:" + name, "active", encode(inputs), int(interval), now=now)


def execute(db, row, state, now=None):
    """Run one claimed skill_run_v1 mission step by step; resume after the last journaled step."""
    skill = approved_skill(db, row["source"], row["identity"])
    if skill is None:
        return finish(db, row, error="skill_not_approved", retry=False, now=now)
    folder = store(state) / skill["name"] / skill["version"]
    try:
        m = validate(folder)
        if m["sha256"] != skill["sha256"]:
            raise SkillError("changed")
        inputs = json.loads(row["query"])
        check_inputs(m, inputs)
    except (SkillError, OSError, ValueError):
        return finish(db, row, error="skill_changed_or_invalid", retry=False, now=now)
    outputs = []
    done = {r["step"]: r for r in db.execute("SELECT * FROM skill_steps WHERE job=?", (row["id"],))}
    started = int(time.time()) if now is None else now
    run_vars = {"date": time.strftime("%Y-%m-%d", time.localtime(started))}
    ctx = {"state": Path(state), "skill": skill["name"], "now": started, "today": run_vars["date"]}
    for i, step in enumerate(m["steps"]):
        if i in done and done[i]["state"] == "done":
            outputs.append(json.loads(done[i]["output"]))           # resume: never redo a completed step
            continue
        level, _, impl = TOOLS[step["tool"]]
        try:
            out = impl(db, resolve(step["args"], inputs, outputs, run_vars), ctx)
            if len(encode(out)) > MAX_OUTPUT:
                raise SkillError("output limit")
        except (SkillError, QueueError, OSError, ValueError, KeyError, TypeError, IndexError,
                subprocess.SubprocessError):
            with transaction(db):
                db.execute("INSERT OR REPLACE INTO skill_steps(job,step,tool,state,output,ts) VALUES(?,?,?,'failed',NULL,?)",
                           (row["id"], i, step["tool"], int(time.time()) if now is None else now))
                log(db, "skill_step_failed", row["id"], {"step": i, "tool": step["tool"]}, now=now)
            return finish(db, row, error=f"step_{i}_failed", now=now)
        with transaction(db):
            db.execute("INSERT OR REPLACE INTO skill_steps(job,step,tool,state,output,ts) VALUES(?,?,?,'done',?,?)",
                       (row["id"], i, step["tool"], encode(out), int(time.time()) if now is None else now))
            log(db, "skill_step_done", row["id"], {"step": i, "tool": step["tool"]}, now=now)
        outputs.append(out)
        if not renew(db, row, now):
            return "lease_lost"
        if m["success"].get("empty_is_done") and isinstance(out, dict) and out.get("status") == "empty":
            # Nothing to do (e.g. no new file): a completed run, nothing written, never fed to learning.
            return finish(db, row, result={"kind": KIND, "skill": skill["name"], "version": skill["version"],
                                           "sha256": skill["sha256"], "success": True, "skipped": True,
                                           "steps": len(outputs), "final": out}, now=now)
    crit = m["success"]
    ok = isinstance(outputs[crit["step"]], dict) and outputs[crit["step"]].get("status") in crit["status_in"]
    result = {"kind": KIND, "skill": skill["name"], "version": skill["version"], "sha256": skill["sha256"],
              "success": ok, "steps": len(outputs), "final": outputs[-1]}
    if not ok:
        return finish(db, row, result=None, error="success_criterion_not_met", retry=False, now=now)
    return finish(db, row, result=result, now=now)


def learning_records(db):
    """Lot 6 feed: successful runs of skill versions the owner marked learnable (exact digest still approved)."""
    out = []
    for r in db.execute("""SELECT j.id,j.query,j.result FROM jobs j WHERE j.kind=? AND j.state='done'
                           ORDER BY j.finished_at, j.id""", (KIND,)):
        res = json.loads(r["result"])
        if res.get("skipped"):
            continue
        s = db.execute("SELECT learnable,sha256 FROM skills WHERE name=? AND version=? AND state IN ('approved','retired')",
                       (res["skill"], res["version"])).fetchone()
        if s is None or not s["learnable"] or s["sha256"] != res["sha256"]:
            continue
        out.append({"source": "skill", "job": r["id"], "skill": res["skill"], "version": res["version"],
                    "inputs": json.loads(r["query"]), "output": res["final"]})
    return out


# ---------------------------------------------------------------- owner CLI
def seal(folder):
    """Developer helper: write the digest into skill.json (the owner still approves it separately)."""
    path = Path(folder) / "skill.json"
    m = json.loads(path.read_text(encoding="utf-8"))
    m["sha256"] = files_digest(folder)
    path.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return m["sha256"]


def main(argv=None):
    import argparse
    from missions import connect
    p = argparse.ArgumentParser(description="Skills JARVIS (brouillon, approbation, versions, exécution).")
    p.add_argument("--db", required=True, type=Path)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seal").add_argument("folder")
    sub.add_parser("draft").add_argument("folder")
    x = sub.add_parser("approve"); x.add_argument("name"); x.add_argument("version"); x.add_argument("sha256")
    x = sub.add_parser("refuse"); x.add_argument("name"); x.add_argument("version")
    sub.add_parser("rollback").add_argument("name")
    x = sub.add_parser("learnable"); x.add_argument("name"); x.add_argument("version"); x.add_argument("sha256")
    x.add_argument("--withdraw", action="store_true")
    sub.add_parser("allow-folder").add_argument("folder")
    x = sub.add_parser("run"); x.add_argument("name"); x.add_argument("inputs_json")
    x = sub.add_parser("attach"); x.add_argument("name"); x.add_argument("inputs_json")
    x.add_argument("--interval", type=int)
    sub.add_parser("list")
    a = p.parse_args(argv)
    if a.cmd == "seal":
        print(json.dumps({"sha256": seal(a.folder)})); return 0
    state = a.db.parent
    try:
        with connect(a.db) as db:
            out = {
                "draft": lambda: draft(db, state, a.folder),
                "approve": lambda: approve(db, state, a.name, a.version, a.sha256),
                "refuse": lambda: refuse(db, a.name, a.version),
                "rollback": lambda: rollback(db, a.name),
                "learnable": lambda: set_learnable(db, a.name, a.version, a.sha256, not a.withdraw),
                "allow-folder": lambda: allow_folder(db, a.folder),
                "run": lambda: run(db, a.name, json.loads(a.inputs_json)),
                "attach": lambda: attach_trigger(db, state, a.name, json.loads(a.inputs_json), a.interval),
                "list": lambda: listing(db),
            }[a.cmd]()
    except (QueueError, ValueError, OSError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False)); return 2
    print(json.dumps(out, ensure_ascii=False, indent=1)); return 0


if __name__ == "__main__":
    sys.exit(main())
