#!/usr/bin/env python3
"""Exercise the actual late-release logic on verified test artifacts.

All writes target a private temporary directory. No GitHub API calls, tag
creation, release creation, credentials or provider dispatch occurs.
The synthetic filenames/manifest are for simulation only, never for release.
"""
import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile

import artifacts
import late_release

TEST_REF = "ci/runner-modernization"
FAKE_TAG = "0.0.0-ci-simulation"


def metadata(name, data):
    return {"name": name, "state": "uploaded", "size": len(data),
            "digest": "sha256:" + hashlib.sha256(data).hexdigest()}


class SimulatedRelease:
    def __init__(self, path, sha):
        self.path = path
        self.current = {
            name: metadata(name, b"simulation-only base")
            for name in artifacts.release.package_names(
                artifacts.PROJECT, artifacts.version_for(FAKE_TAG, sha), "base")
        }
        self.writes = []

    def assets(self):
        return self.current.copy()

    def upload(self, path, *, replace=False):
        if path.name in self.current and not replace:
            raise AssertionError("Unexpected overwrite")
        target = self.path / path.name
        shutil.copyfile(path, target)
        self.current[path.name] = {
            "name": path.name, "state": "uploaded",
            "size": target.stat().st_size,
            "digest": "sha256:" + artifacts.info(target)["sha256"],
        }
        self.writes.append((path.name, replace))


def run(input_dir, sha):
    verified = artifacts.verify(input_dir, sha, TEST_REF)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        renamed = root / "synthetic-source"
        renamed.mkdir()
        original_version = artifacts.version_for(TEST_REF, sha)
        synthetic_version = artifacts.version_for(FAKE_TAG, sha)
        for name in verified["files"]:
            if name.count(original_version) != 1:
                raise ValueError("Unexpected test archive name")
            synthetic = name.replace(original_version, synthetic_version, 1)
            shutil.copyfile(input_dir / name, renamed / synthetic)
        expected = artifacts.expected(FAKE_TAG, sha)
        if {p.name for p in renamed.iterdir()} != expected:
            raise ValueError("Synthetic package set mismatch")
        staged = root / "synthetic-verified"
        artifacts.collect(renamed, staged, sha, FAKE_TAG)
        remote = root / "local-fake-release"
        remote.mkdir()
        release = SimulatedRelease(remote, sha)

        preserved, starter, *_ = sorted(expected)
        old_metadata = metadata(preserved, b"existing GitHub asset: keep untouched")
        release.current[preserved] = old_metadata
        release.current[starter] = {"name": starter, "state": "starter", "size": 0}
        base_metadata = {n: v for n, v in release.current.items() if n not in expected}
        env = {"GITHUB_REPOSITORY": late_release.REPO,
               "GITHUB_EVENT_NAME": "workflow_dispatch",
               "GITHUB_REF": f"refs/tags/{FAKE_TAG}", "GITHUB_SHA": sha}

        def apply():
            return late_release.apply(release, staged, FAKE_TAG, sha, env=env,
                                      resolve=lambda _tag: sha, idle=lambda _tag, _sha: True)

        plan = late_release.plan(release, staged, FAKE_TAG, sha)
        assert not release.writes
        assert set(plan["append"]) == expected - {preserved}
        assert plan["preserve"] == [preserved]
        result = apply()
        assert result == plan
        assert release.current[preserved] == old_metadata
        assert all(release.current[name] == value for name, value in base_metadata.items())

        checksum = f"{artifacts.PROJECT}-{synthetic_version}-checksum.sha256"
        assert set(n for n, _ in release.writes) == expected - {preserved} | {checksum}
        assert (starter, True) in release.writes
        assert all(not replace for n, replace in release.writes if n != starter)
        for name in expected - {preserved}:
            assert artifacts.info(remote / name) == artifacts.info(staged / name)
        expected_checksums = artifacts.release.checksum_content(
            release.current, artifacts.PROJECT, synthetic_version, artifacts.release.MAC_GROUPS)
        assert (remote / checksum).read_text() == expected_checksums
        assert old_metadata["digest"][7:] in expected_checksums
        release.writes.clear()
        second = apply()
        assert not second["append"] and len(second["preserve"]) == 7
        assert not release.writes

        # A corrupt package must not change anything, even when the release
        # already contains every package.
        with (staged / starter).open("ab") as stream:
            stream.write(b"tamper")
        try:
            apply()
        except ValueError:
            pass
        else:
            raise AssertionError("Corruption accepted")
        assert not release.writes

    print("Verified original seven macOS packages")
    print("SIMULATION ONLY: six missing packages appended, one existing preserved")
    print("SIMULATION ONLY: empty starter repaired; base and checksum validated")
    print("SIMULATION ONLY: retry is idempotent and corrupted package refused")
    print("No real GitHub release or tag changed; no new macOS build")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--sha", required=True)
    args = p.parse_args()
    run(args.directory, args.sha)
