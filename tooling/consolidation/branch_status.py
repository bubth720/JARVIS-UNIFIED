"""GENESIS 1.1 lot 0: classify every branch of the JARVIS repositories against the consolidated base.

Read-only. Uses `gh api` REST (no GraphQL) and the local Git graph. Classes:
  INTEGRATED          the branch head is contained in the consolidated base (UNIFIED: genesis/1.1 or main;
                      other repositories: the commit imported under modules/ at the pinned SHA)
  INTEGRATED_TREE     same file tree as a commit already integrated (squash or re-push)
  TO_RESUME           commits not integrated and an open PR, or activity in the last 30 days
  OBSOLETE_CANDIDATE  commits not integrated, no open PR, no activity for 30 days (owner decides)
  UNKNOWN             the comparison could not be made (never read as integrated)
"""
import argparse
import csv
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
UNIFIED = "bubth720/JARVIS-UNIFIED"
# Repositories reachable from this session. CORE (JAVIS-Local-v2) is outside its GitHub scope.
SOURCES = {
    "bubth720/JARVIS-LLM": "llm", "bubth720/JARVIS-VOICE": "voice", "bubth720/JARVIS-INTERFACE": "interface",
    "bubth720/JARVIS-NEXUS": "nexus", "bubth720/JARVIS-SERVICES": "services", "bubth720/JARVIS-VOLUTION-": "evolution",
    "bubth720/JARVIS-INTERFACE-": None,
}
STALE_DAYS = 30


def gh(path, paginate=False):
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json", path]
    if paginate:
        cmd.insert(2, "--paginate")
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:200])
    text = out.stdout.strip()
    if paginate and text.startswith("[") and "][" in text:
        text = "[" + text[1:-1].replace("][", ",") + "]"
    return json.loads(text) if text else []


def git(*args):
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True)


def pins():
    lock = json.loads((REPO_ROOT / "tooling/monorepo/sources.lock.json").read_text())
    return {m["repository"]: m["source_sha"] for m in lock["modules"]}


def open_prs(repo):
    try:
        return {p["head"]["ref"]: p["number"] for p in gh(f"repos/{repo}/pulls?state=open&per_page=100", True)}
    except RuntimeError:
        return {}


def classify_time(date, pr, now):
    if pr:
        return "TO_RESUME"
    age = (now - dt.datetime.fromisoformat(date.replace("Z", "+00:00"))).days
    return "TO_RESUME" if age <= STALE_DAYS else "OBSOLETE_CANDIDATE"


def unified_rows(bases, now):
    rows = []
    prs = open_prs(UNIFIED)
    git("fetch", "-q", "origin")
    integrated_trees = set(git("log", "--format=%T", *bases).stdout.split())
    for branch in gh(f"repos/{UNIFIED}/branches?per_page=100", True):
        name, sha = branch["name"], branch["commit"]["sha"]
        info = git("show", "-s", "--format=%cI%x09%T%x09%s", sha).stdout.strip().split("\t")
        if len(info) < 3:
            git("fetch", "-q", "origin", name)
            info = git("show", "-s", "--format=%cI%x09%T%x09%s", sha).stdout.strip().split("\t")
        if len(info) < 3:
            rows.append(["JARVIS-UNIFIED", name, sha, "UNKNOWN", "", "", "commit introuvable localement"])
            continue
        date, tree, subject = info
        if any(git("merge-base", "--is-ancestor", sha, b).returncode == 0 for b in bases):
            status, note = "INTEGRATED", "ancêtre de la base consolidée"
        elif tree in integrated_trees:
            status, note = "INTEGRATED_TREE", "arbre identique à un commit intégré"
        else:
            status = classify_time(date, prs.get(name), now)
            note = f"PR #{prs[name]} ouverte" if name in prs else ""
        rows.append(["JARVIS-UNIFIED", name, sha, status, date[:10], subject[:120], note])
    return rows


def source_rows(repo, pin, now):
    rows = []
    prs = open_prs(repo)
    for branch in gh(f"repos/{repo}/branches?per_page=100", True):
        name, sha = branch["name"], branch["commit"]["sha"]
        short = repo.split("/")[1]
        try:
            commit = gh(f"repos/{repo}/commits/{sha}")
            date, subject = commit["commit"]["committer"]["date"], commit["commit"]["message"].splitlines()[0]
        except RuntimeError as error:
            rows.append([short, name, sha, "UNKNOWN", "", "", str(error)[:80]])
            continue
        if pin is None:
            rows.append([short, name, sha, classify_time(date, prs.get(name), now), date[:10], subject[:120],
                         "aucun module importé depuis ce dépôt"])
            continue
        try:
            cmp = gh(f"repos/{repo}/compare/{pin}...{sha}")
            ahead = cmp["ahead_by"]
        except RuntimeError as error:
            rows.append([short, name, sha, "UNKNOWN", date[:10], subject[:120], str(error)[:80]])
            continue
        if ahead == 0:
            status, note = "INTEGRATED", f"contenu dans l'import {pin[:7]}"
        else:
            status = classify_time(date, prs.get(name), now)
            note = f"{ahead} commit(s) hors import {pin[:7]}" + (f" ; PR #{prs[name]} ouverte" if name in prs else "")
        rows.append([short, name, sha, status, date[:10], subject[:120], note])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base", action="append", default=[], help="branches intégrées de référence (UNIFIED)")
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    bases = args.base or ["HEAD", "origin/main"]
    rows = unified_rows(bases, now)
    locked = pins()
    for repo, module in SOURCES.items():
        rows += source_rows(repo, locked.get(repo) if module else None, now)
    rows.sort(key=lambda r: (r[0], r[1]))
    # Rows of repositories outside this session's scope (CORE: JAVIS-Local-v2) are kept from the previous audit.
    previous = list(csv.reader(args.out.open(newline=""))) if args.out.exists() else []
    kept = [row for row in previous[1:] if row and row[0] == "JAVIS-Local-v2"]
    with args.out.open("w", newline="") as fh:
        out = csv.writer(fh)
        out.writerow(["repo", "branch", "sha", "status", "date", "subject", "note"])
        for row in rows:
            out.writerow(row)
        for row in kept:
            out.writerow(row[:3] + ["UNKNOWN", *row[4:6], "hors périmètre de la session : statut final-01 " + row[3]])
    counts = {}
    for row in rows + [[r[0], "", "", "UNKNOWN"] for r in kept]:
        counts.setdefault(row[0], {}).setdefault(row[3], 0)
        counts[row[0]][row[3]] += 1
    print(json.dumps(counts, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
