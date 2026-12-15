"""JARVIS persistent mission engine (GENESIS Lot B), evolved from the fiche queue.

One SQLite file holds missions, objectives, owner grants, approvals, triggers,
control flags and an append-only journal. The permission decision is pure code,
independent of any language model. Nothing here deletes data by default.
"""
from contextlib import contextmanager, closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
import uuid

SCHEMA_VERSION = 3
MAX_ATTEMPTS = 3
LEASE_SECONDS = 60
MAX_ACTIVE = 1000          # queued + running + awaiting approval; finished missions never block new work
MAX_TRIGGERS = 20
MIN_TRIGGER_INTERVAL = 3600
MAX_GRANT_DAYS = 90
DEFAULT_DAILY_AUTONOMOUS = 50
MIN_FREE_MEMORY = 256 * 1024 * 1024
ACTIVE = ("queued", "running", "awaiting_approval")
FINISHED = ("done", "failed", "expired", "cancelled")

# Mission kinds JARVIS may run. Level: 0 local, 1 Internet read, 2 delegated reversible, 3 sensitive.
# A level-3 kind always needs a per-mission owner approval, whatever grant exists.
# skill_run_v1 (GENESIS 1.1 lot 5): its effective level is the approved skill's level, read from the skills table.
# Learning kinds (lot 6): curation is local (1 = owner-bounded), training uses resources (2), promotion changes
# the answering model and always needs the owner's approval for that very mission (3, decided by the owner).
KINDS = {"extractive_fiche_v1": {"level": 0}, "skill_run_v1": {"level": 0},
         "dataset_curate_v1": {"level": 1}, "train_adapter_v1": {"level": 2}, "promote_adapter_v1": {"level": 3}}

JOBS_V2 = """
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, source TEXT NOT NULL, identity TEXT NOT NULL, query TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN
   ('queued','running','done','failed','awaiting_approval','expired','cancelled')),
 attempts INTEGER NOT NULL DEFAULT 0, lease_seconds INTEGER, token TEXT,
 result TEXT, error TEXT,
 kind TEXT NOT NULL DEFAULT 'extractive_fiche_v1',
 priority INTEGER NOT NULL DEFAULT 50 CHECK(priority BETWEEN 0 AND 100),
 objective TEXT, origin TEXT NOT NULL DEFAULT 'owner' CHECK(origin IN ('owner','trigger')),
 created_at INTEGER, finished_at INTEGER, deadline INTEGER
)"""
TABLES_V2 = """
CREATE TABLE IF NOT EXISTS dedup (id TEXT PRIMARY KEY, state TEXT NOT NULL, archived_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS objectives (
 id TEXT PRIMARY KEY, parent TEXT, description TEXT NOT NULL,
 priority INTEGER NOT NULL CHECK(priority BETWEEN 0 AND 100), budget INTEGER NOT NULL CHECK(budget BETWEEN 1 AND 1000),
 deadline INTEGER, success_done INTEGER, stop_failed INTEGER,
 state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','paused','achieved','stopped')), created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS grants (
 kind TEXT PRIMARY KEY, level INTEGER NOT NULL, granted_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, revoked_at INTEGER);
CREATE TABLE IF NOT EXISTS approvals (job TEXT PRIMARY KEY, decision TEXT NOT NULL CHECK(decision IN ('approved','refused')), decided_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS triggers (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, identity TEXT NOT NULL, query TEXT NOT NULL,
 interval_seconds INTEGER NOT NULL CHECK(interval_seconds >= 3600), next_at INTEGER NOT NULL,
 objective TEXT, enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS control (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS journal (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, event TEXT NOT NULL, job TEXT, detail TEXT);
"""


class QueueError(Exception):
    pass


def now_s(now=None):
    return int(time.time()) if now is None else now


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def open_private(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        os.close(fd)
        raise QueueError("Le fichier d'état doit être privé (0600) et appartenir à l'opérateur.")
    return fd


@contextmanager
def connect(path):
    # The database stores volunteered queries, archive paths and excerpts.
    path = Path(path)
    if path.parent.stat().st_mode & 0o077:
        raise QueueError("Le dossier de la base doit être privé (0700).")
    os.close(open_private(path))
    with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")   # forgotten memories are overwritten on disk
        migrate(db, path)
        yield db


@contextmanager
def worker_lock(path):
    fd = open_private(Path(path).with_name(Path(path).name + ".worker.lock"))
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield fd
    finally:
        os.close(fd)


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def log(db, event, job=None, detail=None, now=None):
    # Codes and identifiers only: never the query text or an excerpt.
    db.execute("INSERT INTO journal(ts,event,job,detail) VALUES(?,?,?,?)",
               (now_s(now), event, job, encode(detail) if detail is not None else None))


# Schema 3 (GENESIS 1.1 lots 4-6): consented memory, skills and learning, in the same database so backups, restores,
# updates and rollbacks cover it. See tooling/linux_preview/memory/consented_memory.py.
TABLES_V3 = """
CREATE TABLE IF NOT EXISTS memories (
 id TEXT PRIMARY KEY, revision INTEGER NOT NULL, content TEXT NOT NULL, digest TEXT NOT NULL,
 scope TEXT NOT NULL CHECK(scope IN ('GENERAL','PREFERENCE','SENSITIVE')), preference_key TEXT,
 created_at INTEGER NOT NULL, expires_at INTEGER, suspended INTEGER NOT NULL DEFAULT 0,
 consent_session TEXT NOT NULL, consent_at INTEGER NOT NULL,
 learnable INTEGER NOT NULL DEFAULT 0 CHECK(learnable IN (0,1)), learnable_at INTEGER, learnable_digest TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS memories_pref ON memories(preference_key) WHERE preference_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS memory_pending (
 id TEXT PRIMARY KEY, session TEXT NOT NULL, content TEXT NOT NULL, digest TEXT NOT NULL, scope TEXT NOT NULL,
 preference_key TEXT, replaces TEXT, replaces_revision INTEGER, created_at INTEGER NOT NULL,
 consent_deadline INTEGER NOT NULL, expires_at INTEGER);
CREATE TABLE IF NOT EXISTS memory_sessions (session TEXT PRIMARY KEY, opened_at INTEGER NOT NULL, excluded TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS skills (
 name TEXT NOT NULL, version TEXT NOT NULL, sha256 TEXT NOT NULL, level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 3),
 state TEXT NOT NULL CHECK(state IN ('draft','approved','refused','retired')), active INTEGER NOT NULL DEFAULT 0,
 learnable INTEGER NOT NULL DEFAULT 0, registered_at INTEGER NOT NULL, decided_at INTEGER, PRIMARY KEY(name, version));
CREATE UNIQUE INDEX IF NOT EXISTS skills_active ON skills(name) WHERE active=1;
CREATE TABLE IF NOT EXISTS skill_steps (
 job TEXT NOT NULL, step INTEGER NOT NULL, tool TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('done','failed')),
 output TEXT, ts INTEGER NOT NULL, PRIMARY KEY(job, step));
CREATE TABLE IF NOT EXISTS adapters (
 id TEXT PRIMARY KEY, student TEXT NOT NULL, dataset_sha256 TEXT NOT NULL, adapter_sha256 TEXT,
 state TEXT NOT NULL CHECK(state IN ('trained','evaluated','rejected','awaiting_owner','promoted','retired','rolled_back')),
 metrics TEXT, previous TEXT, created_at INTEGER NOT NULL, promoted_at INTEGER, decided_at INTEGER);
CREATE TABLE IF NOT EXISTS feedback (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, adapter TEXT, verdict TEXT NOT NULL CHECK(verdict IN ('ok','a_revoir')));
"""


def _create(db, script):
    for statement in script.split(";"):
        if statement.strip():
            db.execute(statement)


# ---------------------------------------------------------------- migrations
def migrate(db, path=None):
    """Stepwise, versioned migration (0 -> 2 -> 3); a verified private backup is taken before touching data."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise QueueError(f"Base créée par une version plus récente (schéma {version}) : mise à jour requise.")
    if version == SCHEMA_VERSION:
        return
    existing = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
    if existing and path is not None:
        # Versioned migration with a verified private backup taken first (GENESIS §17.5).
        backup = Path(path).with_name(Path(path).name + f".schema{version}.bak")
        if not backup.exists():
            backup_to(db, backup)
    with transaction(db):
        moved = None
        if version < 2:
            if existing:
                db.execute("ALTER TABLE jobs RENAME TO jobs_v1")
            db.execute(JOBS_V2)
            _create(db, TABLES_V2)
            if existing:
                db.execute("""INSERT INTO jobs(id,source,identity,query,state,attempts,lease_seconds,token,result,error)
                              SELECT id,source,identity,query,state,attempts,lease_seconds,token,result,error FROM jobs_v1""")
                moved = db.execute("SELECT count(*) FROM jobs_v1").fetchone()[0]
                db.execute("DROP TABLE jobs_v1")
        if version < 3:
            _create(db, TABLES_V3)
        if existing:
            if moved is None:
                moved = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
            log(db, "schema_migrated", detail={"from": version, "to": SCHEMA_VERSION, "missions": moved})
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


# ---------------------------------------------------------------- control
def get_control(db, key, default=None):
    row = db.execute("SELECT value FROM control WHERE key=?", (key,)).fetchone()
    return default if row is None else row[0]


def set_control(db, key, value, now=None):
    with transaction(db):
        db.execute("INSERT INTO control(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        log(db, f"control_{key}", detail=value, now=now)


def halted(db):
    if get_control(db, "emergency_stop") == "1":
        return "emergency_stop"
    if get_control(db, "paused") == "1":
        return "paused"
    return None


def pause(db, now=None):
    set_control(db, "paused", "1", now)


def emergency_stop(db, now=None):
    set_control(db, "emergency_stop", "1", now)


def resume(db, now=None):
    # Only the owner resumes; it clears both the pause and the emergency stop.
    with transaction(db):
        db.execute("DELETE FROM control WHERE key IN ('paused','emergency_stop')")
        log(db, "control_resumed", now=now)


# ---------------------------------------------------------------- permissions
def grant(db, kind, level, days, now=None):
    if kind not in KINDS:
        raise QueueError("Type de mission inconnu.")
    if not 0 <= level <= 2 or level < KINDS[kind]["level"]:
        raise QueueError("Niveau d'autorisation invalide (0 à 2 ; le niveau 3 exige une validation par mission).")
    if not 1 <= days <= MAX_GRANT_DAYS:
        raise QueueError(f"Durée d'autorisation : 1 à {MAX_GRANT_DAYS} jours, toujours limitée.")
    t = now_s(now)
    with transaction(db):
        db.execute("""INSERT INTO grants(kind,level,granted_at,expires_at,revoked_at) VALUES(?,?,?,?,NULL)
                      ON CONFLICT(kind) DO UPDATE SET level=excluded.level,granted_at=excluded.granted_at,
                      expires_at=excluded.expires_at,revoked_at=NULL""", (kind, level, t, t + days * 86400))
        log(db, "grant", detail={"kind": kind, "level": level, "days": days}, now=t)


def revoke(db, kind, now=None):
    with transaction(db):
        db.execute("UPDATE grants SET revoked_at=? WHERE kind=? AND revoked_at IS NULL", (now_s(now), kind))
        log(db, "revoke", detail={"kind": kind}, now=now)


def approved_skill(db, source, identity):
    """The approved skill a skill_run_v1 mission names: source 'skill:<name>', identity 'active' or a version."""
    if not isinstance(source, str) or not source.startswith("skill:"):
        return None
    name = source[6:]
    if identity == "active":
        return db.execute("SELECT * FROM skills WHERE name=? AND active=1 AND state='approved'", (name,)).fetchone()
    return db.execute("SELECT * FROM skills WHERE name=? AND version=? AND state='approved'", (name, identity)).fetchone()


def decide(db, kind, origin, now=None, source=None, identity=None):
    """Return 'allow', 'approval' or 'deny:<reason>'. Silence is never an authorization."""
    spec = KINDS.get(kind)
    if spec is None:
        return "deny:unknown_kind"
    level = spec["level"]
    if kind == "skill_run_v1":
        skill = approved_skill(db, source, identity)
        if skill is None:
            return "deny:skill_not_approved"          # drafts, refused and retired skills never run
        level = max(level, skill["level"])
    if level >= 3:
        return "approval"
    if origin == "owner":
        return "allow"
    row = db.execute("SELECT level,expires_at,revoked_at FROM grants WHERE kind=?", (kind,)).fetchone()
    if row is None:
        return "deny:no_grant"
    if row["revoked_at"] is not None:
        return "deny:grant_revoked"
    if row["expires_at"] <= now_s(now):
        return "deny:grant_expired"
    if row["level"] < level:
        return "deny:grant_level"
    return "allow"


def decide_approval(db, job, approved, now=None):
    t = now_s(now)
    with transaction(db):
        row = db.execute("SELECT state,deadline FROM jobs WHERE id=?", (job,)).fetchone()
        if row is None or row["state"] != "awaiting_approval":
            raise QueueError("Aucune mission en attente de validation avec cet identifiant.")
        if row["deadline"] is not None and row["deadline"] <= t:
            raise QueueError("Validation expirée : la mission ne sera pas exécutée.")
        db.execute("INSERT OR REPLACE INTO approvals(job,decision,decided_at) VALUES(?,?,?)",
                   (job, "approved" if approved else "refused", t))
        db.execute("UPDATE jobs SET state=?,finished_at=?,error=? WHERE id=?",
                   ("queued", None, None, job) if approved else ("cancelled", t, "refused_by_owner", job))
        log(db, "approval" if approved else "refusal", job, now=t)


# ---------------------------------------------------------------- objectives
def create_objective(db, description, priority=50, budget=20, deadline=None, success_done=None, stop_failed=None,
                     parent=None, now=None):
    if not description or len(description) > 500:
        raise QueueError("Description d'objectif vide ou trop longue (500 caractères).")
    if parent is not None and db.execute("SELECT 1 FROM objectives WHERE id=?", (parent,)).fetchone() is None:
        raise QueueError("Objectif parent introuvable.")
    oid = uuid.uuid4().hex[:16]
    with transaction(db):
        db.execute("""INSERT INTO objectives(id,parent,description,priority,budget,deadline,success_done,stop_failed,created_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                   (oid, parent, description, priority, budget, deadline, success_done, stop_failed, now_s(now)))
        log(db, "objective_created", detail={"id": oid, "parent": parent}, now=now)
    return oid


def objective_status(db, oid):
    row = db.execute("SELECT * FROM objectives WHERE id=?", (oid,)).fetchone()
    if row is None:
        raise QueueError("Objectif introuvable.")
    counts = dict(db.execute("SELECT state,count(*) FROM jobs WHERE objective=? GROUP BY state", (oid,)).fetchall())
    total = sum(counts.values())
    value = dict(row)
    value.update(missions=counts, progress=(counts.get("done", 0) / value["success_done"]) if value["success_done"] else None,
                 children=[r[0] for r in db.execute("SELECT id FROM objectives WHERE parent=?", (oid,))],
                 budget_left=value["budget"] - total)
    return value


def set_objective_state(db, oid, state, now=None):
    with transaction(db):
        if db.execute("UPDATE objectives SET state=? WHERE id=?", (state, oid)).rowcount != 1:
            raise QueueError("Objectif introuvable.")
        log(db, "objective_" + state, detail={"id": oid}, now=now)


def _evaluate_objective(db, oid, now):
    if oid is None:
        return
    row = db.execute("SELECT state,success_done,stop_failed FROM objectives WHERE id=?", (oid,)).fetchone()
    if row is None or row["state"] != "active":
        return
    counts = dict(db.execute("SELECT state,count(*) FROM jobs WHERE objective=? GROUP BY state", (oid,)).fetchall())
    if row["stop_failed"] and counts.get("failed", 0) >= row["stop_failed"]:
        db.execute("UPDATE objectives SET state='stopped' WHERE id=?", (oid,))
        log(db, "objective_stopped", detail={"id": oid, "reason": "stop_condition"}, now=now)
    elif row["success_done"] and counts.get("done", 0) >= row["success_done"]:
        db.execute("UPDATE objectives SET state='achieved' WHERE id=?", (oid,))
        log(db, "objective_achieved", detail={"id": oid}, now=now)


# ---------------------------------------------------------------- missions
def mission_id(kind, source, identity, query, extra=None):
    key = [kind, source, identity, query] if extra is None else [kind, source, identity, query, *extra]
    return hashlib.sha256(encode(key).encode()).hexdigest()


def add_mission(db, kind, source, identity, query, origin="owner", priority=50, objective=None, deadline=None,
                extra=None, now=None):
    """Idempotent: the same request returns the same id, even after it finished or was archived."""
    t = now_s(now)
    job = mission_id(kind, source, identity, query, extra)
    with transaction(db):
        if db.execute("SELECT 1 FROM jobs WHERE id=?", (job,)).fetchone() or \
                db.execute("SELECT 1 FROM dedup WHERE id=?", (job,)).fetchone():
            return job
        verdict = decide(db, kind, origin, t, source, identity)
        if verdict.startswith("deny"):
            log(db, "mission_denied", job, {"reason": verdict[5:], "origin": origin}, now=t)
            raise QueueError(f"Mission refusée par le moteur de permissions ({verdict[5:]}).")
        if origin == "trigger" and halted(db):
            raise QueueError("Autonomie suspendue : aucune mission automatique n'est créée.")
        if objective is not None:
            obj = db.execute("SELECT state,budget FROM objectives WHERE id=?", (objective,)).fetchone()
            if obj is None or obj["state"] != "active":
                raise QueueError("Objectif absent ou inactif.")
            if db.execute("SELECT count(*) FROM jobs WHERE objective=?", (objective,)).fetchone()[0] >= obj["budget"]:
                raise QueueError("Budget de missions de l'objectif épuisé.")
        marks = ",".join("?" * len(ACTIVE))
        if db.execute(f"SELECT count(*) FROM jobs WHERE state IN ({marks})", ACTIVE).fetchone()[0] >= MAX_ACTIVE:
            raise QueueError("File pleine (1 000 missions actives maximum par base).")
        if origin == "trigger":
            quota = int(get_control(db, "daily_autonomous_quota", DEFAULT_DAILY_AUTONOMOUS))
            today = db.execute("SELECT count(*) FROM jobs WHERE origin='trigger' AND created_at>?", (t - 86400,)).fetchone()[0]
            if today >= quota:
                log(db, "quota_reached", job, {"quota": quota}, now=t)
                raise QueueError("Quota quotidien de missions autonomes atteint.")
        state = "awaiting_approval" if verdict == "approval" else "queued"
        db.execute("""INSERT INTO jobs(id,source,identity,query,state,kind,priority,objective,origin,created_at,deadline)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                   (job, source, identity, query, state, kind, priority, objective, origin, t, deadline))
        log(db, "mission_added", job, {"kind": kind, "origin": origin, "state": state}, now=t)
    return job


LEARNING_KINDS = ("dataset_curate_v1", "train_adapter_v1", "promote_adapter_v1")


def claim(db, now=None, kinds=None, lease=LEASE_SECONDS):
    """Take the next queued mission, optionally restricted to some kinds (each service runs its own kinds)."""
    t = now_s(now)
    with transaction(db):
        db.execute(
            """UPDATE jobs SET state=CASE WHEN attempts >= ? THEN 'failed' ELSE 'queued' END,
               finished_at=CASE WHEN attempts >= ? THEN ? ELSE NULL END,
               token=NULL,lease_seconds=NULL,error='interrupted' WHERE state='running' AND lease_seconds<=?""",
            (MAX_ATTEMPTS, MAX_ATTEMPTS, t, t),
        )
        for row in db.execute("""SELECT id FROM jobs WHERE state IN ('queued','awaiting_approval')
                                 AND deadline IS NOT NULL AND deadline<=?""", (t,)).fetchall():
            db.execute("UPDATE jobs SET state='expired',finished_at=?,error='deadline' WHERE id=?", (t, row["id"]))
            log(db, "mission_expired", row["id"], now=t)
        if halted(db):
            return None
        only = "" if kinds is None else f" AND j.kind IN ({','.join('?' * len(kinds))})"
        row = db.execute(f"""SELECT j.* FROM jobs j LEFT JOIN objectives o ON o.id=j.objective
                            WHERE j.state='queued' AND (j.objective IS NULL OR o.state='active'){only}
                            ORDER BY j.priority DESC, COALESCE(o.priority,50) DESC, j.rowid LIMIT 1""",
                         tuple(kinds or ())).fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        db.execute("UPDATE jobs SET state='running',attempts=attempts+1,token=?,lease_seconds=? WHERE id=?",
                   (token, t + lease, row["id"]))
        log(db, "mission_claimed", row["id"], {"attempt": row["attempts"] + 1}, now=t)
    return dict(row, token=token, attempts=row["attempts"] + 1)


def finish(db, row, result=None, error=None, retry=True, now=None):
    t = now_s(now)
    state = "done" if error is None else ("queued" if retry and row["attempts"] < MAX_ATTEMPTS else "failed")
    with transaction(db):
        saved = db.execute(
            """UPDATE jobs SET state=?,result=?,error=?,token=NULL,lease_seconds=NULL,finished_at=?
               WHERE id=? AND state='running' AND token=? AND lease_seconds>?""",
            (state, encode(result) if result is not None else None, error,
             None if state == "queued" else t, row["id"], row["token"], t),
        )
        if saved.rowcount != 1:
            log(db, "lease_lost", row["id"], now=t)
            return "lease_lost"
        log(db, "mission_" + state, row["id"], {"error": error} if error else None, now=t)
        _evaluate_objective(db, row.get("objective"), t)
    return state


def renew(db, row, now=None):
    """Extend the lease of a running multi-step mission; False if the lease was lost meanwhile."""
    t = now_s(now)
    return db.execute("UPDATE jobs SET lease_seconds=? WHERE id=? AND state='running' AND token=? AND lease_seconds>?",
                      (t + LEASE_SECONDS, row["id"], row["token"], t)).rowcount == 1


def status(db, job):
    row = db.execute("""SELECT id,kind,state,attempts,result,error,priority,objective,origin,created_at,finished_at,deadline
                        FROM jobs WHERE id=?""", (job,)).fetchone()
    if row is None:
        tomb = db.execute("SELECT id,state,archived_at FROM dedup WHERE id=?", (job,)).fetchone()
        if tomb is None:
            raise QueueError("Mission introuvable.")
        return dict(tomb, archived=True)
    value = {k: row[k] for k in ("id", "state", "attempts", "result", "error")}
    if value["result"] is not None:
        value["result"] = json.loads(value["result"])
    return value


def details(db, job):
    value = status(db, job)
    row = db.execute("SELECT kind,priority,objective,origin,created_at,finished_at,deadline FROM jobs WHERE id=?", (job,)).fetchone()
    if row is not None:
        value.update(dict(row))
    return value


# ---------------------------------------------------------------- retention
def retention_preview(db, older_than_days, now=None):
    if not 1 <= older_than_days <= 3650:
        raise QueueError("Ancienneté : 1 à 3650 jours.")
    cutoff = now_s(now) - older_than_days * 86400
    marks = ",".join("?" * len(FINISHED))
    rows = db.execute(f"""SELECT state,count(*) FROM jobs WHERE state IN ({marks}) AND finished_at IS NOT NULL
                          AND finished_at<? GROUP BY state""", (*FINISHED, cutoff)).fetchall()
    counts = dict(rows)
    token = hashlib.sha256(encode([cutoff, sorted(counts.items())]).encode()).hexdigest()[:12]
    return {"cutoff": cutoff, "archivable": counts, "total": sum(counts.values()),
            "active_kept": db.execute(f"SELECT count(*) FROM jobs WHERE state IN ({','.join('?' * len(ACTIVE))})",
                                      ACTIVE).fetchone()[0],
            "confirm": token}


def retention_apply(db, older_than_days, confirm, now=None):
    """Archive finished missions shown by the preview. Their ids stay as tombstones so deduplication holds."""
    preview = retention_preview(db, older_than_days, now)
    if confirm != preview["confirm"]:
        raise QueueError("Confirmation absente ou périmée : relancez l'aperçu.")
    t = now_s(now)
    marks = ",".join("?" * len(FINISHED))
    with transaction(db):
        db.execute(f"""INSERT OR IGNORE INTO dedup(id,state,archived_at) SELECT id,state,? FROM jobs
                       WHERE state IN ({marks}) AND finished_at IS NOT NULL AND finished_at<?""", (t, *FINISHED, preview["cutoff"]))
        gone = db.execute(f"""DELETE FROM jobs WHERE state IN ({marks}) AND finished_at IS NOT NULL AND finished_at<?""",
                          (*FINISHED, preview["cutoff"])).rowcount
        log(db, "retention_applied", detail={"archived": gone, "older_than_days": older_than_days}, now=t)
    return {"archived": gone}


# ---------------------------------------------------------------- triggers
def add_trigger(db, kind, source, identity, query, interval_seconds, objective=None, now=None):
    if interval_seconds < MIN_TRIGGER_INTERVAL:
        raise QueueError("Intervalle minimal d'un déclencheur : 1 heure.")
    if db.execute("SELECT count(*) FROM triggers WHERE enabled=1").fetchone()[0] >= MAX_TRIGGERS:
        raise QueueError(f"{MAX_TRIGGERS} déclencheurs actifs au maximum.")
    if kind not in KINDS:
        raise QueueError("Type de mission inconnu.")
    t = now_s(now)
    tid = uuid.uuid4().hex[:16]
    with transaction(db):
        db.execute("""INSERT INTO triggers(id,kind,source,identity,query,interval_seconds,next_at,objective,created_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""", (tid, kind, source, identity, query, interval_seconds, t, objective, t))
        log(db, "trigger_added", detail={"id": tid, "kind": kind, "interval": interval_seconds}, now=t)
    return tid


def disable_trigger(db, tid, now=None):
    with transaction(db):
        if db.execute("UPDATE triggers SET enabled=0 WHERE id=?", (tid,)).rowcount != 1:
            raise QueueError("Déclencheur introuvable.")
        log(db, "trigger_disabled", detail={"id": tid}, now=now)


def free_memory():
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return None


def tick(db, now=None, memory=None):
    """Turn due triggers into missions, once per period (idempotent across restarts)."""
    t = now_s(now)
    stop = halted(db)
    if stop:
        return {"state": stop, "created": []}
    memory = free_memory() if memory is None else memory
    if memory is None or memory < MIN_FREE_MEMORY:
        with transaction(db):
            log(db, "tick_skipped", detail={"reason": "resources"}, now=t)
        return {"state": "resources_low", "created": []}
    created, denied = [], []
    for trig in db.execute("SELECT * FROM triggers WHERE enabled=1 AND next_at<=? ORDER BY next_at", (t,)).fetchall():
        period = t // trig["interval_seconds"]
        try:
            job = add_mission(db, trig["kind"], trig["source"], trig["identity"], trig["query"], origin="trigger",
                              objective=trig["objective"], extra=["trigger", trig["id"], period], now=t)
            created.append(job)
        except QueueError as error:
            denied.append({"trigger": trig["id"], "reason": str(error)})
        with transaction(db):
            # Advance even when refused: a denied trigger never retries in a tight loop.
            db.execute("UPDATE triggers SET next_at=? WHERE id=?", (t + trig["interval_seconds"], trig["id"]))
    return {"state": "ok", "created": created, "denied": denied}


# ---------------------------------------------------------------- supervision
def overview(db, now=None):
    t = now_s(now)
    states = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state").fetchall())
    grants = [dict(r, active=r["revoked_at"] is None and r["expires_at"] > t) for r in db.execute("SELECT * FROM grants")]
    return {
        "schema": db.execute("PRAGMA user_version").fetchone()[0],
        "autonomy": halted(db) or "running",
        "missions": states,
        "awaiting_approval": [r[0] for r in db.execute("SELECT id FROM jobs WHERE state='awaiting_approval' LIMIT 20")],
        "archived": db.execute("SELECT count(*) FROM dedup").fetchone()[0],
        "objectives": [dict(r) for r in db.execute("SELECT id,description,state,priority FROM objectives ORDER BY created_at")],
        "triggers": [dict(r) for r in db.execute("SELECT id,kind,interval_seconds,next_at,enabled FROM triggers")],
        "grants": grants,
        "anomalies": [dict(r) for r in db.execute(
            """SELECT ts,event,job FROM journal WHERE event IN ('mission_failed','mission_expired','lease_lost',
               'mission_denied','quota_reached','tick_skipped') ORDER BY seq DESC LIMIT 10""")],
        "resources": {"mem_available_bytes": free_memory(), "load1": os.getloadavg()[0]},
    }


def journal(db, limit=50):
    return [dict(r) for r in db.execute("SELECT seq,ts,event,job,detail FROM journal ORDER BY seq DESC LIMIT ?", (limit,))]


# ---------------------------------------------------------------- backup / restore (GENESIS §16, §17.5, §17.6)
def backup_to(db, dest):
    dest = Path(dest)
    if dest.exists():
        raise QueueError("La destination de sauvegarde existe déjà.")
    os.close(open_private(dest))
    with closing(sqlite3.connect(dest)) as out:
        db.backup(out)
        if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise QueueError("Sauvegarde corrompue.")
    return {"path": str(dest), "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
            "schema": db.execute("PRAGMA user_version").fetchone()[0],
            "missions": db.execute("SELECT count(*) FROM jobs").fetchone()[0]}


def verify_backup(src):
    with closing(sqlite3.connect(f"file:{Path(src)}?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise QueueError("Sauvegarde corrompue : restauration refusée.")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise QueueError("Sauvegarde d'une version plus récente : restauration refusée.")
        has_jobs = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
        if not has_jobs:
            raise QueueError("Ce fichier n'est pas une base JARVIS.")
        return {"schema": version, "missions": db.execute("SELECT count(*) FROM jobs").fetchone()[0]}


def restore(path, src):
    """Replace the live base by a verified backup; the replaced base is kept for rollback."""
    path, src = Path(path), Path(src)
    expected = verify_backup(src)
    with worker_lock(path) as fd:
        if fd is None:
            raise QueueError("Un traitement est en cours : restauration refusée.")
        keep = path.with_name(path.name + f".before-restore-{int(time.time())}")
        with closing(sqlite3.connect(path)) as live:
            backup_to(live, keep)
        with closing(sqlite3.connect(f"file:{src}?mode=ro", uri=True)) as source, closing(sqlite3.connect(path)) as live:
            source.backup(live)
    with connect(path) as db:
        got = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
        if got != expected["missions"]:
            raise QueueError("Restauration non conforme : nombre de missions différent.")
        with transaction(db):
            log(db, "restored", detail={"missions": got, "schema_before": expected["schema"]})
    return {"restored_missions": got, "previous_kept_at": str(keep)}
