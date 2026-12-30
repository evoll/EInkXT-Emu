import unittest
from unittest.mock import Mock
import artifacts
import fallback_gate as m

TAG = "0.9.9"
SHA = "a" * 40
RUN = 42

class FallbackGateTests(unittest.TestCase):
    def setUp(self):
        self.run = {"id": RUN, "name": "Build & Release", "path": ".github/workflows/build.yml", "event": "push", "head_branch": TAG,
                    "head_sha": SHA, "status": "completed", "run_attempt": 2}
        self.triage = {"status": "completed", "attempt": 2, "jobs": [
            {"state": "allocation-failure"}, {"state": "success"},
            {"state": "inspect-build", "conclusion": "skipped"}]}
        self.base = {n: {"state": "uploaded", "size": 1, "digest": "sha256:"+SHA+"a"*24}
                     for n in artifacts.release.package_names(artifacts.PROJECT, TAG, "base")}
        self.release = Mock()
        self.release.assets.return_value = self.base
        self.api = Mock(return_value=self.run)
        self.resolve = Mock(return_value=SHA)
        self.idle = Mock(return_value=True)
        self.analyze = Mock(return_value=self.triage)

    def verify(self):
        return m.require(TAG, SHA, RUN, api=self.api, analyze=self.analyze,
                         resolve=self.resolve, idle=self.idle, release_factory=lambda *a:self.release)

    def test_confirmed_runner_failure_and_missing_packages(self):
        self.assertEqual(len(self.verify()), 7)

    def test_display_name_does_not_determine_identity(self):
        for name in ("build", "Build & Release", "arbitrary display name"):
            self.run["name"] = name
            self.assertEqual(len(self.verify()), 7)

    def test_reject_impostor_or_missing_path(self):
        self.run["path"] = ".github/workflows/other.yml"
        with self.assertRaises(ValueError):
            self.verify()
        del self.run["path"]
        with self.assertRaises(ValueError):
            self.verify()

    def test_reject_ordinary_push_or_wrong_ref(self):
        self.run["head_branch"] = "main"
        with self.assertRaises(ValueError):
            self.verify()

    def test_reject_compilation_failure_even_with_allocation_failure(self):
        self.triage["jobs"].append({"state": "inspect-build", "conclusion": "failure"})
        with self.assertRaises(ValueError):
            self.verify()

    def test_unconfirmed_capacity_refused(self):
        self.triage["jobs"][0]["state"] = "unassigned-unconfirmed"
        with self.assertRaises(ValueError):
            self.verify()

    def test_complete_release_refused(self):
        self.base.update({n:{"state":"uploaded","size":1,"digest":"sha256:"+"a"*64}
                          for n in artifacts.expected(TAG,SHA)})
        with self.assertRaises(ValueError):
            self.verify()

    def test_release_or_run_changed(self):
        self.api.side_effect=[self.run, dict(self.run,status="in_progress")]
        with self.assertRaises(ValueError):
            self.verify()
