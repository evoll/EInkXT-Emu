import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock

from github_ledger import GitHubLedger, GitHubStore, BRANCH
from ledger import Ledger
import coordinator as m

REF = "0.9.9"
SHA = "a"*40
OTHER = "b"*40
CONFIG = {"codemagic_app_id": m.APP_ID, "circleci_project_slug": m.PROJECT}
BUDGETS = {"codemagic": {"verified": True, "paid_overage_disabled": True, "remaining_minutes": 250},
           "circleci": {"verified": True, "paid_overage_disabled": True, "remaining_minutes": 150}}


class Store:
    def __init__(self, data):
        self.data = data
        self.generation = 0
        self.lock = threading.Lock()
        self.barrier = None

    def read(self):
        with self.lock:
            snapshot = self.generation, self.data
        if self.barrier:
            self.barrier.wait(timeout=5)
        return snapshot

    def write(self, snapshot, data):
        with self.lock:
            if snapshot != self.generation:
                raise ValueError("Non-fast-forward")
            self.generation += 1
            self.data = data


class GitHubLedgerTests(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"ledger.sqlite"
            Ledger(path, initialize=True).close()
            self.store = Store(path.read_bytes())
        self.ledger = GitHubLedger(self.store)

    def test_race_one_writer(self):
        self.store.barrier = threading.Barrier(2)
        def reserve(commit):
            try:
                GitHubLedger(self.store).reserve(BUDGETS,120,REF,commit,CONFIG)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(reserve,(SHA,OTHER))),1)
        self.store.barrier = None
        self.assertEqual(self.ledger.active()["state"],"reserved")

    def test_durable_before_post_and_no_retry_on_lost_ack(self):
        now=datetime.now(timezone.utc)
        settings={"verified_at":now.isoformat(),"budgets":BUDGETS,"config":CONFIG}
        original=self.store.write
        count=0
        def fail_second(snapshot,data):
            nonlocal count
            count+=1
            original(snapshot,data)
            if count==2:
                raise TimeoutError("Lost acknowledgement")
        self.store.write=fail_second
        post=Mock()
        with self.assertRaises(TimeoutError):
            m.submit(self.ledger,settings,120,REF,SHA,post,{"CODEMAGIC_API_TOKEN":"fake"},now,release_gate=lambda ref,sha: True)
        post.assert_not_called()
        self.assertEqual(self.ledger.active()["state"],"submitting")
        self.assertTrue(m.reconcile_active(self.ledger,post,{})["requires_manual_reconciliation"])
        post.assert_not_called()

    def test_terminal_requires_new_budget(self):
        now=datetime.now(timezone.utc)
        self.ledger.reserve(BUDGETS,120,REF,SHA,CONFIG,verified_at=now.isoformat())
        self.ledger.finish(REF,SHA,"not-started",confirmed_not_started=True)
        with self.assertRaises(ValueError):
            self.ledger.reserve(BUDGETS,120,"0.9.10",OTHER,CONFIG,verified_at=now.isoformat())
        fresh=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()
        self.ledger.reserve(BUDGETS,120,"0.9.10",OTHER,CONFIG,verified_at=fresh)
        self.assertEqual(self.ledger.active()["sha"],OTHER)

    def test_write_never_forces_or_retries(self):
        store=GitHubStore("fake")
        store.api=Mock(side_effect=[{"sha":"b"*40},{"sha":"c"*40},{"sha":"d"*40},
                                    ValueError("Non-fast-forward")])
        with self.assertRaises(ValueError):
            store.write(("a"*40,"e"*40),b"data")
        calls=store.api.call_args_list
        self.assertEqual(len(calls),4)
        self.assertEqual(calls[-1].args,("PATCH","git/refs/heads/"+BRANCH,{"sha":"d"*40,"force":False}))
        self.assertEqual(calls[-2].args[2]["parents"],["a"*40])


if __name__=="__main__":
    unittest.main()
