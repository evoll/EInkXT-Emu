import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import artifacts
from circleci_artifacts import (PROJECT, ArtifactRedirect, RejectedRedirect, artifact_url, fetch, select_urls,
                                verified_job)
from urllib.request import Request


RUN = "12345678-1234-1234-1234-123456789abc"
WORKFLOW = "23456789-1234-1234-1234-123456789abc"
JOB = "34567890-1234-1234-1234-123456789abc"
SHA = "a" * 40
REF = "ci/runner-modernization"


class CircleCIArtifactTests(unittest.TestCase):
    def setUp(self):
        names = artifacts.expected(REF, SHA)
        self.payload = {name: name.encode() for name in names}
        manifest = {"schema": 1, "project": artifacts.PROJECT, "sha": SHA, "ref": REF,
                    "files": {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                              for name, data in self.payload.items()}}
        self.payload[artifacts.MANIFEST] = json.dumps(manifest).encode()
        self.listing = {"items": [{"path": f"external-macos-dist/{name}", "node_index": 0,
                                   "url": f"https://output.circle-artifacts.com/0/{name}"}
                                  for name in self.payload], "next_page_token": None}
        self.responses = {
            f"/api/v2/pipeline/{RUN}": {"id": RUN, "project_slug": PROJECT, "errors": [],
                                       "vcs": {"revision": SHA, "branch": REF, "tag": None}},
            f"/api/v2/pipeline/{RUN}/workflow": {"items": [{"id": WORKFLOW, "name": "external-macos", "status": "success"}]},
            f"/api/v2/workflow/{WORKFLOW}/job": {"items": [{"id": JOB, "name": "macos-release", "status": "success", "job_number": 2}]},
            f"/api/v2/project/{PROJECT}/2/artifacts": self.listing,
        }

    def download(self, url, destination, limit):
        data = self.payload[url.rsplit("/", 1)[1]]
        if len(data) > limit:
            raise ValueError("Too large")
        destination.write_bytes(data)

    def test_exact_package_set_is_verified(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "result"
            result = fetch(self.responses.__getitem__, self.download, RUN, SHA, REF, output)
            self.assertEqual(len(result["files"]), 7)
            self.assertEqual(artifacts.verify(output, SHA, REF), result)

    def test_wrong_sha_or_failed_workflow_is_rejected(self):
        pipeline = self.responses[f"/api/v2/pipeline/{RUN}"]
        pipeline["vcs"]["revision"] = "b" * 40
        with self.assertRaises(ValueError):
            verified_job(self.responses.__getitem__, RUN, SHA, REF)
        pipeline["vcs"]["revision"] = SHA
        self.responses[f"/api/v2/pipeline/{RUN}/workflow"]["items"][0]["status"] = "failed"
        with self.assertRaises(ValueError):
            verified_job(self.responses.__getitem__, RUN, SHA, REF)

    def test_duplicate_and_unsafe_urls_rejected(self):
        rows = self.listing["items"]
        rows.append(rows[0].copy())
        with self.assertRaises(ValueError):
            select_urls(self.listing, SHA, REF)
        rows.pop()
        for unsafe in ("http://output.circle-artifacts.com/a", "https://circle-artifacts.com.evil.test/a",
                       "https://user@output.circle-artifacts.com/a", "https://127.0.0.1/a"):
            rows[0]["url"] = unsafe
            with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                select_urls(self.listing, SHA, REF)

    def test_wrong_path_or_partial_listing_rejected(self):
        original = self.listing["items"][0]["path"]
        self.listing["items"][0]["path"] = "external-macos-dist/../" + original
        with self.assertRaises(ValueError):
            select_urls(self.listing, SHA, REF)
        self.listing["items"][0]["path"] = original
        self.listing["next_page_token"] = "more"
        with self.assertRaises(ValueError):
            select_urls(self.listing, SHA, REF)

    def test_tampering_does_not_leave_output(self):
        name = next(n for n in self.payload if n != artifacts.MANIFEST)
        self.payload[name] = b"x" * len(self.payload[name])
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "result"
            with self.assertRaises(ValueError):
                fetch(self.responses.__getitem__, self.download, RUN, SHA, REF, output)
            self.assertFalse(output.exists())

    def test_redirect_never_forwards_auth(self):
        req = Request("https://output.circle-artifacts.com/0/a")
        req.add_unredirected_header("Circle-Token", "example")
        handler = ArtifactRedirect()
        redirect = handler.redirect_request(req, None, 302, "Found", {}, "https://other.circle-artifacts.com/0/a")
        self.assertIsNone(redirect.get_header("Circle-token"))
        storage = handler.redirect_request(req, None, 302, "Found", {}, "https://circle-production-customer-artifacts.s3.amazonaws.com/a?X-Amz-Signature=example")
        self.assertIsNone(storage.get_header("Circle-token"))
        observed = "https://circleci-tasks-prod.s3.us-east-1.amazonaws.com/file?X-Amz-Signature=example"
        response = handler.redirect_request(req, None, 302, "Found", {}, observed)
        self.assertIsNone(response.get_header("Circle-token"))
        self.assertEqual(response.full_url, observed)
        with self.assertRaises(ValueError):
            artifact_url(observed)
        for unsafe in ("https://circleci-tasks-prod.s3.us-east-1.amazonaws.com.evil.test/file",
                       "https://circleci-tasks-prod.s3.us-east-2.amazonaws.com/file",
                       "http://circleci-tasks-prod.s3.us-east-1.amazonaws.com/file"):
            with self.subTest(unsafe=unsafe), self.assertRaises(RejectedRedirect):
                handler.redirect_request(req, None, 302, "Found", {}, unsafe)
        with self.assertRaises(RejectedRedirect) as failure:
            handler.redirect_request(req, None, 302, "Found", {}, "https://example.net/a?signature=private")
        self.assertEqual(failure.exception.host, "example.net")
        self.assertNotIn("private", str(failure.exception))
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://other-bucket.s3.amazonaws.com/a")


if __name__ == "__main__":
    unittest.main()
