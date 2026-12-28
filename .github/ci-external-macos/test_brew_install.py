import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("brew_install.sh").resolve()


class HomebrewRecoveryTests(unittest.TestCase):
    def run_install(self, mode, refresh=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "brew"
            fake.write_text('''#!/bin/bash
echo "$*" >> "$CALLS"
if [[ "$1" == install ]]; then
    count=$(grep -c '^install ' "$CALLS")
    if [[ "$MODE" == success ]]; then exit 0; fi
    if [[ "$MODE" == unrelated ]]; then echo 'Error: network unavailable'; exit 1; fi
    if [[ "$MODE" == other_link ]]; then
        echo 'Error: Cannot link libtool'
        echo 'Another version is already linked: /opt/homebrew/Cellar/libtool/1'
        exit 1
    fi
    if [[ "$count" == 1 || "$MODE" == retry_fails ]]; then
        echo 'Error: Cannot link ca-certificates'
        echo 'Another version is already linked: /opt/homebrew/Cellar/ca-certificates/2026-12-03'
        exit 1
    fi
elif [[ "$1" == update && "$MODE" == update_fails ]]; then
    exit 1
elif [[ "$1" == link && "$MODE" == link_fails ]]; then
    exit 1
fi
exit 0
''')
            fake.chmod(0o755)
            calls = root / "calls"
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       CALLS=str(calls), MODE=mode)
            args = ["bash", str(SCRIPT)] + (["--update"] if refresh else []) + ["cmake", "meson"]
            result = subprocess.run(args,
                                    env=env, text=True, capture_output=True, timeout=15)
            return result, calls.read_text().splitlines()

    def test_success_needs_no_repair(self):
        result, calls = self.run_install("success")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, ["install cmake meson"])

    def test_explicit_update_before_install(self):
        result, calls = self.run_install("success", refresh=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, ["--version", "update", "--version", "install cmake meson"])

    def test_update_failure_does_not_install(self):
        result, calls = self.run_install("update_fails", refresh=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["--version", "update"])

    def test_repair_after_update_does_not_update_again(self):
        result, calls = self.run_install("conflict", refresh=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls.count("update"), 1)
        self.assertEqual(calls.count("install cmake meson"), 2)

    def test_known_conflict_repairs_once(self):
        result, calls = self.run_install("conflict")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, ["install cmake meson", "unlink ca-certificates",
                                 "link ca-certificates", "postinstall ca-certificates",
                                 "install cmake meson"])

    def test_unrelated_errors_do_not_modify_ca(self):
        for mode in ("unrelated", "other_link"):
            with self.subTest(mode=mode):
                result, calls = self.run_install(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, ["install cmake meson"])

    def test_failed_relink_is_terminal(self):
        result, calls = self.run_install("link_fails")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["install cmake meson", "unlink ca-certificates", "link ca-certificates"])

    def test_failed_retry_is_terminal(self):
        result, calls = self.run_install("retry_fails")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls.count("install cmake meson"), 2)
        self.assertEqual(calls.count("unlink ca-certificates"), 1)


if __name__ == "__main__":
    unittest.main()
