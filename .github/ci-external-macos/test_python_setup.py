import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("python_setup.sh").resolve()
ARM_HASH = "6481800a99099ac2ec9fb995eb5ac4e44fd978d810219dfcce38a44e1cf20927"
INTEL_HASH = "8605476470d3fedd34330aa4f4180aed2a4202357148b50feb7827382e574c1f"


class PythonSetupTests(unittest.TestCase):
    def run_setup(self, mode="ok", arch="arm64"):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            commands = root / "commands"
            commands.mkdir()
            prefix = root / "isolated"
            calls = root / "calls"
            if mode == "existing":
                prefix.mkdir()
            scripts = {
                "uname": """#!/bin/bash
if [[ "$1" == -s ]]; then echo Darwin; else echo "$ARCH"; fi
""",
                "curl": """#!/bin/bash
echo curl >> "$CALLS"
[[ "$MODE" != download_failed ]] || exit 1
[[ "$@" == *"https://github.com/astral-sh/python-build-standalone/releases/download/20261211/$ARCHIVE"* ]] || exit 2
touch "$ARCHIVE"
""",
                "shasum": """#!/bin/bash
echo checksum >> "$CALLS"
read -r digest file
[[ "$digest" == "$DIGEST" && "$file" == "$ARCHIVE" && "$MODE" != bad_checksum ]]
""",
                "tar": """#!/bin/bash
echo extract >> "$CALLS"
[[ "$MODE" != extract_failed ]] || exit 1
mkdir bin
cat > bin/python3 <<'END'
#!/bin/bash
if [[ "$*" == *"sys.version_info"* ]]; then
  echo interpreter >> "$CALLS"
  [[ "$MODE" != wrong_version && "$MODE" != no_ssl ]]
elif [[ "$*" == *"-m venv"* ]]; then
  echo venv >> "$CALLS"
  [[ "$MODE" != no_venv ]] || exit 1
  mkdir -p "$4/bin"
  cp "$0" "$4/bin/python"
elif [[ "$*" == *"-m pip --version"* ]]; then
  echo pip >> "$CALLS"
  [[ "$MODE" != no_pip ]]
elif [[ "$*" == *"ssl.CERT_REQUIRED"* ]]; then
  echo https >> "$CALLS"
  [[ "$MODE" != bad_tls ]]
else
  exit 2
fi
END
chmod +x bin/python3
""",
                "brew": "#!/bin/bash\nexit 0\n",
            }
            for name, script in scripts.items():
                target = commands / name
                target.write_text(script)
                target.chmod(0o755)
            target_arch = "aarch64" if arch == "arm64" else "x86_64"
            env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}",
                       MODE=mode, ARCH=arch, CALLS=str(calls),
                       ARCHIVE=f"cpython-3.15.3+20261211-{target_arch}-apple-darwin-install_only.tar.gz",
                       DIGEST=ARM_HASH if arch == "arm64" else INTEL_HASH)
            result = subprocess.run(
                ["bash", "-ec", 'source "$1"; setup_python "$2"; printf "%s\\n" "$EINK_BUILD_PYTHON"',
                 "test", str(SCRIPT), str(prefix)], env=env, capture_output=True,
                text=True, timeout=15)
            return result, calls.read_text().splitlines() if calls.exists() else [], str(prefix)

    def test_isolated_verified_python_for_both_hosts(self):
        for arch in ("arm64", "x86_64"):
            with self.subTest(arch=arch):
                result, calls, prefix = self.run_setup(arch=arch)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, ["curl", "checksum", "extract", "interpreter", "venv", "pip", "https"])
                self.assertIn(prefix + "/bin/python3", result.stdout)

    def test_invalid_host_and_existing_directory(self):
        for mode, arch in (("existing", "arm64"), ("ok", "unsupported")):
            with self.subTest(mode=mode, arch=arch):
                result, calls, _ = self.run_setup(mode, arch)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])

    def test_download_checksum_and_extraction_fail_closed(self):
        for mode in ("download_failed", "bad_checksum", "extract_failed"):
            with self.subTest(mode=mode):
                result, calls, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("interpreter", calls)
                if mode != "extract_failed":
                    self.assertNotIn("extract", calls)

    def test_broken_version_ssl_venv_pip_and_tls_stop_before_build(self):
        for mode, last in (("wrong_version", "interpreter"), ("no_ssl", "interpreter"),
                           ("no_venv", "venv"), ("no_pip", "pip"), ("bad_tls", "https")):
            with self.subTest(mode=mode):
                result, calls, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls[-1], last)


if __name__ == "__main__":
    unittest.main()
