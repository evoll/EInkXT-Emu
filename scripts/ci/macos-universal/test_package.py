import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

PACKAGE = Path(__file__).with_name("package.py").resolve()


class PackageTests(unittest.TestCase):
    def test_separate_universal_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "eink-qemu/desktop/src-tauri/qemu/bin"
            stage.mkdir(parents=True)
            for name in ("eink-qemu", "qemu-system-xtensa", "qemu-system-riscv32"):
                (stage / name).write_bytes(name.encode())
            dmg = root / "eink-qemu/desktop/target/universal-apple-darwin/release/bundle/dmg"
            dmg.mkdir(parents=True)
            (dmg / "app.dmg").write_bytes(b"dmg")
            for name in ("eink-qemu/desktop/cli/README.md", "COPYING", "README.md", "EINK-QEMU.md"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
            subprocess.run([sys.executable, str(PACKAGE)], cwd=root, check=True,
                           env={**os.environ, "GITHUB_REPOSITORY": "owner/Project", "VERSION": "1.2.3"})
            dist = root / "release-dist"
            self.assertEqual(len(list(dist.rglob("*.dmg"))), 1)
            for group, binary in (("cli", "eink-qemu"),
                                  ("qemu-xtensa-softmmu", "qemu-system-xtensa"),
                                  ("qemu-riscv32-softmmu", "qemu-system-riscv32")):
                archive, = (dist / group).glob("*.tar.xz")
                with tarfile.open(archive) as tar:
                    names = tar.getnames()
                self.assertIn("qemu/bin/" + binary, names)
                self.assertEqual([n for n in names if n.startswith("qemu/bin/")],
                                 ["qemu/bin/" + binary])
            for manifest in dist.rglob("file_*"):
                path = Path(manifest.read_text().strip())
                self.assertTrue((dist / path.relative_to("dist").parts[0].removeprefix("dist-").removesuffix("-universal-apple-darwin") / path.name).is_file())


if __name__ == "__main__":
    unittest.main()
