#!/usr/bin/env python3
"""Merge the independently built QEMU and CLI slices into a relocatable bundle."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
WORK = Path(sys.argv[1]).resolve()
DESKTOP = ROOT / "eink-qemu/desktop"
STAGE = DESKTOP / "src-tauri/qemu"
BINARIES = DESKTOP / "src-tauri/binaries"
ARCHES = ("arm64", "x86_64")


def output(*args):
    return subprocess.check_output(args, text=True)


def merge(inputs, destination):
    for path in inputs:
        if not path.is_file():
            raise SystemExit(f"Missing slice: {path}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["lipo", "-create", *map(str, inputs), "-output", str(destination)], check=True)
    subprocess.run(["lipo", str(destination), "-verify_arch", *ARCHES], check=True)
    destination.chmod(0o755)
    verify_dependencies(destination)
    subprocess.run(["codesign", "--force", "--sign", "-", str(destination)], check=True)


def verify_dependencies(path):
    # The static third-party libraries must not introduce runner-specific paths.
    for arch in ARCHES:
        ids = set(output("otool", "-arch", arch, "-D", str(path)).splitlines()[1:])
        for line in output("otool", "-arch", arch, "-L", str(path)).splitlines()[1:]:
            name = line.strip().split(" (compatibility", 1)[0]
            if name in ids or name.startswith(("/usr/lib/", "/System/Library/")):
                continue
            raise SystemExit(f"{path} ({arch}) depends on non-system library {name}")


def main():
    if STAGE.exists():
        shutil.rmtree(STAGE)
    for folder in ("bin", "plugins", "share"):
        (STAGE / folder).mkdir(parents=True, exist_ok=True)
    BINARIES.mkdir(parents=True, exist_ok=True)
    for name in ("qemu-system-xtensa", "qemu-system-riscv32"):
        merge([WORK / f"qemu-{arch}/bin/{name}" for arch in ARCHES], STAGE / "bin" / name)
    merge([WORK / f"build-{arch}/contrib/plugins/libheaptrace.dylib" for arch in ARCHES],
          STAGE / "plugins/libheaptrace.dylib")
    cli = [DESKTOP / f"target/{target}/release/eink-qemu"
           for target in ("aarch64-apple-darwin", "x86_64-apple-darwin")]
    for source, target in zip(cli, ("aarch64-apple-darwin", "x86_64-apple-darwin")):
        shutil.copy2(source, BINARIES / f"eink-qemu-{target}")
    universal_cli = BINARIES / "eink-qemu-universal-apple-darwin"
    merge(cli, universal_cli)
    shutil.copy2(universal_cli, STAGE / "bin/eink-qemu")
    for name in ("esp32c3-rom.bin", "esp32s3_rev0_rom.bin"):
        shutil.copy2(ROOT / "pc-bios" / name, STAGE / "share" / name)
    shutil.copy2(ROOT / "COPYING", STAGE / "COPYING")
    # Keep the notices supplied by every target dependency with the bundle.
    for triplet in ("arm64-eink", "x64-eink"):
        share = WORK / "installed" / triplet / "share"
        notices = sorted(share.glob("*/copyright"))
        if not notices:
            raise SystemExit(f"No dependency notices found in {share}")
        for notice in notices:
            destination = STAGE / "licenses" / triplet / notice.parent.name / "copyright"
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(notice, destination)


if __name__ == "__main__":
    main()
