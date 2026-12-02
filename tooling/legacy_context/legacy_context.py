#!/usr/bin/env python3
"""FINAL-03A — two-context CI for the historical UNIFIED validators (read-only, stdlib, offline).

Context A (historical): the ORIGINAL commands run unchanged on their reference tree, the pre-import UNIFIED commit
(parent of the M1 import commit). Context B (candidate): the same ORIGINAL commands run unchanged on the monorepo
candidate; this module then explains every finding of `scripts/validate_unified.py` instead of hiding it.

Nothing here replaces, filters or relaxes `scripts/validate_unified.py`. Three read-only tools:

* ``scan``     — the delivery-wide checks of validate_unified.py (credential pattern, JSON parse, Markdown fences,
                 local links), with the same file selection, but reporting ALL findings instead of the first one.
                 tests/test_legacy_context.py proves parity: scan finds something iff validate_unified.py fails.
* ``classify`` — for findings inside ``modules/<id>/`` (imported, byte-identical to the pinned upstream source, see
                 tooling/monorepo/import_manifest.py), resolves the same link in the upstream checkout at the pinned
                 SHA and applies the canonical import filter (tooling/monorepo/stage_local_sources.excluded):
                   EXCLUDED_BY_DESIGN  target exists upstream at the pinned SHA and the import filter removed it;
                   IMPORT_REGRESSION   target exists upstream but the import did not keep it;
                   UPSTREAM_BROKEN     target does not exist upstream either (defect of the source repository);
                   CANDIDATE_DEFECT    any other finding (outside modules/, or not a link).
                 Verdict GO only when every finding is EXCLUDED_BY_DESIGN; otherwise NO-GO with the list.
* ``history``  — diff guard: every file of the reference tree outside modules/ must be byte-identical in the
                 candidate, except an explicit allow-list (append-only .gitignore, named workflow orchestration
                 files). Historical tests, contracts, scripts, registry and docs can therefore not drift silently.
"""
import argparse
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path

LINK = re.compile(r'\]\(([^)]+)\)')
SKIP_PARTS = {'.git', '.audit-cache', '__pycache__', '.venv'}
SUFFIXES = {'.json', '.md', '.py', '.yml', '.yaml', '.txt'}
EXTERNAL = ('http://', 'https://', '#', '/tmp/', '/workspace/')
# Historical files that may legitimately differ in the candidate, and how. Anything else must be identical.
ALLOWED_CHANGES = {
    '.gitignore': 'append-only',                         # build outputs of the imported modules are ignored
    '.github/workflows/monorepo-source-guard.yml': 'orchestration',  # PR #36: full-history checkout
    '.github/workflows/validate-unified.yml': 'orchestration',       # FINAL-03A: two contexts
    '.github/workflows/uni-08-u00.yml': 'orchestration',             # FINAL-03A: two contexts
    '.github/workflows/fusion-02.yml': 'orchestration',              # FINAL-03A: two contexts
}


def _load_helpers(root):
    sys.path.insert(0, str(Path(root) / 'registry/scripts'))
    sys.path.insert(0, str(Path(root) / 'scripts'))
    import update_registry as legacy
    from audit_repos import TOKEN
    return legacy, TOKEN


def scan(root):
    """Same selection and checks as validate_unified.validate_delivery's file loop; returns every finding."""
    root = Path(root)
    legacy, token = _load_helpers(root)
    findings = []
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if not path.is_file() or any(p in SKIP_PARTS for p in rel.parts):
            continue
        if path.suffix not in SUFFIXES:
            continue
        name = rel.as_posix()
        try:
            data = path.read_text()
        except (OSError, UnicodeDecodeError) as e:
            findings.append({'file': name, 'kind': 'unreadable', 'detail': type(e).__name__})
            continue
        if token.search(data):
            findings.append({'file': name, 'kind': 'credential', 'detail': 'pattern matched (value not printed)'})
        if path.suffix == '.json':
            try:
                legacy.read_json(path)
            except Exception as e:  # RegistryError is not a ValueError; validate_unified.py fails on it too
                findings.append({'file': name, 'kind': 'json', 'detail': str(e)[:120]})
        if path.suffix == '.md':
            if data.count('```') % 2:
                findings.append({'file': name, 'kind': 'fence', 'detail': 'unclosed Markdown fence'})
            for target in LINK.findall(data):
                if target.startswith(EXTERNAL):
                    continue
                if not (path.parent / target.split('#')[0]).exists():
                    findings.append({'file': name, 'kind': 'link', 'detail': target})
    return findings


def classify(findings, upstream_root, excluded):
    """upstream_root/<module id>/ = upstream checkout at the pinned SHA; excluded = canonical import filter."""
    out = []
    for f in findings:
        parts = f['file'].split('/')
        c = 'CANDIDATE_DEFECT'
        resolved = None
        if f['kind'] == 'link' and len(parts) > 2 and parts[0] == 'modules':
            module, inner = parts[1], '/'.join(parts[2:])
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(inner), f['detail'].split('#')[0]))
            upstream = Path(upstream_root) / module
            if not upstream.is_dir():
                c = 'UPSTREAM_NOT_AVAILABLE'
            elif resolved.startswith('..') or not (upstream / resolved).exists():
                c = 'UPSTREAM_BROKEN'
            elif excluded(resolved, module):
                c = 'EXCLUDED_BY_DESIGN'
            else:
                c = 'IMPORT_REGRESSION'
        out.append(dict(f, classification=c, upstream_target=resolved))
    verdict = 'GO' if all(x['classification'] == 'EXCLUDED_BY_DESIGN' for x in out) else 'NO-GO'
    return {'verdict': verdict, 'findings': out,
            'counts': {k: sum(1 for x in out if x['classification'] == k) for k in sorted({x['classification'] for x in out})}}


def _git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, check=True).stdout


def history(repo, reference, candidate='HEAD'):
    """Files of `reference` outside modules/ must be identical in `candidate`, except ALLOWED_CHANGES."""
    lines = _git(repo, 'diff', '--name-status', '--no-renames', reference, candidate, '--', '.', ':(exclude)modules').decode().splitlines()
    report = {'reference': _git(repo, 'rev-parse', reference).decode().strip(),
              'candidate': _git(repo, 'rev-parse', candidate).decode().strip(), 'added': [], 'allowed': [], 'refused': []}
    for line in lines:
        status, name = line.split('\t', 1)
        if status == 'A':
            report['added'].append(name)
            continue
        rule = ALLOWED_CHANGES.get(name)
        if status == 'M' and rule == 'append-only':
            old = _git(repo, 'show', f'{reference}:{name}')
            new = _git(repo, 'show', f'{candidate}:{name}')
            (report['allowed'] if new.startswith(old) else report['refused']).append({'file': name, 'rule': rule})
        elif status == 'M' and rule == 'orchestration':
            report['allowed'].append({'file': name, 'rule': rule})
        else:
            report['refused'].append({'file': name, 'status': status})
    report['verdict'] = 'GO' if not report['refused'] else 'NO-GO'
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('classify'); s.add_argument('--root', default='.'); s.add_argument('--upstream', required=True)
    s.add_argument('--output')
    h = sub.add_parser('history'); h.add_argument('--repo', default='.'); h.add_argument('--reference', required=True)
    h.add_argument('--candidate', default='HEAD'); h.add_argument('--output')
    a = p.parse_args(argv)
    if a.cmd == 'classify':
        sys.path.insert(0, str(Path(a.root) / 'tooling/monorepo'))
        from stage_local_sources import excluded
        result = classify(scan(a.root), a.upstream, excluded)
    else:
        result = history(a.repo, a.reference, a.candidate)
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if a.output:
        Path(a.output).write_text(text + '\n')
    print(text)
    print(f"{a.cmd.upper()}: {result['verdict']}", file=sys.stderr)
    return 0 if result['verdict'] == 'GO' else 1


if __name__ == '__main__':
    raise SystemExit(main())
