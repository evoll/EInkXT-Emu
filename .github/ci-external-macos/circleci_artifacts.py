#!/usr/bin/env python3
"""Read an exact successful CircleCI run and verify its packages. Never publish."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import artifacts


PROJECT = "gh/evoll/EInkXT-Emu"
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
MAX_MANIFEST = 128 * 1024
MAX_PACKAGE = 1024 ** 3
MAX_TOTAL = 2 * 1024 ** 3


def identifier(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError("Invalid CircleCI identity")
    return value


def items(result):
    if result.get("next_page_token") or not isinstance(result.get("items"), list):
        raise ValueError("Incomplete CircleCI listing")
    return result["items"]


def verified_job(get, run_id, sha, ref):
    # Validate ref and expected packages before calling any remote API.
    artifacts.expected(ref, sha)
    pipeline = get(f"/api/v2/pipeline/{identifier(run_id)}")
    vcs = pipeline.get("vcs") or {}
    if pipeline.get("id") != run_id or pipeline.get("project_slug") != PROJECT or pipeline.get("errors") or vcs.get("revision") != sha:
        raise ValueError("Pipeline identity or revision mismatch")
    key = "branch" if ref == "ci/runner-modernization" else "tag"
    if vcs.get(key) != ref or vcs.get("tag" if key == "branch" else "branch"):
        raise ValueError("Pipeline ref mismatch")
    workflows = items(get(f"/api/v2/pipeline/{run_id}/workflow"))
    if len(workflows) != 1 or workflows[0].get("name") != "external-macos" or workflows[0].get("status") != "success":
        raise ValueError("Expected exactly one successful external workflow")
    wid = identifier(workflows[0].get("id"))
    jobs = items(get(f"/api/v2/workflow/{wid}/job"))
    if len(jobs) != 1 or jobs[0].get("name") != "macos-release" or jobs[0].get("status") != "success":
        raise ValueError("Expected exactly one successful macOS job")
    number = jobs[0].get("job_number")
    if type(number) is not int or number < 1:
        raise ValueError("Invalid job number")
    identifier(jobs[0].get("id"))
    return number


def artifact_url(url, *, redirect=False):
    if not isinstance(url, str):
        raise ValueError("Invalid artifact URL")
    p = urlsplit(url)
    host = p.hostname or ""
    provider = host == "circle-artifacts.com" or host.endswith(".circle-artifacts.com")
    # The successful 2026-12-29 CircleCI job returned a signed redirect to
    # circleci-tasks-prod in us-east-1. Permit that exact observed storage
    # host only on redirects, without forwarding credentials.
    storage = redirect and (host == "circleci-tasks-prod.s3.us-east-1.amazonaws.com" or
                            re.fullmatch(r"circle-production-customer-artifacts\.s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com", host))
    if p.scheme != "https" or p.username or p.password or p.port not in (None, 443) or p.fragment or not (provider or storage):
        raise ValueError("Unrecognized CircleCI artifact URL")
    return url


def select_urls(listing, sha, ref):
    expected = artifacts.expected(ref, sha) | {artifacts.MANIFEST}
    urls = {}
    for entry in items(listing):
        path = entry.get("path")
        if not isinstance(path, str) or not path.startswith("external-macos-dist/"):
            raise ValueError("Unexpected artifact path")
        name = path.removeprefix("external-macos-dist/")
        if name not in expected or name in urls or entry.get("node_index") != 0:
            raise ValueError("Unexpected, duplicate or wrong-node artifact")
        urls[name] = artifact_url(entry.get("url"))
    if set(urls) != expected or len(set(urls.values())) != len(urls):
        raise ValueError("Missing or duplicate artifact URLs")
    return urls


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class RejectedRedirect(ValueError):
    """Report only a DNS hostname, never a signed URL or its query."""
    def __init__(self, url):
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            host = ""
        self.host = host if re.fullmatch(r"[a-z0-9.-]{1,253}", host) else "[invalid]"
        super().__init__("Unrecognized CircleCI artifact redirect")


class ArtifactRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never pass the authentication header to any redirect. An unfamiliar
        # destination fails closed rather than sending credentials to storage.
        try:
            artifact_url(newurl, redirect=True)
        except ValueError:
            raise RejectedRedirect(newurl) from None
        return Request(newurl, method="GET")


def make_get(token):
    opener = build_opener(NoRedirect())

    def get(path):
        if not path.startswith("/api/v2/") or "?" in path or ".." in path:
            raise ValueError("Invalid API path")
        req = Request("https://circleci.com" + path, headers={"Circle-Token": token, "Accept": "application/json"})
        with opener.open(req, timeout=30) as resp:
            return json.load(resp)
    return get


def make_download(token, progress=None):
    opener = build_opener(ArtifactRedirect())

    def download(url, destination, limit):
        if progress:
            progress(destination.name)
        req = Request(artifact_url(url), method="GET")
        req.add_unredirected_header("Circle-Token", token)
        with opener.open(req, timeout=60) as resp, destination.open("xb") as out:
            total = 0
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError("Artifact exceeds permitted size")
                out.write(chunk)
    return download


def fetch(get, download, run_id, sha, ref, output):
    number = verified_job(get, run_id, sha, ref)
    urls = select_urls(get(f"/api/v2/project/{PROJECT}/{number}/artifacts"), sha, ref)
    if output.exists() or output.is_symlink():
        raise ValueError("Output already exists")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "verified"
        staged.mkdir()
        manifest_path = staged / artifacts.MANIFEST
        download(urls[artifacts.MANIFEST], manifest_path, MAX_MANIFEST)
        manifest = json.loads(manifest_path.read_text())
        names = artifacts.expected(ref, sha)
        if manifest.get("schema") != 1 or manifest.get("project") != artifacts.PROJECT or manifest.get("sha") != sha or manifest.get("ref") != ref or set(manifest.get("files", {})) != names:
            raise ValueError("Manifest identity or package set mismatch")
        budgets = {}
        for name in names:
            meta = manifest["files"][name]
            size = meta.get("size")
            if type(size) is not int or not 0 < size <= MAX_PACKAGE or not re.fullmatch(r"[a-f0-9]{64}", str(meta.get("sha256", ""))):
                raise ValueError("Invalid manifest size or digest")
            budgets[name] = size
        if sum(budgets.values()) > MAX_TOTAL:
            raise ValueError("Package set exceeds permitted total size")
        for name, size in budgets.items():
            download(urls[name], staged / name, size)
            if artifacts.info(staged / name) != manifest["files"][name]:
                raise ValueError("Downloaded package checksum or size mismatch")
        verified = artifacts.verify(staged, sha, ref)
        staged.rename(output)
    return verified


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-id", required=True)
    p.add_argument("--sha", required=True)
    p.add_argument("--ref", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    token = os.environ.get("CIRCLECI_TOKEN")
    if not token:
        p.error("CIRCLECI_TOKEN not set")
    try:
        result = fetch(make_get(token), make_download(token, lambda name: print(f"Downloading {name}", flush=True)), args.run_id, args.sha, args.ref, args.output)
    except HTTPError as error:
        # Exceptions can contain signed artifact URLs; report status only.
        p.exit(1, f"CircleCI download failed: HTTP {error.code}\n")
    except RejectedRedirect as error:
        p.exit(1, f"CircleCI artifact redirect rejected (host: {error.host}); no packages published\n")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        # Never stringify arbitrary exceptions, even after redaction.
        known = {
            "Artifact exceeds permitted size", "Manifest identity or package set mismatch",
            "Invalid manifest size or digest", "Package set exceeds permitted total size",
            "Downloaded package checksum or size mismatch", "Manifest identity or checksum mismatch",
            "Unexpected or missing package", "Pipeline identity or revision mismatch",
            "Pipeline ref mismatch", "Expected exactly one successful external workflow",
            "Expected exactly one successful macOS job", "Incomplete CircleCI listing",
        }
        reason = error.args[0] if type(error) is ValueError and error.args and isinstance(error.args[0], str) and error.args[0] in known else type(error).__name__
        p.exit(1, f"CircleCI artifact verification failed ({reason}); no packages published\n")
    print(f"Verified {len(result['files'])} packages for {args.sha}; not published.")


if __name__ == "__main__":
    main()
