#!/usr/bin/env python3
"""Stage and verify the external builder's exact release package set."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil

spec = importlib.util.spec_from_file_location(
    "release_assets", Path(__file__).resolve().parents[1] / "workflows/scripts/release-assets.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

PROJECT = "EInkXT-Emu"
MANIFEST = "external-macos-manifest.json"


def version_for(ref, sha):
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Invalid commit SHA")
    if ref == "ci/runner-modernization":
        return "g" + sha[:8]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*", ref):
        raise ValueError("Invalid build ref")
    return ref.replace("-", "_")


def expected(ref, sha):
    return set.union(*(release.package_names(PROJECT, version_for(ref, sha), g)
                       for g in release.MAC_GROUPS))


def info(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size == 0:
        raise ValueError(f"Invalid artifact: {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"size": path.stat().st_size, "sha256": digest.hexdigest()}


def collect(source, output, sha, ref):
    names = expected(ref, sha)
    packages = {}
    for path in source.rglob("*"):
        if path.name in names:
            if path.name in packages:
                raise ValueError(f"Duplicate artifact: {path.name}")
            info(path)
            packages[path.name] = path
    if set(packages) != names:
        raise ValueError("Missing artifacts: " + ", ".join(sorted(names - set(packages))))
    output.mkdir()
    for name, path in packages.items():
        shutil.copyfile(path, output / name)
    manifest = {"schema": 1, "project": PROJECT, "sha": sha, "ref": ref,
                "files": {name: info(output / name) for name in sorted(names)}}
    (output / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")
    verify(output, sha, ref)


def verify(directory, sha, ref):
    names = expected(ref, sha)
    if {p.name for p in directory.iterdir()} != names | {MANIFEST}:
        raise ValueError("Unexpected or missing package")
    manifest = directory / MANIFEST
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Invalid manifest")
    data = json.loads(manifest.read_text())
    reference = {"schema": 1, "project": PROJECT, "sha": sha, "ref": ref,
                 "files": {name: info(directory / name) for name in sorted(names)}}
    if data != reference:
        raise ValueError("Manifest identity or checksum mismatch")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["collect", "verify"])
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--ref", required=True)
    args = parser.parse_args()
    if args.command == "collect":
        if args.source is None:
            parser.error("collect requires --source")
        collect(args.source, args.output, args.sha, args.ref)
    else:
        verify(args.output, args.sha, args.ref)


if __name__ == "__main__":
    main()
