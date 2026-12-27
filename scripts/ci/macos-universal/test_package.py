from pathlib import Path
import shutil
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import package
import stage


class PackageTests(unittest.TestCase):
    def test_select_native_slice(self):
        self.assertEqual(package.selected_platforms("arm64"), [("aarch64-apple-darwin", "arm64")])
        self.assertEqual(package.selected_platforms("x86_64"), [("x86_64-apple-darwin", "x86_64")])
        self.assertEqual(dict(package.selected_platforms("both")), stage.PLATFORMS)
        with self.assertRaises(ValueError):
            package.selected_platforms("invalid")

    def test_six_thin_archives_and_one_universal_dmg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "work"
            desktop = root / "eink-qemu/desktop"
            # Fake, distinguishable per-architecture binaries; real Mach-O
            # checks are required by the macOS workflow, not emulated here.
            def write(path, data):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                return path
            for name in ("COPYING", "README.md", "EINK-QEMU.md", "eink-qemu/run.sh",
                         "eink-qemu/desktop/cli/README.md"):
                write(root / name, name.encode())
            for rom in stage.ROMS:
                write(root / "pc-bios" / rom, rom.encode())
            for platform, arch in stage.PLATFORMS.items():
                for binary in stage.QEMUS:
                    write(work / f"qemu-{arch}/bin/{binary}", f"{binary}:{arch}".encode())
                # Use real archive layout, including the heaptrace plugin.
                write(work / f"build-{arch}/contrib/plugins/{stage.PLUGIN}",
                      f"plugin:{arch}".encode())
                write(work / f"installed/{package.TRIPLETS[arch]}/share/glib/copyright", b"notice")
                write(desktop / f"target/{platform}/release/eink-qemu", f"cli:{arch}".encode())
            dmg = desktop / "target/universal-apple-darwin/release/bundle/dmg/app.dmg"
            write(dmg, b"dmg")
            # Separate clean QEMU checkout in production has no Rust target tree.
            with patch.object(package, "verify_slice") as verify, \
                 patch.object(package.subprocess, "check_output", return_value="vmnet-bridged\n"), \
                 patch.object(package.subprocess, "run"):
                for selected in ("arm64", "x86_64"):
                    package.package_qemu(root, work, "Project", "1.2.3", selected)
                    package.package_cli(root, "Project", "1.2.3", selected)
                    thin = list((root / "release-dist").rglob("*.tar.xz"))
                    platform = next(p for p, cpu in stage.PLATFORMS.items() if cpu == selected)
                    self.assertEqual(len(thin), 3)
                    self.assertTrue(all(p.name.endswith(platform + ".tar.xz") for p in thin))
                    shutil.rmtree(root / "release-dist")
                verify.reset_mock()
                package.package_qemu(root, work, "Project", "1.2.3")
                package.package_cli(root, "Project", "1.2.3")
                self.assertEqual(verify.call_count, 8)
            package.package_desktop(root, "Project", "1.2.3")
            dist = root / "release-dist"
            files = list(dist.rglob("*.tar.xz")) + list(dist.rglob("*.dmg"))
            expected = {"Project-desktop-1.2.3-universal-apple-darwin.dmg"}
            for platform in stage.PLATFORMS:
                for group in ("cli", *package.TARGETS):
                    expected.add(f"Project-{group}-1.2.3-{platform}.tar.xz")
            self.assertEqual({p.name for p in files}, expected)
            self.assertEqual(len(files), 7)
            manifests = list(dist.rglob("file_*"))
            self.assertEqual(len(manifests), 7)
            merged = root / "download"
            merged.mkdir()
            for manifest in manifests:
                path = Path(manifest.read_text().strip())
                self.assertTrue((dist / path.relative_to("dist")).is_file())
            for archive in dist.rglob("*.tar.xz"):
                self.assertNotIn("universal", archive.name)
                shutil.copy2(archive, merged / archive.name)
                with tarfile.open(archive) as tar:
                    names = tar.getnames()
                    bins = [n for n in names if n.startswith("qemu/bin/")]
                    self.assertEqual(len(bins), 1)
                    if "-cli-" not in archive.name:
                        self.assertIn("qemu/eink-qemu/run.sh", names)
                        self.assertIn("qemu/plugins/libheaptrace.dylib", names)
                        self.assertIn("qemu/share/qemu/esp32c3-rom.bin", names)
            # Desktop consumes these exact public artifacts, not rebuilt slices.
            unpacked = root / "slices"
            stage.unpack(merged, unpacked, "Project", "1.2.3")
            for platform, arch in stage.PLATFORMS.items():
                qemu = unpacked / platform / "qemu"
                self.assertEqual((qemu / "bin/eink-qemu").read_bytes(), f"cli:{arch}".encode())
                for binary in stage.QEMUS:
                    self.assertEqual((qemu / "bin" / binary).read_bytes(), f"{binary}:{arch}".encode())
                self.assertEqual((qemu / "plugins" / stage.PLUGIN).read_bytes(),
                                 f"plugin:{arch}".encode())
            # Exercise Desktop staging with fake lipo: verify the two
            # independent payloads (and only those) reach the merge step.
            def fake_merge(inputs, destination):
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"|".join(p.read_bytes() for p in inputs))
            with patch.object(stage, "ROOT", root), patch.object(stage, "merge", fake_merge):
                stage.stage(unpacked, desktop)
            staged = desktop / "src-tauri/qemu"
            self.assertEqual((staged / "bin/eink-qemu").read_bytes(),
                             b"cli:arm64|cli:x86_64")
            for binary in stage.QEMUS:
                self.assertEqual((staged / "bin" / binary).read_bytes(),
                                 f"{binary}:arm64|{binary}:x86_64".encode())
            self.assertEqual((staged / "share/esp32c3-rom.bin").read_bytes(),
                             b"esp32c3-rom.bin")
            self.assertEqual(len(list((staged / "licenses").glob("*/*/copyright"))), 2)
            # Missing input archives must stop staging, never silently make
            # a single-architecture Desktop.
            (merged / "Project-cli-1.2.3-x86_64-apple-darwin.tar.xz").unlink()
            with self.assertRaises(FileNotFoundError):
                stage.unpack(merged, root / "missing", "Project", "1.2.3")


if __name__ == "__main__":
    unittest.main()
