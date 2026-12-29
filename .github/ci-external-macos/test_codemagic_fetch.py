import unittest
from unittest.mock import Mock
from pathlib import Path
from urllib.request import Request
import tempfile

import codemagic_fetch as m

RID = "build-id"
SHA = "a"*40
REF = "ci/runner-modernization"
URL = "https://api.codemagic.io/artifacts/example?signature=short-lived"

class CodemagicFetchTests(unittest.TestCase):
    def setUp(self):
        self.build = {"id": RID, "status": "finished", "app_id": m.APP_ID,
                      "workflow": {"id": "eink-macos", "name": "EInkXT-Emu"},
                      "commit": {"hash": SHA}, "branch": REF, "tag": None, "artifacts": [
                          {"name": "EInkXT-Emu_1_artifacts.zip", "short_lived_download_url": URL}]}

    def test_exact_identity(self):
        self.assertEqual(m.archive_url(self.build, RID, SHA, REF), URL)
        for key, value in (("app_id", "other"), ("id", "other"), ("status", "failed"), ("workflow", {"id": "other"}), ("commit", {"hash":"b"*40}), ("branch", "main"), ("tag", "0.9.9")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.archive_url(dict(self.build, **{key:value}), RID, SHA, REF)

    def test_missing_and_duplicate_archive(self):
        for rows in ([], self.build["artifacts"]*2):
            with self.assertRaises(ValueError):
                m.archive_url(dict(self.build, artifacts=rows), RID, SHA, REF)

    def test_live_double_slash_and_tag(self):
        live = "https://api.codemagic.io//artifacts/opaque-token"
        self.assertEqual(m.artifact_url(live), live)
        tagged = dict(self.build, branch=None, tag="0.9.9")
        self.assertEqual(m.archive_url(tagged, RID, SHA, "0.9.9"), URL)
        with self.assertRaises(ValueError):
            m.archive_url(tagged, RID, SHA, "0.9.8")

    def test_signed_download_host_checks_and_no_auth(self):
        for url in ("http://api.codemagic.io/artifacts/a", "https://evil.test/artifacts/a",
                    "https://api.codemagic.io.evil.test/artifacts/a", "https://api.codemagic.io/api/v3/apps",
                    "https://api.codemagic.io///artifacts/a", "https://api.codemagic.io//artifacts/../api",
                    "https://api.codemagic.io//artifacts/%2e%2e", "https://api.codemagic.io/artifacts/..",
                    "https://api.codemagic.io/artifacts/a\n"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                m.artifact_url(url)
        req = Request(URL, headers={"x-auth-token":"fake"})
        redirect = m.ArtifactRedirect().redirect_request(req, None, 302, "", {}, URL)
        self.assertIsNone(redirect.get_header("X-auth-token"))

    def test_signed_gcs_redirect_only_from_provider(self):
        signed = ("https://storage.googleapis.com/provider-bucket/file.zip?"
                  "GoogleAccessId=example&Expires=123&Signature=fake")
        handler = m.ArtifactRedirect()
        req = Request(URL, headers={"x-auth-token":"fake"})
        redirected = handler.redirect_request(req, None, 302, "", {}, signed)
        self.assertEqual(redirected.full_url, signed)
        self.assertIsNone(redirected.get_header("X-auth-token"))
        for bad in (signed.replace("https:", "http:"),
                    signed.replace("storage.googleapis.com", "storage.googleapis.com.evil.test"),
                    signed.split("?")[0],
                    signed + "&Signature=duplicate"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                handler.redirect_request(req, None, 302, "", {}, bad)
        with self.assertRaises(ValueError):
            handler.redirect_request(redirected, None, 302, "", {}, signed)

    def test_invalid_build_never_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            transfer = Mock()
            with self.assertRaises(ValueError):
                m.fetch(lambda _:dict(self.build,status="failed"), transfer, RID, "a"*40, "ci/runner-modernization", Path(tmp)/"out")
            transfer.assert_not_called()
