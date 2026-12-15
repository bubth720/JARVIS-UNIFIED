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
    else:
        lines.append(json.dumps(content, ensure_ascii=False))
    return "\n".join(lines) + "\n\n_Généré par un skill approuvé de JARVIS, sans modèle de langue._\n"


# name -> (level, required args, implementation). 0 local, 1 Internet read, 2 delegated reversible, 3 sensitive.
TOOLS = {
    "kiwix.fiche": (0, ("zim", "query"), tool_kiwix_fiche),
    "files.latest": (0, ("folder",), tool_files_latest),
    "document.read": (0, ("folder", "file"), tool_document_read),
    "summary.extractive": (0, ("pages",), tool_summary_extractive),
    "memory.recall": (0, ("session", "question"), tool_memory_recall),
    "outbox.write": (0, ("name", "content"), tool_outbox_write),
    "folder.write": (2, ("folder", "name", "content"), tool_folder_write),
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
    ctx = {"state": Path(state), "skill": skill["name"]}
    started = int(time.time()) if now is None else now
    run_vars = {"date": time.strftime("%Y-%m-%d", time.localtime(started))}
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
