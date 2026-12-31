import sys
import unittest
from run_limited import run


class DeadlineTests(unittest.TestCase):
    def test_exit_code(self):
        self.assertEqual(run([sys.executable, "-c", "raise SystemExit(7)"], 5), 7)

    def test_timeout(self):
        self.assertEqual(run([sys.executable, "-c", "import time; time.sleep(10)"], 0.1), 124)
