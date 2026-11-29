import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tooling/legacy_context'))
sys.path.insert(0, str(ROOT / 'tooling/monorepo'))
import legacy_context as lc  # noqa: E402
from stage_local_sources import excluded  # noqa: E402


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, check=True, text=True).stdout


def committed_tree(dest):
    """The committed tree of HEAD (no untracked or ignored files), as CI sees it."""
    data = subprocess.run(['git', '-C', str(ROOT), 'archive', '--format=tar', 'HEAD'], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(dest, filter='data')
    return Path(dest)


def validator_fails(root):
    p = subprocess.run([sys.executable, '-B', 'scripts/validate_unified.py'], cwd=root, capture_output=True, text=True)
    return p.returncode != 0, p.stderr


class ParityWithValidateUnified(unittest.TestCase):
    """scan() must report a finding exactly when the unchanged validate_unified.py fails on the same tree."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tree = committed_tree(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_parity_on_the_committed_candidate_and_after_removing_each_offending_file(self):
        findings = lc.scan(self.tree)
        failed, err = validator_fails(self.tree)
        self.assertEqual(bool(findings), failed, err)
        if not findings:
            return
        # The first finding reported by the validator is among ours (same file order is not required).
        self.assertTrue(any(f['file'] in err for f in findings), err)
        # Remove the offending files (in this temporary copy only): both must then agree on a clean tree.
        for name in sorted({f['file'] for f in findings}):
            (self.tree / name).unlink()
        self.assertEqual(lc.scan(self.tree), [])
        failed, err = validator_fails(self.tree)
        self.assertFalse(failed, err)

    def test_each_check_kind_is_detected(self):
        bad = self.tree / 'docs' / 'zz-final03a-probe'
        bad.mkdir()
        (bad / 'a.md').write_text('[x](missing.md)\n')
        (bad / 'b.md').write_text('```\nopen fence\n')
        (bad / 'c.json').write_text('{not json')
        try:
            kinds = {f['kind'] for f in lc.scan(self.tree) if f['file'].startswith('docs/zz-final03a-probe/')}
            self.assertEqual(kinds, {'link', 'fence', 'json'})
            self.assertTrue(validator_fails(self.tree)[0])
        finally:
            shutil.rmtree(bad)


class Classification(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        up = Path(self.tmp.name)
        (up / 'voice/deliveries/m').mkdir(parents=True)
        (up / 'voice/deliveries/m/x.zip').write_bytes(b'z')
        (up / 'voice/docs').mkdir(parents=True)
        (up / 'voice/docs/kept.md').write_text('k')
        (up / 'llm/docs').mkdir(parents=True)
        self.up = up

    def tearDown(self):
        self.tmp.cleanup()

    def f(self, file, target, kind='link'):
        return {'file': file, 'kind': kind, 'detail': target}

    def test_four_classes_and_verdict(self):
        r = lc.classify([
            self.f('modules/voice/docs/r.md', '../deliveries/m/x.zip'),     # exists upstream, filtered
            self.f('modules/voice/docs/r.md', 'kept.md'),                    # exists upstream, NOT filtered
            self.f('modules/llm/docs/r.md', 'SOURCES.json'),                 # absent upstream
            self.f('docs/r.md', 'missing.md'),                               # coordination file
            self.f('modules/voice/docs/r.md', '', kind='fence'),             # not a link
        ], self.up, excluded)
        self.assertEqual([x['classification'] for x in r['findings']],
                         ['EXCLUDED_BY_DESIGN', 'IMPORT_REGRESSION', 'UPSTREAM_BROKEN', 'CANDIDATE_DEFECT', 'CANDIDATE_DEFECT'])
        self.assertEqual(r['verdict'], 'NO-GO')

    def test_go_only_when_everything_is_excluded_by_design(self):
        r = lc.classify([self.f('modules/voice/docs/r.md', '../deliveries/m/x.zip')], self.up, excluded)
        self.assertEqual(r['verdict'], 'GO')
        self.assertEqual(lc.classify([], self.up, excluded)['verdict'], 'GO')

    def test_missing_upstream_checkout_is_never_go(self):
        r = lc.classify([self.f('modules/nexus/docs/r.md', 'a.md')], self.up, excluded)
        self.assertEqual(r['findings'][0]['classification'], 'UPSTREAM_NOT_AVAILABLE')
        self.assertEqual(r['verdict'], 'NO-GO')

    def test_escape_above_the_module_root_is_upstream_broken(self):
        r = lc.classify([self.f('modules/voice/r.md', '../../README.md')], self.up, excluded)
        self.assertEqual(r['findings'][0]['classification'], 'UPSTREAM_BROKEN')


class HistoryGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.repo = Path(self.tmp.name)
        git(r, 'init', '-q')
        git(r, 'config', 'user.email', 't@invalid'); git(r, 'config', 'user.name', 't')
        (r / 'tests').mkdir(); (r / 'tests/test_a.py').write_text('assert True\n')
        (r / '.gitignore').write_text('build/\n')
        (r / 'modules/x').mkdir(parents=True); (r / 'modules/x/f.txt').write_text('1')
        git(r, 'add', '-A'); git(r, 'commit', '-qm', 'ref')
        self.ref = git(r, 'rev-parse', 'HEAD').strip()

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self):
        git(self.repo, 'add', '-A'); git(self.repo, 'commit', '-qm', 'c')

    def test_additions_module_changes_and_append_only_gitignore_are_allowed(self):
        (self.repo / '.gitignore').write_text('build/\nmodules/**/build/\n')
        (self.repo / 'modules/x/f.txt').write_text('2')
        (self.repo / 'new.md').write_text('n')
        self.commit()
        r = lc.history(self.repo, self.ref)
        self.assertEqual(r['verdict'], 'GO', r)
        self.assertEqual(r['added'], ['new.md'])

    def test_modified_historical_test_is_refused(self):
        (self.repo / 'tests/test_a.py').write_text('assert 1\n')
        self.commit()
        r = lc.history(self.repo, self.ref)
        self.assertEqual(r['verdict'], 'NO-GO')
        self.assertEqual(r['refused'][0]['file'], 'tests/test_a.py')

    def test_deleted_historical_test_is_refused(self):
        (self.repo / 'tests/test_a.py').unlink()
        self.commit()
        self.assertEqual(lc.history(self.repo, self.ref)['refused'][0]['status'], 'D')

    def test_rewritten_gitignore_is_refused(self):
        (self.repo / '.gitignore').write_text('other/\n')
        self.commit()
        self.assertEqual(lc.history(self.repo, self.ref)['verdict'], 'NO-GO')


if __name__ == '__main__':
    unittest.main()
