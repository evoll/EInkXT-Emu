#!/usr/bin/env python3
"""Package verified Universal 2 desktop, CLI and QEMU builds."""
import os
from pathlib import Path
import shutil
import tarfile

root = Path.cwd()
stage = root / "eink-qemu/desktop/src-tauri/qemu"
dist = root / "release-dist"
project = os.environ["GITHUB_REPOSITORY"].split("/")[-1]
version = os.environ["VERSION"].replace("-", "_")
platform = "universal-apple-darwin"

def prepare(group, filename, manifest):
    folder = dist / group
    folder.mkdir(parents=True, exist_ok=True)
    (folder / manifest).write_text(
        f"dist/dist-{group}-universal-apple-darwin/{filename}\n")
    return folder / filename

app_dir = root / "eink-qemu/desktop/target/universal-apple-darwin/release/bundle/dmg"
dmgs = list(app_dir.glob("*.dmg"))
if len(dmgs) != 1:
    raise SystemExit(f"Expected one DMG, found {len(dmgs)}")
dmg = prepare("desktop", f"{project}-desktop-{version}-{platform}.dmg",
              f"file_desktop_{platform}")
shutil.copy2(dmgs[0], dmg)
cli = prepare("cli", f"{project}-cli-{version}-{platform}.tar.xz",
              f"file_cli_{platform}")
with tarfile.open(cli, "w:xz", preset=1) as archive:
    archive.add(stage / "bin/eink-qemu", arcname="qemu/bin/eink-qemu")
    archive.add(root / "eink-qemu/desktop/cli/README.md", arcname="qemu/CLI-README.md")
    archive.add(root / "COPYING", arcname="qemu/CLI-COPYING")
for target in ("xtensa-softmmu", "riscv32-softmmu"):
    selected = "qemu-system-" + target.split("-")[0]
    group = "qemu-" + target
    filename = f"{project}-{target}-{version}-{platform}.tar.xz"
    path = prepare(group, filename, f"file_{platform}_{target}")
    def keep(info):
        if info.name.startswith("qemu/bin/") and info.name != "qemu/bin/" + selected:
            return None
        return info
    with tarfile.open(path, "w:xz", preset=1) as archive:
        archive.add(stage, arcname="qemu", filter=keep)
        for name in ("README.md", "EINK-QEMU.md"):
            archive.add(root / name, arcname="qemu/" + name)
