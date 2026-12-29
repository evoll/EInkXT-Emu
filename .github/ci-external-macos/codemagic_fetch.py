#!/usr/bin/env python3
"""Read one completed Codemagic build and verify its ZIP. No build submission."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import artifacts
from codemagic_artifacts import verify_zip
from circleci_artifacts import NoRedirect, MAX_TOTAL

APP_ID = "6b321ff6e6bf091fcb09dd4b"
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
MAX_ZIP = MAX_TOTAL + 16 * 1024 * 1024


def artifact_url(url):
    p = urlsplit(url)
    if (p.scheme != "https" or p.hostname not in {"api.codemagic.io", "codemagic.io"} or
            not p.path.startswith("/artifacts/") or p.username or p.password or
            p.port not in (None, 443) or p.fragment):
        raise ValueError("Unrecognized Codemagic artifact destination")
    return url


class ArtifactRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        artifact_url(newurl)
        return Request(newurl, method="GET")  # no API token, even on first hop


def get_build(token, run_id):
    if not ID.fullmatch(run_id):
        raise ValueError("Invalid build ID")
    req = Request(f"https://codemagic.io/api/v3/builds/{run_id}",
                  headers={"x-auth-token": token, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=30) as resp:
        return json.load(resp)["data"]


def archive_url(build, run_id):
    if build.get("id") != run_id or build.get("status") != "finished":
        raise ValueError("Expected a completed successful build")
    # Exact app/workflow identity must be independently provided by the API.
    # Fail closed if its live schema differs; the manifest binds ref and SHA.
    if build.get("app_id") != APP_ID or build.get("workflow_id") != "eink-macos":
        raise ValueError("Codemagic app/workflow identity not verified")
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
    url = archive_url(get(run_id), run_id)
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
    except (OSError, URLError, ValueError, TypeError, KeyError, AttributeError):
        p.exit(1, "Codemagic verification failed; no release changes.\n")
    print(f"Verified {len(result['files'])} Codemagic packages; not published.")


if __name__ == "__main__":
    main()
