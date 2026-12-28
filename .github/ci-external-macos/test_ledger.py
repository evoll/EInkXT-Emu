import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ledger import Ledger

SHA = "a" * 40
OTHER = "b" * 40
TEST = "ci/runner-modernization"
CONFIG = {"codemagic_app_id": "test-app", "circleci_project_slug": "gh/evoll/EInkXT-Emu"}
def budget(minutes):
    return {"remaining_minutes": minutes, "verified": True, "paid_overage_disabled": True}

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.path, initialize=True)
    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()
    def reserve(self, ref=TEST, sha=SHA, primary=250, secondary=150):
        return self.ledger.reserve({"codemagic": budget(primary), "circleci": budget(secondary)},
                                   120, ref, sha, CONFIG)
    def test_missing_database_no_implicit_reset(self):
        with self.assertRaises(ValueError):
            Ledger(self.path.with_name("missing.sqlite"))
    def test_primary_and_reopen_no_duplicate(self):
        self.assertEqual(self.reserve()["provider"], "codemagic")
        other = Ledger(self.path)
        try:
            with self.assertRaises(ValueError):
                other.reserve({"circleci": budget(150)}, 120, TEST, OTHER, CONFIG)
        finally:
            other.close()
        with self.assertRaises(ValueError):
            self.reserve()
    def test_no_capacity_without_reservation(self):
        self.assertEqual(self.reserve(primary=10, secondary=10)["provider"], "none")
        self.assertIsNone(self.ledger.get(TEST, SHA))
        self.assertEqual(self.reserve(primary=10)["provider"], "circleci")
    def test_uncertain_blocks_replay_and_second_provider(self):
        self.reserve()
        self.ledger.begin_submission(TEST, SHA)
        self.ledger.uncertain(TEST, SHA)
        with self.assertRaises(ValueError):
            self.ledger.begin_submission(TEST, SHA)
        with self.assertRaises(ValueError):
            self.reserve(sha=OTHER, primary=0)
        with self.assertRaises(ValueError):
            self.ledger.finish(TEST, SHA, "not-started")
        self.ledger.submitted(TEST, SHA, "remote-build")
        with self.assertRaises(ValueError):
            self.ledger.finish(TEST, SHA, "failed", confirmed_remote_id="wrong")
        self.ledger.finish(TEST, SHA, "failed", confirmed_remote_id="remote-build")
        with self.assertRaises(ValueError):
            self.reserve()
        self.assertEqual(self.reserve(sha=OTHER, primary=0)["provider"], "circleci")
    def test_crash_after_begin_prevents_retry(self):
        self.reserve()
        self.ledger.begin_submission(TEST, SHA)
        other = Ledger(self.path)
        try:
            with self.assertRaises(ValueError):
                other.begin_submission(TEST, SHA)
        finally:
            other.close()
    def test_moved_release_tag_not_rebuilt(self):
        self.reserve("0.9.9")
        self.ledger.finish("0.9.9", SHA, "not-started", confirmed_not_started=True)
        with self.assertRaises(ValueError):
            self.reserve("0.9.9", OTHER)
    def test_race_has_one_winner(self):
        def attempt(sha):
            ledger = Ledger(self.path)
            try:
                ledger.reserve({"codemagic": budget(250), "circleci": budget(150)},
                               120, TEST, sha, CONFIG)
                return True
            except ValueError:
                return False
            finally:
                ledger.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt, (SHA, OTHER))), 1)

if __name__ == "__main__":
    unittest.main()
