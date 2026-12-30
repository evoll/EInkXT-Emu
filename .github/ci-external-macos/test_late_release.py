import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import artifacts
import late_release as m

TAG = '0.9.9-rc1'
SHA = 'a' * 40
ENV = {'GITHUB_REPOSITORY': m.REPO, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
       'GITHUB_REF': f'refs/tags/{TAG}', 'GITHUB_SHA': SHA}


def asset(name, data):
    return {'name': name, 'state': 'uploaded', 'size': len(data),
            'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}


class FakeRelease:
    def __init__(self):
        self.current = {n: asset(n, b'base') for n in m.release_assets.package_names(
            artifacts.PROJECT, artifacts.version_for(TAG, SHA), 'base')}
        self.uploads = []
        self.data = {}

    def assets(self):
        return self.current.copy()

    def upload(self, path, *, replace=False):
        if path.name in self.current and not replace:
            raise AssertionError('attempted overwrite')
        self.uploads.append((path.name, replace))
        self.data[path.name] = path.read_bytes()
        self.current[path.name] = asset(path.name, self.data[path.name])


class LateReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / 'source'
        source.mkdir()
        self.directory = root / 'output'
        self.names = artifacts.expected(TAG, SHA)
        self.release = FakeRelease()
        for name in self.names:
            (source / name).write_bytes(name.encode())
        artifacts.collect(source, self.directory, SHA, TAG)
        self.preserved = sorted(self.names)[0]
        self.release.current[self.preserved] = asset(self.preserved, b'original github binary')

    def apply(self, **kw):
        args = {'env': ENV, 'resolve': lambda tag: SHA, 'idle': lambda tag, sha: True}
        args.update(kw)
        return m.apply(self.release, self.directory, TAG, SHA, **args)

    def test_only_missing_and_checksum(self):
        original = self.release.current[self.preserved]
        result = self.apply()
        self.assertEqual(set(result['append']), self.names - {self.preserved})
        self.assertEqual(result['preserve'], [self.preserved])
        self.assertEqual(self.release.current[self.preserved], original)
        checksum = f"{artifacts.PROJECT}-{artifacts.version_for(TAG, SHA)}-checksum.sha256"
        self.assertEqual({name for name, _ in self.release.uploads}, self.names - {self.preserved} | {checksum})
        self.assertIn(original['digest'][7:].encode(), self.release.data[checksum])
        self.release.uploads.clear()
        self.apply()
        self.assertEqual(self.release.uploads, [])

    def test_empty_starter_repaired_without_overwriting_uploaded_assets(self):
        starter = sorted(self.names - {self.preserved})[0]
        self.release.current[starter] = {"name": starter, "state": "starter", "size": 0}
        original = self.release.current[self.preserved]
        self.apply()
        self.assertIn((starter, True), self.release.uploads)
        self.assertEqual(self.release.current[self.preserved], original)
        self.assertEqual(self.release.data[starter], (self.directory / starter).read_bytes())
        self.release.uploads.clear()
        self.apply()
        self.assertEqual(self.release.uploads, [])

    def test_branch_or_wrong_sha_denied(self):
        for env in [dict(ENV, GITHUB_REF='refs/heads/ci/runner-modernization'), dict(ENV, GITHUB_SHA='b'*40), dict(ENV, GITHUB_EVENT_NAME='push')]:
            with self.assertRaises(ValueError):
                self.apply(env=env)
        self.assertEqual(self.release.uploads, [])

    def test_missing_base(self):
        del self.release.current[next(iter(self.release.current))]
        with self.assertRaisesRegex(ValueError, 'Missing required'):
            self.apply()
        self.assertEqual(self.release.uploads, [])

    def test_moved_tag_or_active_build(self):
        for kw in [dict(resolve=lambda tag: 'b'*40), dict(idle=lambda tag, sha: False)]:
            with self.assertRaises(ValueError):
                self.apply(**kw)
        self.assertEqual(self.release.uploads, [])

    def test_tampered_package_denied(self):
        (self.directory / self.preserved).write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.apply()
        self.assertEqual(self.release.uploads, [])

    def test_reject_test_ref(self):
        with self.assertRaises(ValueError):
            m.release_version('ci/runner-modernization', SHA)

    def test_run_identity_uses_path_not_display_name(self):
        import json
        run = {'name': 'build', 'path': '.github/workflows/build.yml',
               'head_branch': TAG, 'head_sha': SHA, 'status': 'completed'}
        unrelated = dict(run, name='Build & Release', path='.github/workflows/other.yml',
                         status='in_progress')
        with patch.object(m.release_assets, 'gh', return_value=json.dumps(
                {'total_count': 2, 'workflow_runs': [run, unrelated]})):
            self.assertTrue(m.internal_is_idle(TAG, SHA))
        del run['path']
        with patch.object(m.release_assets, 'gh', return_value=json.dumps(
                {'total_count': 1, 'workflow_runs': [run]})):
            with self.assertRaises(ValueError):
                m.internal_is_idle(TAG, SHA)

    def test_incomplete_history_and_active_run(self):
        run = {'name': 'Build & Release', 'path': '.github/workflows/build.yml', 'head_branch': TAG, 'head_sha': SHA, 'status': 'in_progress'}
        import json
        with patch.object(m.release_assets, 'gh', return_value=json.dumps({'total_count': 1, 'workflow_runs': [run]})):
            self.assertFalse(m.internal_is_idle(TAG, SHA))
        run['status'] = 'completed'
        with patch.object(m.release_assets, 'gh', return_value=json.dumps({'total_count': 1, 'workflow_runs': [run]})):
            self.assertTrue(m.internal_is_idle(TAG, SHA))
        with patch.object(m.release_assets, 'gh', return_value=json.dumps({'total_count': 2, 'workflow_runs': [run]})):
            with self.assertRaises(ValueError):
                m.internal_is_idle(TAG, SHA)


if __name__ == '__main__':
    unittest.main()
