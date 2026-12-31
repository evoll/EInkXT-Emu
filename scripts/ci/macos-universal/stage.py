#!/usr/bin/env python3
"""Merge the released thin macOS QEMU and CLI archives for Desktop only."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
PLATFORMS = {"aarch64-apple-darwin": "arm64", "x86_64-apple-darwin": "x86_64"}
ARCHES = tuple(PLATFORMS.values())
ROMS = ("esp32c3-rom.bin", "esp32s3_rev0_rom.bin")
QEMUS = ("qemu-system-xtensa", "qemu-system-riscv32")
PLUGIN = "libheaptrace.dylib"


def output(*args):
    return subprocess.check_output(args, text=True)


def verify_dependencies(path, arches=ARCHES):
    # Static third-party libraries must not introduce runner-specific paths.
    for arch in arches:
        ids = {line.strip() for line in output("otool", "-arch", arch, "-D", str(path)).splitlines()[1:]}
        for line in output("otool", "-arch", arch, "-L", str(path)).splitlines()[1:]:
            name = line.strip().split(" (compatibility", 1)[0]
            if name in ids or name.startswith(("/usr/lib/", "/System/Library/")):
                continue
            raise SystemExit(f"{path} ({arch}) depends on non-system library {name}")


def sign_binary(path):
    # Archive extraction and copy operations can preserve Finder/resource-fork
    # attributes, which codesign rejects even for ad-hoc signatures.
    subprocess.run(["xattr", "-c", str(path)], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", str(path)], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(path)], check=True)


def verify_universal(path):
    if not path.is_file():
        raise SystemExit(f"Missing universal binary: {path}")
    actual = output("lipo", "-archs", str(path)).split()
    if sorted(actual) != sorted(ARCHES):
        raise SystemExit(f"Expected exactly {' '.join(ARCHES)} in {path}, got {' '.join(actual)}")


def verify_slice(path, arch):
    if not path.is_file():
        raise SystemExit(f"Missing slice: {path}")
    if output("lipo", "-archs", str(path)).split() != [arch]:
        raise SystemExit(f"Expected only {arch} in {path}")
    verify_dependencies(path, (arch,))
    sign_binary(path)


def merge(inputs, destination):
    for path in inputs:
        if not path.is_file():
            raise SystemExit(f"Missing slice: {path}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["lipo", "-create", *map(str, inputs), "-output", str(destination)], check=True)
    verify_universal(destination)
    destination.chmod(0o755)
    verify_dependencies(destination)
    sign_binary(destination)


def unpack(archives, destination, project, version):
    """Extract only the known payloads used by Desktop, not source/docs.

    Both QEMU archives intentionally contain common ROMs, plugin and licenses;
    identical duplicate payloads are allowed, inconsistent ones are rejected.
    """
    for platform in PLATFORMS:
        out = destination / platform
        for group in ("cli", "xtensa-softmmu", "riscv32-softmmu"):
            path = archives / f"{project}-{group}-{version}-{platform}.tar.xz"
            with tarfile.open(path, "r:xz") as archive:
                for member in archive:
                    rel = Path(member.name)
                    parts = rel.parts
                    if member.name not in (
                        "qemu/bin/eink-qemu",
                        *(f"qemu/bin/{name}" for name in QEMUS),
                        f"qemu/plugins/{PLUGIN}",
                        *(f"qemu/share/qemu/{name}" for name in ROMS),
                    ) and not (len(parts) == 5 and parts[:2] == ("qemu", "licenses")
                               and parts[-1] == "copyright"):
                        continue
                    if not member.isfile() or rel.is_absolute() or ".." in parts:
                        raise SystemExit(f"Unexpected payload {member.name} in {path}")
                    data = archive.extractfile(member).read()
                    dest = out / rel
                    if dest.exists():
                        if dest.read_bytes() != data:
                            raise SystemExit(f"Conflicting payload {dest}")
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                    dest.chmod(member.mode & 0o777)


def stage(work, desktop):
    staged = desktop / "src-tauri/qemu"
    binaries = desktop / "src-tauri/binaries"
    if staged.exists():
        shutil.rmtree(staged)
    for folder in ("bin", "plugins", "share"):
        (staged / folder).mkdir(parents=True, exist_ok=True)
    binaries.mkdir(parents=True, exist_ok=True)
    roots = [work / platform / "qemu" for platform in PLATFORMS]
    for name in QEMUS:
        merge([root / "bin" / name for root in roots], staged / "bin" / name)
    merge([root / "plugins" / PLUGIN for root in roots], staged / "plugins" / PLUGIN)
    cli = [root / "bin/eink-qemu" for root in roots]
    for source, target in zip(cli, PLATFORMS):
        shutil.copy2(source, binaries / f"eink-qemu-{target}")
    universal_cli = binaries / "eink-qemu-universal-apple-darwin"
    merge(cli, universal_cli)
    shutil.copy2(universal_cli, staged / "bin/eink-qemu")
    for name in ROMS:
        files = [root / "share/qemu" / name for root in roots]
        if files[0].read_bytes() != files[1].read_bytes():
            raise SystemExit(f"ROM differs between architectures: {name}")
        shutil.copy2(files[0], staged / "share" / name)
    shutil.copy2(ROOT / "COPYING", staged / "COPYING")
    for root in roots:
        notices = root / "licenses"
        if not list(notices.glob("*/*/copyright")):
            raise SystemExit(f"No dependency notices in {notices}")
        shutil.copytree(notices, staged / "licenses", dirs_exist_ok=True)


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--verify-universal":
        for path in map(Path, sys.argv[2:]):
            verify_universal(path)
        return
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        raise SystemExit("usage: stage.py ARCHIVE_DIR WORK_DIR | --verify-universal FILE [FILE ...]")
    archives, work = map(Path, sys.argv[1:])
    project = os.environ["GITHUB_REPOSITORY"].split("/")[-1]
    version = os.environ["VERSION"].replace("-", "_")
    unpack(archives, work, project, version)
    stage(work, ROOT / "eink-qemu/desktop")


if __name__ == "__main__":
    main()
