#!/usr/bin/env python3
"""Read one completed Codemagic build and verify its ZIP. No build submission."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import artifacts
from codemagic_artifacts import verify_zip
from circleci_artifacts import NoRedirect, RejectedRedirect, MAX_TOTAL

APP_ID = "6b321ff6e6bf091fcb09dd4b"
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
MAX_ZIP = MAX_TOTAL + 16 * 1024 * 1024


def artifact_url(url):
    if not isinstance(url, str) or any(ord(ch) < 33 or ord(ch) == 127 for ch in url):
        raise ValueError("Invalid Codemagic artifact URL")
    p = urlsplit(url)
    if (p.scheme != "https" or p.hostname not in {"api.codemagic.io", "codemagic.io"} or
            not re.fullmatch(r"/{1,2}artifacts/[A-Za-z0-9._~=-]+", p.path) or
            p.path.rsplit("/", 1)[-1] in {".", ".."} or p.username or p.password or
            p.port not in (None, 443) or p.fragment):
        raise ValueError("Unrecognized Codemagic artifact destination")
    return url


def storage_url(url):
    # The successful build's trusted provider URL redirects to GCS. Accept
    # only a signed object download at that exact host, never a generic web
    # destination or credentials on a redirect.
    if not isinstance(url, str) or any(ord(ch) < 33 or ord(ch) == 127 for ch in url):
        raise ValueError("Invalid signed storage URL")
    p = urlsplit(url)
    query = parse_qs(p.query, keep_blank_values=True, max_num_fields=40)
    v4 = {"X-Goog-Algorithm", "X-Goog-Credential", "X-Goog-Date",
          "X-Goog-Expires", "X-Goog-SignedHeaders", "X-Goog-Signature"}
    v2 = {"GoogleAccessId", "Expires", "Signature"}
    if (p.scheme != "https" or p.hostname != "storage.googleapis.com" or
            p.port not in (443, None) or p.username or p.password or p.fragment or
            not re.fullmatch(r"/[a-z0-9][a-z0-9._-]{1,221}[a-z0-9]/.+", p.path) or
            not any(keys <= query.keys() and all(len(query[key]) == 1 and query[key][0]
                                                for key in keys) for keys in (v4, v2))):
        raise ValueError("Unrecognized Codemagic signed storage destination")
    return url


class ArtifactRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            # Only a provider-originated redirect may reach storage.
            artifact_url(req.full_url)
            if urlsplit(newurl).hostname == "storage.googleapis.com":
                storage_url(newurl)
            else:
                artifact_url(newurl)
        except ValueError:
            raise RejectedRedirect(newurl) from None
        return Request(newurl, method="GET")  # no API token, even on first hop


def get_build(token, run_id):
    if not ID.fullmatch(run_id):
        raise ValueError("Invalid build ID")
    req = Request(f"https://codemagic.io/api/v3/builds/{run_id}",
                  headers={"x-auth-token": token, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=30) as resp:
        return json.load(resp)["data"]


def verify_identity(build, run_id, sha, ref):
    if build.get("id") != run_id:
        raise ValueError("Codemagic build ID mismatch")
    # Live v3 metadata nests workflow.id and commit.hash. Verify both,
    # plus the exact branch/tag, independently of the archive manifest.
    workflow, commit = build.get("workflow"), build.get("commit")
    if (build.get("app_id") != APP_ID or not isinstance(workflow, dict) or
            workflow.get("id") != "eink-macos"):
        raise ValueError("Codemagic app/workflow identity not verified")
    if not isinstance(commit, dict) or commit.get("hash") != sha:
        raise ValueError("Codemagic commit mismatch")
    if ref == "ci/runner-modernization":
        if build.get("branch") != ref or build.get("tag"):
            raise ValueError("Codemagic branch mismatch")
    elif build.get("tag") != ref:
        raise ValueError("Codemagic tag mismatch")


def archive_url(build, run_id, sha, ref):
    if build.get("status") != "finished":
        raise ValueError("Expected a completed successful build")
    verify_identity(build, run_id, sha, ref)
    rows = build.get("artifacts")
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("Expected exactly one artifact ZIP")
    row = rows[0]
    if not isinstance(row.get("name"), str) or not row["name"].endswith("_artifacts.zip"):
        raise ValueError("Unexpected artifact archive name")
    return artifact_url(row["short_lived_download_url"])


def download(url, output):
    request = Request(artifact_url(url), method="GET")
    with build_opener(ArtifactRedirect()).open(request, timeout=60) as response, output.open("xb") as target:
        length = 0
        while chunk := response.read(1024 * 1024):
            length += len(chunk)
            if length > MAX_ZIP:
                raise ValueError("ZIP exceeds download limit")
            target.write(chunk)


def fetch(get, transfer, run_id, sha, ref, output):
    artifacts.expected(ref, sha)
    url = archive_url(get(run_id), run_id, sha, ref)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / "artifacts.zip"
        transfer(url, archive)
        return verify_zip(archive, output, sha, ref)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-id", required=True)
    p.add_argument("--sha", required=True)
    p.add_argument("--ref", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    token = os.environ.get("CODEMAGIC_API_TOKEN")
    if not token:
        p.error("CODEMAGIC_API_TOKEN not set")
    try:
        result = fetch(lambda rid: get_build(token, rid), download, args.run_id,
                       args.sha, args.ref, args.output)
    except HTTPError as error:
        p.exit(1, f"Codemagic read failed: HTTP {error.code}; no release changes.\n")
    except RejectedRedirect as error:
        p.exit(1, f"Codemagic artifact redirect rejected (host: {error.host}); no release changes.\n")
    except (OSError, URLError, ValueError, TypeError, KeyError, AttributeError):
        p.exit(1, "Codemagic verification failed; no release changes.\n")
    print(f"Verified {len(result['files'])} Codemagic packages; not published.")


if __name__ == "__main__":
    main()
