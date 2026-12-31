#!/usr/bin/env python3
"""Offline tests of the read-only runner triage helper."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('retry_plan', Path(__file__).with_name('macos-retry-plan.py'))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

REPO = 'evoll/EInkXT-Emu'
ERROR = {'message': 'The job was not acquired by Runner of type hosted even after multiple attempts.'}


def job(**overrides):
    return dict({'id': 42, 'name': 'macos-cli', 'labels': ['macos-latest'],
                 'status': 'completed', 'conclusion': 'cancelled', 'runner_id': 0,
                 'runner_name': '', 'steps': [], 'check_run_url': f'https://api.github.com/repos/{REPO}/check-runs/42'}, **overrides)


class RetryPlanTest(unittest.TestCase):
    def test_confirmed_allocation_requires_annotation(self):
        self.assertEqual(mod.classify(job(), [ERROR]), 'allocation-failure')
        self.assertEqual(mod.classify(job()), 'unassigned-unconfirmed')
        self.assertEqual(mod.classify(job(), [{'message': 'Cancelled by user'}]), 'unassigned-unconfirmed')

    def test_build_failure_or_allocated_runner_never_retried(self):
        self.assertEqual(mod.classify(job(conclusion='failure'), [ERROR]), 'inspect-build')
        for changes in ({'runner_id': 99}, {'runner_name': 'mac'}, {'steps': [{'name': 'Checkout'}]}, {'steps': None}):
            self.assertEqual(mod.classify(job(**changes), [ERROR]), 'inspect-cancellation')

    def test_queued_and_nonmac_excluded(self):
        self.assertEqual(mod.classify(job(status='queued', conclusion=None)), 'waiting-for-runner')
        self.assertEqual(mod.classify(job(labels=['ubuntu-24.04']), [ERROR]), 'not-macos')
        self.assertFalse(mod.is_macos_hosted(job(labels=['self-hosted', 'macos-15'])))
        for label in ('macos-15-intel', 'macos-26-intel', 'xcode-27'):
            self.assertTrue(mod.is_macos_hosted(job(labels=[label])))

    def test_retry_command_bounded_to_first_completed_attempt(self):
        args = (REPO, 123, 1, 'completed', job(), 'allocation-failure')
        self.assertEqual(mod.retry_command(*args), 'gh run rerun 123 --job 42 --repo evoll/EInkXT-Emu')
        for attempt, status in [(2, 'completed'), (1, 'in_progress'), (1, 'queued')]:
            self.assertIsNone(mod.retry_command(REPO, 123, attempt, status, job(), 'allocation-failure'))
        self.assertIsNone(mod.retry_command(REPO, 123, 1, 'completed', job(), 'unassigned-unconfirmed'))

    def test_read_only_api_and_pagination(self):
        run = {'run_attempt': 1, 'status': 'completed'}
        with patch.object(mod, 'api', side_effect=[run, [{'jobs': [job()]}, {'jobs': [job(labels=['ubuntu-24.04'])]}], [[ERROR]], run]) as api:
            result = mod.analyze(REPO, 123)
        self.assertEqual(len(result['jobs']), 1)
        self.assertEqual(result['jobs'][0]['state'], 'allocation-failure')
        self.assertIsNotNone(result['jobs'][0]['retry_command'])
        self.assertEqual(api.call_count, 4)

    def test_missing_annotation_access_does_not_authorize_retry(self):
        run = {'run_attempt': 1, 'status': 'completed'}
        denied = mod.subprocess.CalledProcessError(1, ['gh', 'api'])
        with patch.object(mod, 'api', side_effect=[run, [{'jobs': [job()]}], denied, run]):
            result = mod.analyze(REPO, 123)
        self.assertEqual(result['jobs'][0]['state'], 'unassigned-unconfirmed')
        self.assertIsNone(result['jobs'][0]['retry_command'])

    def test_run_change_invalidates_retry(self):
        run = {'run_attempt': 1, 'status': 'completed'}
        with patch.object(mod, 'api', side_effect=[run, [{'jobs': [job()]}], [[ERROR]], {'run_attempt': 2, 'status': 'queued'}]):
            result = mod.analyze(REPO, 123)
        self.assertEqual(result['status'], 'changed-during-inspection')
        self.assertIsNone(result['jobs'][0]['retry_command'])


if __name__ == '__main__':
    unittest.main()
