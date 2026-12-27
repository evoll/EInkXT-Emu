#!/usr/bin/env python3
"""Package thin macOS QEMU/CLI archives and the Universal 2 desktop DMG."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

from stage import PLATFORMS, ROMS, verify_slice

TARGETS = ("xtensa-softmmu", "riscv32-softmmu")
TRIPLETS = {"arm64": "arm64-eink", "x86_64": "x64-eink"}


def prepare(root, project, version, group, platform, filename, manifest):
    artifact = f"dist-{group}-{platform}"
    folder = root / "release-dist" / artifact
    folder.mkdir(parents=True, exist_ok=True)
    (folder / manifest).write_text(f"dist/{artifact}/{filename}\n")
    return folder / filename


def selected_platforms(arch):
    if arch not in ("both", *TRIPLETS):
        raise ValueError(f"Unsupported architecture: {arch}")
    return [(platform, cpu) for platform, cpu in PLATFORMS.items() if arch in ("both", cpu)]


def package_qemu(root, work, project, version, selected="both"):
    for platform, arch in selected_platforms(selected):
        install = work / f"qemu-{arch}"
        plugin = work / f"build-{arch}/contrib/plugins/libheaptrace.dylib"
        verify_slice(plugin, arch)
        triplet = TRIPLETS[arch]
        notices = sorted((work / "installed" / triplet / "share").glob("*/copyright"))
        if not notices:
            raise SystemExit(f"No dependency notices for {triplet}")
        for target in TARGETS:
            binary = install / "bin" / ("qemu-system-" + target.split("-")[0])
            verify_slice(binary, arch)
            backends = subprocess.check_output(
                ["arch", "-" + arch, str(binary), "-machine", "none", "-netdev", "help"],
                text=True)
            if "vmnet-bridged" not in backends.splitlines():
                raise SystemExit(f"{binary} lacks vmnet-bridged")
            name = f"{project}-{target}-{version}-{platform}.tar.xz"
            path = prepare(root, project, version, "qemu-" + target, platform, name,
                           f"file_{platform}_{target}")
            with tarfile.open(path, "w:xz", preset=1) as archive:
                archive.add(binary, arcname="qemu/bin/" + binary.name)
                archive.add(plugin, arcname="qemu/plugins/" + plugin.name)
                # Retain the standalone layout used by the original Build job.
                for rom in ROMS:
                    archive.add(root / "pc-bios" / rom, arcname="qemu/share/qemu/" + rom)
                for notice in notices:
                    archive.add(notice, arcname=f"qemu/licenses/{triplet}/{notice.parent.name}/copyright")
                for name in ("COPYING", "README.md", "EINK-QEMU.md", "eink-qemu"):
                    archive.add(root / name, arcname="qemu/" + name)


def package_cli(root, project, version, selected="both"):
    desktop = root / "eink-qemu/desktop"
    for platform, arch in selected_platforms(selected):
        binary = desktop / f"target/{platform}/release/eink-qemu"
        verify_slice(binary, arch)
        subprocess.run(["arch", "-" + arch, str(binary), "--version"], check=True)
        name = f"{project}-cli-{version}-{platform}.tar.xz"
        path = prepare(root, project, version, "cli", platform, name,
                       f"file_cli_{platform}")
        with tarfile.open(path, "w:xz", preset=1) as archive:
            archive.add(binary, arcname="qemu/bin/eink-qemu")
            archive.add(desktop / "cli/README.md", arcname="qemu/CLI-README.md")
            archive.add(root / "COPYING", arcname="qemu/CLI-COPYING")


def package_desktop(root, project, version):
    platform = "universal-apple-darwin"
    app_dir = root / f"eink-qemu/desktop/target/{platform}/release/bundle/dmg"
    dmgs = list(app_dir.glob("*.dmg"))
    if len(dmgs) != 1:
        raise SystemExit(f"Expected one DMG, found {len(dmgs)}")
    name = f"{project}-desktop-{version}-{platform}.dmg"
    path = prepare(root, project, version, "desktop", platform, name,
                   f"file_desktop_{platform}")
    shutil.copy2(dmgs[0], path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=("qemu", "cli", "desktop"))
    parser.add_argument("--arch", choices=("both", *TRIPLETS), default="both")
    parser.add_argument("--work", type=Path, help="QEMU build directory")
    args = parser.parse_args()
    root = Path.cwd()
    project = os.environ["GITHUB_REPOSITORY"].split("/")[-1]
    version = os.environ["VERSION"].replace("-", "_")
    if args.component == "qemu":
        if args.work is None:
            parser.error("qemu requires --work")
        package_qemu(root, args.work, project, version, args.arch)
    elif args.component == "cli":
        package_cli(root, project, version, args.arch)
    else:
        if args.arch != "both":
            parser.error("desktop always requires both architectures")
        package_desktop(root, project, version)


if __name__ == "__main__":
    main()
