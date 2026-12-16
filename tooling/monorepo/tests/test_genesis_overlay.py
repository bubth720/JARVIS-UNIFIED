"""GENESIS 1.2 content lock for module changes (tower profile, Pandore rename): exact, bounded, tamper-evident."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tooling/monorepo'))
import verify_candidate as v  # noqa: E402

MANIFEST = ROOT / 'tooling/monorepo' / v.GENESIS_MANIFEST
ANDROID = set(json.loads((ROOT / 'tooling/monorepo/android-integrations.overlay.json').read_text())['files'])
HISTORICAL = {f'modules/{k}/{p}' for k, paths in v.AUTHORIZED.items() for p in paths}


class GenesisOverlay(unittest.TestCase):
    def tampered(self, change):
        lock = json.loads(MANIFEST.read_text())
        change(lock)
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'm.json'
        tmp.write_text(json.dumps(lock))
        return tmp

    def test_current_tree_matches_lock_and_no_other_module_drift(self):
        files, removed = v.verify_genesis_overlay(HISTORICAL, ANDROID)
        self.assertTrue(files)
        delta = subprocess.check_output(['git', '-C', str(ROOT), 'diff', '--name-only', '--no-renames', '-z', v.BASELINE,
                                         '--', 'modules']).split(b'\0')
        untracked = subprocess.check_output(['git', '-C', str(ROOT), 'ls-files', '--others', '--exclude-standard', '-z',
                                             '--', 'modules']).split(b'\0')
        self.assertEqual({p.decode() for p in delta + untracked if p}, HISTORICAL | ANDROID | files | removed)

    def test_tampering_is_refused(self):
        first = sorted(json.loads(MANIFEST.read_text())['files'])[0]
        cases = {
            'hash': lambda m: m['files'][first].update(sha256='0' * 64),
            'mode': lambda m: m['files'][first].update(mode='100755' if m['files'][first]['mode'] == '100644' else '100644'),
            'scope': lambda m: m['files'].update({'modules/llm/app/src/main/cpp/bridge.cpp': copy.deepcopy(m['files'][first])}),
            'overlap': lambda m: m['files'].update({sorted(ANDROID)[0]: copy.deepcopy(m['files'][first])}),
            'anchor': lambda m: m.update(anchor='0' * 40),
            'both': lambda m: m['removed'].append(first),
        }
        for name, change in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                v.verify_genesis_overlay(HISTORICAL, ANDROID, self.tampered(change))

    def test_protected_engine_is_not_in_scope(self):
        for path in ('modules/llm/app/src/main/cpp/bridge.cpp', 'modules/llm/app/src/main/cpp/native_configuration.h',
                     'modules/llm/app/src/main/cpp/model_check.h'):
            self.assertFalse(path.startswith(v.GENESIS_SCOPE), path)

    def test_frozen_phone_inputs_still_verify(self):
        """The phone build inputs (frozen V1 / core-memory locks, blob ids) are untouched by GENESIS 1.2: the tower
        profile lives in separate files and the renames avoid every pinned file."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run([sys.executable, str(ROOT / 'modules/interface/labs/v3/tools/prepare_monorepo_sources.py'),
                                  '--monorepo', str(ROOT), '--output', str(Path(tmp) / 'inputs')],
                                 capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn('PASS', out.stdout)
        for pinned in ('modules/llm/a02/native/CMakeLists.txt', 'modules/llm/a02/native/a02_bridge.cpp',
                       'modules/llm/a02/native/a02_snapshot.h'):
            self.assertNotIn(pinned, json.loads(MANIFEST.read_text())['files'], pinned)


if __name__ == '__main__':
    unittest.main()
