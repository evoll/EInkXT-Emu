import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("apt-install.sh")

class AptInstallTests(unittest.TestCase):
    def run_case(self, arch, failures):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sudo = work / "sudo"
            sudo.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
log = Path(os.environ["MOCK_LOG"])
rows = json.loads(log.read_text()) if log.exists() else []
rows.append(sys.argv[1:])
log.write_text(json.dumps(rows))
sys.exit(int(len(rows) in json.loads(os.environ["MOCK_FAILURES"])))
""")
            sleep = work / "sleep"
            sleep.write_text("#!/bin/sh\nexit 0\n")
            for p in (sudo, sleep):
                p.chmod(0o755)
            log = work / "log.json"
            result = subprocess.run(["bash", str(SCRIPT), "--no-install-recommends", "libtest-dev"],
                env={**os.environ, "PATH": str(work) + os.pathsep + os.environ["PATH"],
                     "RUNNER_ARCH": arch, "MOCK_LOG": str(log),
                     "MOCK_FAILURES": json.dumps(failures)}, capture_output=True, text=True)
            return result, json.loads(log.read_text())

    def test_arm_network_fallback(self):
        result, calls = self.run_case("ARM64", [1])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 3)
        self.assertNotIn("Acquire::ForceIPv4=true", calls[0])
        self.assertIn("Acquire::ForceIPv4=true", calls[1])
        self.assertIn("Acquire::ForceIPv4=true", calls[2])
        self.assertIn("--error-on=any", calls[0])
        self.assertEqual(calls[2][-4:], ["install", "-y", "--no-install-recommends", "libtest-dev"])

    def test_x64_no_forced_address_family(self):
        result, calls = self.run_case("X64", [1])
        self.assertEqual(result.returncode, 0)
        self.assertFalse(any("Acquire::ForceIPv4=true" in call for call in calls))

    def test_exhausted_update_fails_without_install(self):
        result, calls = self.run_case("ARM64", [1, 2, 3])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(call[-1] == "update" for call in calls))

    def test_install_failure_refreshes_before_retry(self):
        result, calls = self.run_case("ARM64", [2])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[2][-1], "update")

if __name__ == "__main__":
    unittest.main()
