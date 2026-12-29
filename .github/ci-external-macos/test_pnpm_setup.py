import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("pnpm_setup.sh").resolve()


class PnpmSetupTests(unittest.TestCase):
    def run_setup(self, mode="ok", pin="pnpm@12.31.0"):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            project = root / "repo" / "desktop"
            project.mkdir(parents=True)
            (root / "package.json").write_text(json.dumps({"packageManager": "yarn@4.1.0"}))
            (project / "package.json").write_text(json.dumps({"packageManager": pin}))
            prefix = root / "private tools"
            commands = root / "provider"
            commands.mkdir()
            calls = root / "calls"
            provider_pnpm = commands / "pnpm"
            provider_pnpm.write_text('#!/bin/bash\necho provider-shim >> "$CALLS"\nexit 1\n')
            provider_pnpm.chmod(0o755)
            npm = commands / "npm"
            npm.write_text('''#!/bin/bash
echo "$PWD" >> "$CALLS"
printf '%s\\n' "$@" >> "$CALLS"
[[ "$MODE" != install_fails ]] || exit 1
[[ "$1" == install && "$2" == --global && "$3" == --prefix && "$5" == --allow-scripts=pnpm@12.31.0 && "$6" == pnpm@12.31.0 ]] || exit 2
[[ "$MODE" != missing_bin ]] || exit 0
mkdir -p "$4/bin"
cat > "$4/bin/pnpm" <<'END'
#!/bin/bash
[[ "$PWD" == "$PROJECT" ]] || exit 3
[[ "$MODE" != version_fails ]] || exit 4
if [[ "$MODE" == wrong_version ]]; then echo 12.30.0; else echo 12.31.0; fi
END
chmod +x "$4/bin/pnpm"
''')
            npm.chmod(0o755)
            env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}",
                       CALLS=str(calls), PROJECT=str(project), MODE=mode)
            result = subprocess.run(["bash", "-ec",
                                     'source "$1"; setup_pnpm 12.31.0 "$2" "$3"; command -v pnpm',
                                     "test", str(SCRIPT), str(project), str(prefix)],
                                    cwd=root, env=env, text=True, capture_output=True, timeout=15)
            return result, calls.read_text().splitlines() if calls.exists() else [], str(project), str(prefix)

    def test_isolated_prefix_and_correct_project(self):
        result, calls, project, prefix = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [project, "install", "--global", "--prefix", prefix,
                                 "--allow-scripts=pnpm@12.31.0", "pnpm@12.31.0"])
        self.assertIn(prefix + "/bin/pnpm", result.stdout)

    def test_mismatch_refuses_install(self):
        result, calls, _, _ = self.run_setup(pin="yarn@4.1.0")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [])

    def test_install_missing_binary_and_version_errors_are_terminal(self):
        for mode in ("install_fails", "missing_bin", "version_fails", "wrong_version"):
            with self.subTest(mode=mode):
                result, calls, _, _ = self.run_setup(mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("provider-shim", calls)


if __name__ == "__main__":
    unittest.main()
