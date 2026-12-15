"""Verify the bounded FINAL-04B documentary overlay; M1 remains independent."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASELINE = '28c35300bfb77be858498ae0a8e03c216a0197e7'
AUTHORIZED = json.loads('{"core":["docs/fusion-01/reference/PR_DRAFT.md","docs/fusion-01/reference/README.md"],"llm":["docs/mission-003d/reference-contract-only/COMPATIBILITE-CORE-004B.md","docs/mission-003d/reference-contract-only/CONTRAT-P2.md","docs/mission-003d/reference-contract-only/RAPPORT.md"],"voice":["docs/mission005g/RESULTATS.md","docs/mission005j/RESULTATS.md"],"interface":["labs/v3/RELEASE-S04.md"]}')


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def require(condition, message):
    if not condition:
        raise ValueError(message)


# GENESIS 1.2 (owner decisions of 2026-12-15: A02 "tower" profile, Athena renamed Pandore). A third, separate,
# content-locked overlay: every changed, added or removed module file is listed with its exact SHA-256 and git mode,
# inside a bounded set of module areas. Nothing else in modules/ may move; FINAL-04B and the Android overlay stay
# exact. Regenerate the manifest with tooling/monorepo/genesis_overlay.py after a reviewed change.
GENESIS_MANIFEST = 'genesis-1.2.overlay.json'
GENESIS_ANCHOR = '078d95d66592d9a7a1ca3ed8089a36dc8ffd062f'   # genesis/1.1-mise-en-service head at branch creation
GENESIS_SCOPE = ('modules/llm/a02/', 'modules/llm/tools/test-a02-', 'modules/voice/expressionRuntime/src/',
                 'modules/voice/voiceSdk/src/', 'modules/voice/voiceStudio/src/', 'modules/voice/voice04Studio/src/',
                 'modules/voice/voiceFinalStudio/', 'modules/interface/labs/v3/app/src/', 'modules/interface/labs/v3/tools/',
                 'modules/interface/app/src/', 'modules/interface/app/build.gradle.kts', 'modules/interface/tools/avatar/',
                 'modules/interface/scripts/', 'modules/core/app/src/', 'modules/core/tools/', 'modules/interface/.gitignore')


def verify_genesis_overlay(historical, android, path=None):
    path = path or ROOT / 'tooling/monorepo' / GENESIS_MANIFEST
    if not path.exists():
        return set(), set()
    require(path.is_file() and not path.is_symlink(), 'invalid GENESIS 1.2 overlay manifest')
    lock = json.loads(path.read_text())
    require(lock.get('schema') == 'jarvis.genesis-1.2.overlay/1' and lock.get('anchor') == GENESIS_ANCHOR,
            'invalid GENESIS 1.2 overlay schema or anchor')
    git(ROOT, 'merge-base', '--is-ancestor', GENESIS_ANCHOR, 'HEAD')
    files, removed = lock.get('files'), lock.get('removed')
    require(isinstance(files, dict) and isinstance(removed, list) and 1 <= len(files) + len(removed) <= 256,
            'invalid GENESIS 1.2 overlay length')
    for name in list(files) + removed:
        require(isinstance(name, str) and re.fullmatch(r'[a-zA-Z0-9._/-]+', name)
                and not any(part in ('', '.', '..') for part in name.split('/')), 'invalid GENESIS 1.2 overlay path')
        require(name.startswith(GENESIS_SCOPE), f'GENESIS 1.2 overlay out of scope: {name}')
        require(name not in historical and name not in android, f'GENESIS 1.2 overlay overlaps another pin: {name}')
    require(not set(files) & set(removed), 'GENESIS 1.2 overlay lists a file as both present and removed')
    for name, entry in files.items():
        require(isinstance(entry, dict) and set(entry) == {'sha256', 'mode'} and entry['mode'] in ('100644', '100755')
                and re.fullmatch(r'[0-9a-f]{64}', entry['sha256']), f'invalid GENESIS 1.2 overlay entry: {name}')
        local = ROOT / name
        require(local.is_file() and not local.is_symlink() and local.resolve().is_relative_to(ROOT / 'modules'),
                f'invalid GENESIS 1.2 overlay file: {name}')
        require(bool(local.stat().st_mode & 0o111) == (entry['mode'] == '100755'), f'GENESIS 1.2 overlay mode mismatch: {name}')
        require(hashlib.sha256(local.read_bytes()).hexdigest() == entry['sha256'], f'GENESIS 1.2 overlay hash mismatch: {name}')
    for name in removed:
        require(not (ROOT / name).exists() and not (ROOT / name).is_symlink(), f'GENESIS 1.2 removed file present: {name}')
        git(ROOT, 'cat-file', '-e', f'{BASELINE}:{name}')
    print(f'PASS: {len(files)} GENESIS 1.2 overlay files and {len(removed)} removals match the content lock')
    return set(files), set(removed)


def verify(upstream):
    monorepo = ROOT / 'tooling/monorepo'
    historical = json.loads((monorepo / 'sources.lock.json').read_text())['modules']
    candidate = json.loads((monorepo / 'sources.candidate.lock.json').read_text())
    require(candidate['schema'] == 'jarvis.final-04b.candidate/1', 'candidate schema')
    require(candidate['baseline'] == BASELINE, 'candidate baseline')
    require(upstream != ROOT and ROOT not in upstream.parents, 'source checkouts must be outside the scan root')
    modules = candidate['modules']
    require(len(modules) == len(historical), 'source count mismatch')
    expected = {f'modules/{key}/{path}' for key, paths in AUTHORIZED.items() for path in paths}
    require(set(candidate['overlay']) == expected, 'candidate overlay allowlist mismatch')
    delta = git(ROOT, 'diff', '--name-only', '--no-renames', '-z', BASELINE, '--', 'modules').split(b'\0')
    untracked = git(ROOT, 'ls-files', '--others', '--exclude-standard', '-z', '--', 'modules').split(b'\0')
    # FINAL-04B stays exact. The later Android branch carries a separate,
    # content-locked overlay restricted to its own V3 Gradle/source/test files.
    extension = monorepo / 'android-integrations.overlay.json'
    extended = set()
    if extension.exists():
        require(extension.is_file() and not extension.is_symlink(), 'invalid Android overlay manifest')
        lock = json.loads(extension.read_text())
        anchor = '31ca515f414d71df9cdfec2f76dbd1190969c91b'
        require(lock['schema'] == 'jarvis.android-integrations.overlay/1' and lock['baseline'] == anchor,
                'invalid Android overlay schema or base')
        git(ROOT, 'merge-base', '--is-ancestor', anchor, 'HEAD')
        files = lock['files']
        require(isinstance(files, dict) and 1 <= len(files) <= 64, 'invalid Android overlay length')
        prefix = 'modules/interface/labs/v3/'
        for path, digest in files.items():
            require(re.fullmatch(r'[a-zA-Z0-9._/-]+', path) and not any(part in ('', '.', '..') for part in path.split('/')),
                    'invalid Android overlay path')
            require(path.startswith(prefix) and (path[len(prefix):] in (
                        'app/build.gradle.kts', 'settings.gradle.kts', 'tools/run_candidate_integrations.sh')
                    or (path.startswith(prefix + 'app/src/') and path.endswith('.kt'))),
                    f'Android overlay out of scope: {path}')
            require(path not in expected, f'Android overlay overlaps a historical pin: {path}')
            local = ROOT / path
            require(local.is_file() and not local.is_symlink() and local.resolve().is_relative_to(ROOT / prefix)
                    and not local.stat().st_mode & 0o111, f'invalid Android overlay file: {path}')
            require(re.fullmatch(r'[0-9a-f]{64}', digest) and hashlib.sha256(local.read_bytes()).hexdigest() == digest,
                    f'Android overlay hash mismatch: {path}')
        extended = set(files)
        print(f'PASS: {len(extended)} Android overlay files match the isolated candidate lock')
    genesis_files, genesis_removed = verify_genesis_overlay(expected, extended)
    require({p.decode() for p in delta + untracked if p} == expected | extended | genesis_files | genesis_removed,
            'unexpected module drift or missing overlay')
    for lock_path in ('sources.lock.json', 'import/IMPORT-MANIFEST.json', 'import/SOURCE-SNAPSHOT-REPORT.json'):
        require((monorepo / lock_path).read_bytes() == git(ROOT, 'show', BASELINE + ':tooling/monorepo/' + lock_path),
                f'original lock/evidence changed: {lock_path}')
    for old, new in zip(historical, modules):
        name = old['id']
        require(all(new[k] == old[k] for k in ('id', 'repository', 'target')), f'{name}: source identity changed')
        original, pin = old['source_sha'], new['source_sha']
        require(original == new['historical_sha'] and re.fullmatch(r'[0-9a-f]{40}', pin), f'{name}: invalid pin')
        require((pin != original) == (name in AUTHORIZED), f'{name}: unexpected repin')
        repo = upstream / name
        require(git(repo, 'rev-parse', 'HEAD').decode().strip() == pin, f'{name}: checked-out SHA mismatch')
        if name in AUTHORIZED:
            data = git(repo, 'cat-file', 'commit', pin).split(b'\n\n',1)[0].splitlines()
            require([line.split()[1].decode() for line in data if line.startswith(b'parent ')] == [original],
                    f'{name}: fix is not a direct child of the historical pin')
        for path in AUTHORIZED.get(name, []):
            relative = f'{old["target"]}/{path}'
            record = git(repo, 'ls-tree', pin, '--', path)
            require(record.startswith(b'100644 blob '), f'{relative}: expected regular documentary file')
            local = ROOT / relative
            require(local.is_file() and not local.is_symlink() and not local.stat().st_mode & 0o111,
                    f'{relative}: invalid candidate file mode')
            content = git(repo, 'show', pin + ':' + path)
            require(local.read_bytes() == content, f'{relative}: blob mismatch')
            require(hashlib.sha256(content).hexdigest() == candidate['overlay'][relative],
                    f'{relative}: manifest hash mismatch')
        print('PIN', name, pin)
    print(f'PASS: {len(expected)} upstream files match; original M1 locks unchanged')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', type=Path, required=True)
    try:
        verify(parser.parse_args().upstream.resolve())
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f'NO-GO: {error}', file=sys.stderr)
        sys.exit(1)
