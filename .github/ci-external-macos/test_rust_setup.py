import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SOURCE = Path(__file__).with_name('rust_setup.sh').resolve()


class RustSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.shims = self.root / 'bin'
        self.actual = self.root / 'home' / 'rust toolchain' / 'bin'
        self.shims.mkdir(); self.actual.mkdir(parents=True)
        self.make(self.shims / 'rustup', '''case "$1" in
 toolchain) test "$*" = 'toolchain install 1.101.0 --profile minimal --target aarch64-apple-darwin,x86_64-apple-darwin';;
 which) test "$2 $3" = '--toolchain 1.101.0' || exit 1; printf '%s/%s\\n' "$FAKE_TOOLCHAIN" "$4";;
 target) test "$*" = 'target list --installed --toolchain 1.101.0' || exit 1; printf '%s\\n' "$FAKE_TARGETS";;
 *) exit 1;;
esac''')
        self.make(self.actual / 'cargo', 'printf "cargo 1.101.0 (test)\\n"')
        self.make(self.actual / 'rustc', 'printf "rustc 1.101.0 (test)\\n"')
        self.make(self.shims / 'cargo', 'printf "cargo 0.1.0 (wrong)\\n"')
        self.env = dict(os.environ, PATH=f'{self.shims}:/usr/bin:/bin',
                        FAKE_TOOLCHAIN=str(self.actual), FAKE_TARGETS='aarch64-apple-darwin\nx86_64-apple-darwin')

    def make(self, path, body):
        path.write_text('#!/bin/bash\n' + body + '\n'); path.chmod(0o755)

    def run_setup(self):
        return subprocess.run(['bash','-ec','source "$1"; setup_rust_toolchain 1.101.0; command -v cargo; command -v rustc', 'bash', str(SOURCE)], env=self.env, capture_output=True, text=True)

    def test_pinned_executable_with_spaces_overrides_wrong_shim(self):
        r=self.run_setup(); self.assertEqual(r.returncode,0,r.stderr); self.assertIn(str(self.actual/'cargo'),r.stdout); self.assertIn(str(self.actual/'rustc'),r.stdout)

    def test_missing_cargo_fails_before_build(self):
        (self.actual/'cargo').unlink(); r=self.run_setup(); self.assertNotEqual(r.returncode,0); self.assertIn('executables',r.stderr)

    def test_wrong_version_rejected(self):
        self.make(self.actual/'cargo','printf "cargo 1.100.0 (wrong)\\n"'); r=self.run_setup(); self.assertNotEqual(r.returncode,0); self.assertIn('Unexpected Rust version',r.stderr)

    def test_missing_target_rejected(self):
        self.env['FAKE_TARGETS']='aarch64-apple-darwin'; r=self.run_setup(); self.assertNotEqual(r.returncode,0); self.assertIn('x86_64-apple-darwin',r.stderr)

if __name__ == '__main__': unittest.main()
