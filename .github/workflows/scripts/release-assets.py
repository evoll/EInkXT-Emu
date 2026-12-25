#!/usr/bin/env python3
"""Publish verified macOS artifacts and refresh the checksum of a version-tag release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote

MAC_GROUPS = ("qemu", "cli", "desktop")
TARGETS = ("xtensa-softmmu", "riscv32-softmmu")
MAC_PLATFORMS = ("aarch64-apple-darwin", "x86_64-apple-darwin")
NATIVE_QEMU = ("x86_64-linux-gnu", "aarch64-linux-gnu", "x86_64-w64-mingw32")
NATIVE_APP = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
              "x86_64-pc-windows-msvc")


def package_names(project, version, group):
    def archive(component, platform):
        return f"{project}-{component}-{version}-{platform}.tar.xz"

    if group == "qemu":
        return {archive(target, platform) for target in TARGETS for platform in MAC_PLATFORMS}
    if group == "cli":
        return {archive("cli", platform) for platform in MAC_PLATFORMS}
    if group == "desktop":
        return {f"{project}-desktop-{version}-universal-apple-darwin.dmg"}
    if group == "base":
        return ({archive(target, platform) for target in TARGETS for platform in NATIVE_QEMU}
                | {archive("cli", platform) for platform in NATIVE_APP}
                | {f"{project}-desktop-{version}-{platform}.deb" for platform in NATIVE_APP[:2]}
                | {f"{project}-desktop-{version}-{NATIVE_APP[2]}-setup.exe",
                   f"{project}-{version}-src.tar.xz"})
    raise ValueError(f"Unknown package group: {group}")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def asset_digest(asset):
    digest = asset.get("digest")
    if (asset.get("state") != "uploaded" or not asset.get("size", 0)
            or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
        raise ValueError(f"Release asset is incomplete or has no SHA-256: {asset['name']}")
    return digest[7:]


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def json_pages(text):
    """Decode the consecutive JSON arrays emitted by gh api --paginate."""
    decoder = json.JSONDecoder()
    while text.strip():
        page, end = decoder.raw_decode(text.lstrip())
        if not isinstance(page, list):
            raise ValueError("Expected a JSON array from the release-assets API")
        yield page
        text = text.lstrip()[end:]


class Release:
    def __init__(self, repo, tag):
        self.repo, self.tag = repo, tag

    def assets(self):
        release = json.loads(gh("api", f"repos/{self.repo}/releases/tags/{quote(self.tag, safe='')}"))
        if release.get("tag_name") != self.tag or release.get("draft") or release.get("immutable"):
            raise ValueError("Expected an existing, published, mutable release for this tag")
        # Paginate rather than assuming release.assets contains all assets.
        pages = json_pages(gh("api", "--paginate",
                              f"repos/{self.repo}/releases/{release['id']}/assets?per_page=100"))
        assets = {}
        for page in pages:
            for asset in page:
                if asset["name"] in assets:
                    raise ValueError(f"Duplicate published asset: {asset['name']}")
                assets[asset["name"]] = asset
        return assets

    def upload(self, path, *, replace=False):
        args = ["release", "upload", self.tag, str(path), "--repo", self.repo]
        if replace:
            args.append("--clobber")
        gh(*args)


def local_packages(root, expected):
    packages = {}
    for path in root.rglob("*"):
        if path.is_file() and path.name in expected:
            if path.name in packages or path.stat().st_size == 0:
                raise ValueError(f"Duplicate or empty artifact: {path.name}")
            packages[path.name] = path
    if missing := expected - packages.keys():
        raise ValueError(f"Missing artifacts: {', '.join(sorted(missing))}")
    return packages


def prepare_base(dist, source, output, project, version):
    """Stage only the 12 native packages and source, regardless of artifact layout."""
    expected = package_names(project, version, "base")
    source_name = f"{project}-{version}-src.tar.xz"
    if source.name != source_name or not source.is_file() or source.stat().st_size == 0:
        raise ValueError(f"Missing or invalid source archive: {source}")
    packages = local_packages(dist, expected - {source_name})
    packages[source_name] = source
    manifest = "".join(f"# {name}: {path.stat().st_size} bytes\n"
                       f"{sha256(path)} *{name}\n" for name, path in sorted(packages.items()))
    output.mkdir()
    for name, path in packages.items():
        shutil.move(path, output / name)
    (output / f"{project}-{version}-checksum.sha256").write_text(manifest, encoding="utf-8")


def publish_group(release, root, expected):
    packages = local_packages(root, expected)
    current = release.assets()
    pending = []
    # Check every local asset before publishing any of them. A retry of an
    # already successful upload is a no-op, not a destructive overwrite.
    for name, path in sorted(packages.items()):
        asset = current.get(name)
        digest = sha256(path)
        if asset is None:
            pending.append((path, False))
        elif asset.get("state") == "starter" and asset.get("size") == 0:
            # GitHub can leave an empty starter after a failed upload.
            pending.append((path, True))
        elif asset_digest(asset) != digest or asset["size"] != path.stat().st_size:
            raise ValueError(f"Existing release asset differs: {name}; refusing to overwrite it")
    for path, replace in pending:
        release.upload(path, replace=replace)


def checksum_content(assets, project, version, required_groups):
    expected = package_names(project, version, "base")
    required = expected.copy()
    for group in MAC_GROUPS:
        names = package_names(project, version, group)
        expected |= names
        if group in required_groups:
            required |= names
    # Include any successfully uploaded macOS package, even from a partially
    # failed group. Never list a starter or a package that doesn't exist.
    present = {name for name in expected if name in assets and assets[name].get("state") == "uploaded"}
    if missing := required - present:
        raise ValueError(f"Missing required release assets: {', '.join(sorted(missing))}")
    return "".join(f"# {name}: {assets[name]['size']} bytes\n"
                   f"{asset_digest(assets[name])} *{name}\n" for name in sorted(present))


def refresh_checksum(release, directory, project, version, required_groups):
    current = release.assets()
    content = checksum_content(current, project, version, required_groups)
    path = directory / f"{project}-{version}-checksum.sha256"
    path.write_text(content, encoding="utf-8")
    existing = current.get(path.name)
    if existing is not None and existing.get("state") == "uploaded":
        if asset_digest(existing) == sha256(path):
            return
    release.upload(path, replace=existing is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare-base", "publish", "checksum"))
    parser.add_argument("--group", choices=MAC_GROUPS)
    parser.add_argument("--require", action="append", choices=MAC_GROUPS, default=[])
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("upload"))
    args = parser.parse_args()
    project, version = os.environ["PROJECT_NAME"], os.environ["VERSION"]
    tag = os.environ["GITHUB_REF_NAME"]
    # Defense in depth: no branch/PR/dispatch can mutate a release.
    if (os.environ.get("GITHUB_EVENT_NAME") != "push"
            or os.environ.get("GITHUB_REF") != f"refs/tags/{tag}"
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*", tag)
            or version != tag.replace("-", "_")):
        parser.error("Publishing requires a matching version-tag push")
    if args.command == "prepare-base":
        if args.source is None:
            parser.error("prepare-base requires --source")
        prepare_base(args.dist, args.source, args.output, project, version)
        return
    release = Release(os.environ["GITHUB_REPOSITORY"], tag)
    if args.command == "publish":
        if not args.group:
            parser.error("publish requires --group")
        publish_group(release, args.dist, package_names(project, version, args.group))
    else:
        refresh_checksum(release, Path.cwd(), project, version, set(args.require))


if __name__ == "__main__":
    main()
