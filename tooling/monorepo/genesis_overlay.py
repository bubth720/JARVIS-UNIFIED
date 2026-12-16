"""Regenerate tooling/monorepo/genesis-1.2.overlay.json from the working tree (GENESIS 1.2).

Lists every module file that differs from the FINAL-04B baseline inside GENESIS_SCOPE and outside the two earlier
locks, with its SHA-256 and git mode; files deleted since the baseline go to "removed". Run it only after a
reviewed change: the verifier (verify_candidate.py) then refuses any later drift.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tooling/monorepo'))
import verify_candidate as v  # noqa: E402


def main():
    android = set(json.loads((ROOT / 'tooling/monorepo/android-integrations.overlay.json').read_text())['files'])
    historical = {f'modules/{k}/{p}' for k, paths in v.AUTHORIZED.items() for p in paths}
    changed = subprocess.check_output(['git', '-C', str(ROOT), 'diff', '--name-only', '--no-renames', '-z', v.BASELINE,
                                       '--', 'modules']).split(b'\0')
    untracked = subprocess.check_output(['git', '-C', str(ROOT), 'ls-files', '--others', '--exclude-standard', '-z',
                                         '--', 'modules']).split(b'\0')
    files, removed = {}, []
    for raw in sorted({p for p in changed + untracked if p}):
        name = raw.decode()
        if name in android or name in historical:
            continue
        if not name.startswith(v.GENESIS_SCOPE):
            raise SystemExit(f'Hors du périmètre GENESIS 1.2 : {name}')
        local = ROOT / name
        if not local.exists():
            removed.append(name)
            continue
        mode = '100755' if local.stat().st_mode & 0o111 else '100644'
        files[name] = {'sha256': hashlib.sha256(local.read_bytes()).hexdigest(), 'mode': mode}
    lock = {'schema': 'jarvis.genesis-1.2.overlay/1', 'anchor': v.GENESIS_ANCHOR,
            'decisions': ['2026-12-15: A02 tower profile (lot M)', '2026-12-15: Athena renamed Pandore (lot P)'],
            'files': files, 'removed': removed}
    (ROOT / 'tooling/monorepo' / v.GENESIS_MANIFEST).write_text(json.dumps(lock, indent=1, sort_keys=True) + '\n')
    print(f'{len(files)} fichiers, {len(removed)} suppressions')


if __name__ == '__main__':
    main()
