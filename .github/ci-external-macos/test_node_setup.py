import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("node_setup.sh").resolve()


class NodeSetupTests(unittest.TestCase):
    def run_setup(self, mode="ok"):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            commands = root / "commands"
            commands.mkdir()
            prefix = root / "isolated node"
            calls = root / "calls"
            if mode == "existing":
                prefix.mkdir()
            scripts = {
                "uname": """#!/bin/bash
if [[ "$1" == -s ]]; then echo Darwin; elif [[ "$MODE" == intel ]]; then echo x86_64; else echo arm64; fi
""",
                "curl": """#!/bin/bash
echo curl >> "$CALLS"
[[ "$MODE" != download_failed ]] || exit 1
[[ "$@" == *https://nodejs.org/dist/v26.15.1/node-v26.15.1-darwin-arm64.tar.gz* ]] || exit 2
touch node-v26.15.1-darwin-arm64.tar.gz
""",
                "shasum": """#!/bin/bash
echo checksum >> "$CALLS"
read -r digest file
[[ "$digest" == 61736b6519adcc3142aba5a7cffe0763cd750f96b58a27ea4c95f109d9fe6515 && "$file" == node-v26.15.1-darwin-arm64.tar.gz && "$MODE" != bad_checksum ]]
""",
                "tar": """#!/bin/bash
echo extract >> "$CALLS"
[[ "$MODE" != extract_failed ]] || exit 1
mkdir bin
cat > bin/node <<'END'
#!/bin/bash
if [[ "$MODE" == wrong_version ]]; then echo v26.14.0; else echo v26.15.1; fi
END
printf '#!/bin/bash\n echo 12.2.3\n' > bin/npm
chmod +x bin/node bin/npm
""",
            }
            for name, script in scripts.items():
                target = commands / name
                target.write_text(script)
                target.chmod(0o755)
            env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}",
                       MODE=mode, CALLS=str(calls))
            result = subprocess.run(
                ["bash", "-ec", 'source "$1"; setup_node "$2"; command -v node',
                 "test", str(SCRIPT), str(prefix)],
                env=env, capture_output=True, text=True, timeout=15,
            )
            return result, calls.read_text().splitlines() if calls.exists() else [], str(prefix)

    def test_isolated_verified_node(self):
        result, calls, prefix = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["curl", "checksum", "extract"])
        self.assertIn(prefix + "/bin/node", result.stdout)

    def test_invalid_runner_and_existing_prefix(self):
        for mode in ("intel", "existing"):
            with self.subTest(mode=mode):
                result, calls, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])

    def test_download_and_hash_failure_never_extract(self):
        for mode in ("download_failed", "bad_checksum"):
            with self.subTest(mode=mode):
                result, calls, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("extract", calls)

    def test_extract_and_version_failure(self):
        for mode in ("extract_failed", "wrong_version"):
            with self.subTest(mode=mode):
                result, calls, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("extract", calls)


if __name__ == "__main__":
    unittest.main()
