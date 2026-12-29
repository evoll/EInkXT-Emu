#!/usr/bin/env python3
"""Persistent GitHub Git-ref adapter for the existing SQLite reservation ledger.

The dedicated ref contains data only. Every state transition commits an exact
parent and advances the ref without force; a concurrent writer or uncertain
response aborts. Never retry a write, and never submit before begin_submission
has been durably acknowledged.
"""
import base64
import json
import re
import tempfile
from pathlib import Path
from urllib.request import Request, build_opener

from circleci_artifacts import NoRedirect
from ledger import Ledger

REPO = "evoll/EInkXT-Emu"
BRANCH = "ci-state/macos"
FILENAME = "ledger.sqlite"
MAX_DB = 1024 * 1024
HEX = re.compile(r"[a-f0-9]{40}")


def sha(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError("Invalid Git object identity")
    return value


class GitHubStore:
    def __init__(self, token):
        if not token:
            raise ValueError("GH_TOKEN required for durable GitHub ledger")
        self.token = token

    def api(self, method, path, body=None):
        request = Request(f"https://api.github.com/repos/{REPO}/{path}", method=method,
                          headers={"Authorization": "Bearer " + self.token,
                                   "Accept": "application/vnd.github+json",
                                   "X-GitHub-Api-Version": "2022-11-28",
                                   "Content-Type": "application/json"},
                          data=json.dumps(body).encode() if body is not None else None)
        with build_opener(NoRedirect()).open(request, timeout=30) as resp:
            raw = resp.read(MAX_DB * 2 + 1)
            if len(raw) > MAX_DB * 2:
                raise ValueError("State API response too large")
            return json.loads(raw)

    def read(self):
        ref = self.api("GET", "git/ref/heads/" + BRANCH)
        if ref.get("ref") != "refs/heads/" + BRANCH or ref.get("object", {}).get("type") != "commit":
            raise ValueError("Unexpected state ref")
        head = sha(ref["object"]["sha"])
        commit = self.api("GET", "git/commits/" + head)
        if commit.get("sha") != head:
            raise ValueError("State commit mismatch")
        tree = sha(commit["tree"]["sha"])
        file = self.api("GET", f"contents/{FILENAME}?ref={head}")
        if (file.get("type") != "file" or file.get("path") != FILENAME or
                file.get("encoding") != "base64" or type(file.get("size")) is not int or
                not 0 < file["size"] <= MAX_DB):
            raise ValueError("Missing or invalid persistent state; never initialize implicitly")
        data = base64.b64decode("".join(file["content"].split()), validate=True)
        if len(data) != file["size"] or not data.startswith(b"SQLite format 3\x00"):
            raise ValueError("Invalid database payload")
        return (head, tree), data

    def write(self, snapshot, data):
        head, tree = snapshot
        sha(head); sha(tree)
        if not 0 < len(data) <= MAX_DB:
            raise ValueError("State database exceeds configured limit")
        blob = sha(self.api("POST", "git/blobs", {
            "content": base64.b64encode(data).decode("ascii"),
            "encoding": "base64"})["sha"])
        new_tree = sha(self.api("POST", "git/trees", {
            "base_tree": tree, "tree": [{"path": FILENAME, "mode": "100644",
                                          "type": "blob", "sha": blob}]})["sha"])
        new_commit = sha(self.api("POST", "git/commits", {
            "message": "Update macOS build reservation ledger",
            "tree": new_tree, "parents": [head]})["sha"])
        # A concurrent commit based on the same parent is NOT a fast-forward.
        # An error/timeout is intentionally terminal; never issue a second PATCH.
        result = self.api("PATCH", "git/refs/heads/" + BRANCH,
                          {"sha": new_commit, "force": False})
        if (result.get("ref") != "refs/heads/" + BRANCH or
                result.get("object", {}).get("sha") != new_commit):
            raise ValueError("State write not acknowledged; stop")
        return new_commit


class GitHubLedger:
    def __init__(self, store):
        self.store = store

    def close(self):
        pass

    def _call(self, method, *args, write=False, **kwargs):
        snapshot, data = self.store.read()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / FILENAME
            path.write_bytes(data)
            local = Ledger(path)
            try:
                result = getattr(local, method)(*args, **kwargs)
            finally:
                local.close()
            if write:
                updated = path.read_bytes()
                if updated != data:
                    self.store.write(snapshot, updated)
            return result

    def get(self, *args, **kwargs):
        return self._call("get", *args, **kwargs)

    def active(self):
        return self._call("active")

    def reserve(self, *args, **kwargs):
        return self._call("reserve", *args, write=True, **kwargs)

    def begin_submission(self, *args, **kwargs):
        return self._call("begin_submission", *args, write=True, **kwargs)

    def submitted(self, *args, **kwargs):
        return self._call("submitted", *args, write=True, **kwargs)

    def uncertain(self, *args, **kwargs):
        return self._call("uncertain", *args, write=True, **kwargs)

    def finish(self, *args, **kwargs):
        return self._call("finish", *args, write=True, **kwargs)
