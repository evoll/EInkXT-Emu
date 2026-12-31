#!/usr/bin/env python3
"""Plan or attach verified external macOS packages to an existing version release.

No release creation, tag changes, or overwrite of uploaded packages. The write
path is restricted to explicit dispatch on a version tag; the isolated test
branch must never publish an actual release.
"""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote, urlencode

import artifacts


REPO = "evoll/EInkXT-Emu"
BUILD_WORKFLOW_PATH = ".github/workflows/build.yml"
TAG = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*")
SHA = re.compile(r"[a-f0-9]{40}")
release_assets = artifacts.release


def release_version(tag, sha):
    if not isinstance(tag, str) or not TAG.fullmatch(tag) or not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError("An exact version tag and commit SHA are required")
    return artifacts.version_for(tag, sha)


def resolve_tag(tag):
    ref = json.loads(release_assets.gh("api", f"repos/{REPO}/git/ref/tags/{quote(tag, safe='')}"))
    if ref.get("ref") != f"refs/tags/{tag}":
        raise ValueError("Unexpected tag ref")
    obj = ref.get("object", {})
    for _ in range(5):
        sha = obj.get("sha", "")
        if not SHA.fullmatch(sha):
            raise ValueError("Invalid tag object SHA")
        if obj.get("type") == "commit":
            return sha
        if obj.get("type") != "tag":
            raise ValueError("Tag does not resolve to a commit")
        data = json.loads(release_assets.gh("api", f"repos/{REPO}/git/tags/{sha}"))
        if data.get("sha") != sha:
            raise ValueError("Annotated tag identity mismatch")
        obj = data.get("object", {})
    raise ValueError("Too many nested tag objects")


def internal_is_idle(tag, sha):
    query = urlencode({"head_sha": sha, "event": "push", "per_page": 100})
    data = json.loads(release_assets.gh("api", f"repos/{REPO}/actions/runs?{query}"))
    runs = data.get("workflow_runs")
    if not isinstance(runs, list) or type(data.get("total_count")) is not int or data["total_count"] != len(runs):
        raise ValueError("Cannot establish complete GitHub run history")
    matching = [r for r in runs if r.get("head_branch") == tag and r.get("head_sha") == sha]
    if any(not isinstance(r.get("path"), str) or not r["path"] for r in matching):
        raise ValueError("Cannot establish workflow identity from GitHub run history")
    builds = [r for r in matching if r["path"] == BUILD_WORKFLOW_PATH]
    return bool(builds) and all(r.get("status") == "completed" for r in builds)


def plan(release, directory, tag, sha):
    version = release_version(tag, sha)
    artifacts.verify(directory, sha, tag)
    existing = release.assets()
    # Require the published native package set; validate all existing expected
    # asset digests. Nothing can be appended before the base release is complete.
    release_assets.checksum_content(existing, artifacts.PROJECT, version, [])
    missing, preserved = [], []
    for name in sorted(artifacts.expected(tag, sha)):
        asset = existing.get(name)
        if asset is None or (asset.get("state") == "starter" and asset.get("size") == 0):
            missing.append(name)
        elif asset.get("state") == "uploaded":
            release_assets.asset_digest(asset)
            preserved.append(name)
        else:
            raise ValueError("Unexpected existing macOS release asset state")
    return {"tag": tag, "sha": sha, "append": missing, "preserve": preserved}


def apply_allowed(tag, sha, env):
    release_version(tag, sha)
    if (env.get("GITHUB_REPOSITORY") != REPO or env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or env.get("GITHUB_REF") != f"refs/tags/{tag}" or env.get("GITHUB_SHA") != sha):
        raise ValueError("Late publication requires an explicit dispatch on the exact release tag")


def apply(release, directory, tag, sha, *, env, resolve, idle):
    apply_allowed(tag, sha, env)
    if resolve(tag) != sha or not idle(tag, sha):
        raise ValueError("Tag moved or original tag build has not finished")
    result = plan(release, directory, tag, sha)
    if resolve(tag) != sha or not idle(tag, sha):
        raise ValueError("Tag moved or original tag build is active")
    # The existing publication helper rechecks release assets before writing.
    # Pass only missing packages: never overwrite a package from GitHub Actions
    # even when the external build produces different bytes for the same SHA.
    if result["append"]:
        release_assets.publish_group(release, directory, set(result["append"]))
    if resolve(tag) != sha or not idle(tag, sha):
        raise ValueError("Release identity changed; reconcile before checksum")
    with tempfile.TemporaryDirectory() as tmp:
        release_assets.refresh_checksum(release, Path(tmp), artifacts.PROJECT,
                                        release_version(tag, sha), release_assets.MAC_GROUPS)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tag", required=True)
    p.add_argument("--sha", required=True)
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--apply", action="store_true", help="Explicitly append missing assets on the exact release tag")
    args = p.parse_args()
    release_version(args.tag, args.sha)
    release = release_assets.Release(REPO, args.tag)
    if args.apply:
        result = apply(release, args.directory, args.tag, args.sha, env=os.environ,
                       resolve=resolve_tag, idle=internal_is_idle)
    else:
        if resolve_tag(args.tag) != args.sha:
            raise ValueError("Release tag does not identify verified commit")
        result = plan(release, args.directory, args.tag, args.sha)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
