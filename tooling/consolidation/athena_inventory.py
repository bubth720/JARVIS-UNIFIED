#!/usr/bin/env python3
"""GENESIS 1.2 lot P: inventory of every "Athena" mention, classified living / historical.

Rule (MISSION.md rule 2): history is not rewritten. Reports, evidence, audits, CSVs, measured study resources and
past-mission docs keep "Athena". Living code, settings and visible strings say "Pandore"; what remains there is a
compatibility line marked LEGACY, so that old profiles, styles and files still load.

Usage: athena_inventory.py [--repo NAME=PATH ...] [--out CSV]   (tracked files only, read-only, no network)
"""
import argparse
import csv
from pathlib import Path
import re
import subprocess
import sys

PATTERN = re.compile(r"ath[eé]na", re.I)
HISTORICAL_PARTS = ("docs/", "reports/", "audit/", "evidence/", "preuves/", "captures/", "fixtures/")
HISTORICAL_FILES = (
    # measured CONVERSATION-01 study: keys name the instruction that was measured, never rewritten
    "labs/v3/app/src/test/resources/conv01-instructions.json",
    # past MVP evidence generators: their JSON field is part of signed historical reports
    "core/tools/mvp_kit.py", "core/tools/mvp2_kit.py", "core/tools/mvp3_kit.py", "core/tools/preview_kit.py",
    "integration-lock-v2.json",
)
SELF = ("tooling/consolidation/athena_inventory.py", "docs/genesis-1.2/", "tooling/linux_preview/pandore/",
        "tooling/monorepo/genesis")


def classify(path, line):
    if path.endswith((".csv", ".md")) or any(p in path for p in HISTORICAL_PARTS) or path.endswith(HISTORICAL_FILES):
        if path.startswith(SELF) or "/genesis-1.2/" in path:
            return "genesis-1.2", "Mention volontaire (correspondance, consigne de migration)."
        return "historique", "Conservé tel quel (règle 2 : l'histoire n'est pas réécrite)."
    if path.startswith(SELF):
        return "genesis-1.2", "Code de migration : lit l'ancien nom."
    if re.search(r"conv01|ATHENA_COMPACT|key ATHENA", line):
        return "historique", "Clé de l'étude CONVERSATION-01 mesurée (texte inchangé) : conservée."
    if path.endswith(".gitignore"):
        return "compat", "Fichiers privés sous l'ancien nom : toujours ignorés par Git (protection conservée)."
    if path.endswith("avatar-v2/availability.json"):
        return "compat", "Identifiant de pack (donnée) porté par les packs privés existants : conservé pour les relire."
    if re.search(r"legacy|pandore|renamed|former", line, re.I):
        return "compat", "Ligne de compatibilité marquée LEGACY : l'ancien nom reste lisible puis est migré."
    if "/androidTest/" in path or "/test/" in path:
        if re.search(r"je \(suis\|m'appelle\) ath|ignorer Athéna|never call itself|Athéna\) ", line) or "Ath" in line:
            return "test-mesure", "Test qui vérifie que l'ancien nom n'est pas utilisé, ou fixture de texte : conservé."
    return "vivant", "À renommer en Pandore."


def scan(name, root):
    out = subprocess.run(["git", "-C", str(root), "grep", "-n", "-I", "-i", "-E", "ath[eé]na", "--",
                          ".", ":(exclude)docs/genesis-1.2/INVENTAIRE-ATHENA.csv"],   # not the inventory itself
                         capture_output=True, text=True, check=False).stdout
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    rows = []
    for raw in out.splitlines():
        path, num, text = raw.split(":", 2)
        cls, action = classify(path.removeprefix("modules/"), text) if name == "JARVIS-UNIFIED" else classify(path, text)
        if name != "JARVIS-UNIFIED" and cls in ("vivant", "compat"):
            action += " Dépôt source non modifié : correction livrée dans JARVIS-UNIFIED (instantané modules/)."
        rows.append({"depot": name, "commit": head[:12], "fichier": path, "ligne": int(num), "classe": cls,
                     "action": action, "extrait": text.strip()[:140]})
    return rows


def main(argv=None):
    here = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", action="append", default=[], help="NAME=PATH of an extra checkout to scan")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    repos = [("JARVIS-UNIFIED", here)] + [tuple(r.split("=", 1)) for r in args.repo]
    rows = [row for name, root in repos for row in scan(name, Path(root))]
    fields = ["depot", "commit", "fichier", "ligne", "classe", "action", "extrait"]
    stream = open(args.out, "w", newline="", encoding="utf-8") if args.out else sys.stdout
    with stream:
        w = csv.DictWriter(stream, fields)
        w.writeheader()
        w.writerows(rows)
    totals = {}
    for r in rows:
        totals[(r["depot"], r["classe"])] = totals.get((r["depot"], r["classe"]), 0) + 1
    for (d, c), n in sorted(totals.items()):
        print(f"{d}\t{c}\t{n}", file=sys.stderr)
    return 1 if any(r["depot"] == "JARVIS-UNIFIED" and r["classe"] == "vivant" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
