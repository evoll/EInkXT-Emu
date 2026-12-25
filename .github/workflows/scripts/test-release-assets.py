#!/usr/bin/env python3
"""Offline regression tests: no GitHub credentials or release mutations."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("release_assets", Path(__file__).with_name("release-assets.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PROJECT = "EInkXT-Emu"
VERSION = "0.9.9_rc1"


def names(group):
    return mod.package_names(PROJECT, VERSION, group)


def asset(name, data=b"package", state="uploaded"):
    return {"name": name, "size": len(data), "state": state,
            "digest": "sha256:" + hashlib.sha256(data).hexdigest()}


class FakeRelease:
    def __init__(self, existing=None):
        self.current = dict(existing or {})
        self.uploads = []

    def assets(self):
        return dict(self.current)

    def upload(self, path, *, replace=False):
        assert replace or path.name not in self.current
        self.uploads.append((path.name, replace))
        self.current[path.name] = asset(path.name, path.read_bytes())


class ReleaseAssetsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write_group(self, group):
        for name in names(group):
            (self.root / name).write_bytes(b"package")

    def test_exact_package_sets_are_disjoint(self):
        groups = [names(group) for group in ("base", *mod.MAC_GROUPS)]
        self.assertEqual([len(g) for g in groups], [13, 4, 2, 1])
        self.assertEqual(len(set.union(*groups)), 20)
        self.assertTrue(all("apple-darwin" not in name for name in groups[0]))
        self.assertEqual(names("desktop"), {f"{PROJECT}-desktop-{VERSION}-universal-apple-darwin.dmg"})

    def test_prepare_base_handles_single_and_multiple_artifact_layout(self):
        dist = self.root / "dist"
        dist.mkdir()
        source = self.root / f"{PROJECT}-{VERSION}-src.tar.xz"
        source.write_bytes(b"source")
        for i, name in enumerate(sorted(names("base") - {source.name})):
            folder = dist / "artifact" if i % 2 else dist
            folder.mkdir(exist_ok=True)
            (folder / name).write_bytes(b"package")
        # No macOS files can leak into the initial release.
        (dist / next(iter(names("desktop")))).write_bytes(b"mac")
        output = self.root / "upload"
        mod.prepare_base(dist, source, output, PROJECT, VERSION)
        checksum = f"{PROJECT}-{VERSION}-checksum.sha256"
        self.assertEqual({p.name for p in output.iterdir()}, names("base") | {checksum})
        metadata = {p.name: asset(p.name, p.read_bytes()) for p in output.iterdir()}
        self.assertEqual((output / checksum).read_text(),
                         mod.checksum_content(metadata, PROJECT, VERSION, set()))

    def test_missing_base_package_prevents_staging(self):
        source = self.root / f"{PROJECT}-{VERSION}-src.tar.xz"
        source.write_bytes(b"source")
        with self.assertRaisesRegex(ValueError, "Missing artifacts"):
            mod.prepare_base(self.root, source, self.root / "upload", PROJECT, VERSION)
        self.assertFalse((self.root / "upload").exists())

    def test_failed_macos_does_not_change_base_checksum(self):
        base = {n: asset(n) for n in names("base")}
        checksum = mod.checksum_content(base, PROJECT, VERSION, set())
        self.assertEqual(checksum.count("\n"), 26)
        self.assertNotIn("apple-darwin", checksum)

    def test_partial_mac_upload_and_final_checksum(self):
        base = {n: asset(n) for n in names("base")}
        self.write_group("cli")
        release = FakeRelease(base)
        mod.publish_group(release, self.root, names("cli"))
        self.assertEqual({name for name, _ in release.uploads}, names("cli"))
        one_qemu = sorted(names("qemu"))[0]
        release.current[one_qemu] = asset(one_qemu)
        starter = sorted(names("qemu"))[1]
        release.current[starter] = {"name": starter, "size": 0, "state": "starter"}
        release.current["unrelated.zip"] = asset("unrelated.zip")
        mod.refresh_checksum(release, self.root, PROJECT, VERSION, {"cli"})
        checksum = (self.root / f"{PROJECT}-{VERSION}-checksum.sha256").read_text()
        self.assertIn(one_qemu, checksum)
        self.assertNotIn(starter, checksum)
        self.assertNotIn("unrelated.zip", checksum)
        self.assertEqual(checksum.count("\n"), 32)
        with self.assertRaisesRegex(ValueError, "Missing required"):
            mod.checksum_content(release.current, PROJECT, VERSION, {"qemu"})

    def test_all_groups_and_checksum_can_be_retried(self):
        release = FakeRelease({n: asset(n) for n in names("base")})
        for group in mod.MAC_GROUPS:
            self.write_group(group)
            mod.publish_group(release, self.root, names(group))
            mod.publish_group(release, self.root, names(group))
        self.assertEqual(len(release.uploads), 7)
        mod.refresh_checksum(release, self.root, PROJECT, VERSION, set(mod.MAC_GROUPS))
        mod.refresh_checksum(release, self.root, PROJECT, VERSION, set(mod.MAC_GROUPS))
        self.assertEqual(len(release.uploads), 8)
        text = (self.root / f"{PROJECT}-{VERSION}-checksum.sha256").read_text()
        self.assertEqual(text.count("\n"), 40)

    def test_checksum_replaces_only_previous_checksum(self):
        release = FakeRelease({n: asset(n) for n in names("base") | names("desktop")})
        checksum = f"{PROJECT}-{VERSION}-checksum.sha256"
        release.current[checksum] = asset(checksum, b"old")
        mod.refresh_checksum(release, self.root, PROJECT, VERSION, {"desktop"})
        self.assertEqual(release.uploads, [(checksum, True)])

    def test_conflict_does_not_overwrite_or_upload_other_group_files(self):
        self.write_group("qemu")
        conflict = sorted(names("qemu"))[-1]
        release = FakeRelease({conflict: asset(conflict, b"different")})
        with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
            mod.publish_group(release, self.root, names("qemu"))
        self.assertEqual(release.uploads, [])

    def test_empty_starter_can_be_recovered(self):
        self.write_group("desktop")
        name, = names("desktop")
        release = FakeRelease({name: {"name": name, "state": "starter", "size": 0}})
        mod.publish_group(release, self.root, names("desktop"))
        self.assertEqual(release.uploads, [(name, True)])

    def test_missing_and_duplicate_local_files_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing artifacts"):
            mod.local_packages(self.root, names("cli"))
        self.write_group("cli")
        other = self.root / "other"
        other.mkdir()
        (other / next(iter(names("cli")))).write_bytes(b"package")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            mod.local_packages(self.root, names("cli"))

    def test_required_asset_without_digest_rejected(self):
        assets = {n: asset(n) for n in names("base")}
        assets[next(iter(names("base")))]["digest"] = None
        with self.assertRaisesRegex(ValueError, "no SHA-256"):
            mod.checksum_content(assets, PROJECT, VERSION, set())

    def test_paginated_api_and_exact_tag(self):
        a = asset("one")
        b = asset("two")
        with patch.object(mod, "gh", side_effect=[
            json.dumps({"tag_name": "0.9.9-rc1", "id": 123, "draft": False, "immutable": False}),
            json.dumps([a]) + "\n" + json.dumps([b]),
        ]) as gh:
            release = mod.Release("evoll/EInkXT-Emu", "0.9.9-rc1")
            self.assertEqual(release.assets(), {"one": a, "two": b})
            self.assertEqual(gh.call_args_list[1].args,
                             ("api", "--paginate",
                              "repos/evoll/EInkXT-Emu/releases/123/assets?per_page=100"))

    def test_refuses_immutable_or_wrong_release(self):
        for bad in [{"tag_name": "other"}, {"tag_name": "0.9.9", "immutable": True},
                    {"tag_name": "0.9.9", "draft": True}]:
            with self.subTest(bad=bad), patch.object(mod, "gh", return_value=json.dumps(bad)):
                with self.assertRaisesRegex(ValueError, "mutable release"):
                    mod.Release("evoll/EInkXT-Emu", "0.9.9").assets()

    def test_rejects_non_tag_events_before_api(self):
        env = {"PROJECT_NAME": PROJECT, "VERSION": VERSION, "GITHUB_REF_NAME": "0.9.9-rc1",
               "GITHUB_REF": "refs/tags/0.9.9-rc1", "GITHUB_REPOSITORY": "evoll/EInkXT-Emu"}
        for event, ref in [("workflow_dispatch", env["GITHUB_REF"]),
                           ("pull_request", "refs/pull/12/merge"), ("push", "refs/heads/main")]:
            with self.subTest(event=event, ref=ref), patch.dict("os.environ", dict(env, GITHUB_EVENT_NAME=event, GITHUB_REF=ref), clear=True), patch("sys.argv", ["release-assets.py", "checksum"]), patch.object(mod, "gh") as gh, patch("sys.stderr"):
                with self.assertRaises(SystemExit):
                    mod.main()
                gh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
