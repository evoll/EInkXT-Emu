"""One explicitly authorized test; never rerun submission or publish releases."""
import json
import os
import sys
import time
from pathlib import Path
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from circleci_artifacts import NoRedirect
from coordinator import submit, http, CM_ACTIVE, CM_TERMINAL
from github_ledger import GitHubLedger, GitHubStore
from codemagic_fetch import get_build, fetch, download, APP_ID, verify_identity

REF = "ci/runner-modernization"
TEAM = "6b321f97a9641dbe085cb6e0"
VERIFIED_AT = "2026-12-30T07:45:07+00:00"
PREVIOUS_CODEMAGIC = {"6b335b6cddf4d4e19cd337b1", "6b33a3ef41d073c39bbac153", "6b33b02f41d073c39bbac850", "6b34014c39b5d8e5a1ab7c2b", "6b3437d2f9d6b701b71a9abf"}
CIRCLE_IDS = {
    "c90ff692-32ec-4b73-9518-418a2d869b7a",
    "f2bc41a0-5528-427b-94c6-c03dcbd858cb",
    "2f39e529-5835-4f3c-b921-85f4760aef19",
    "6505fe86-c302-4a30-85d3-5cfc4deba0e6",
}


def get(url, header, token):
    if not token:
        raise ValueError("Missing API credential")
    req = Request(url, headers={header: token, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=30) as resp:
        return json.load(resp)


def preflight():
    token = os.environ["CIRCLECI_TOKEN"]
    base = "https://circleci.com/api/v2"
    data = get(base + "/project/gh/evoll/EInkXT-Emu/pipeline", "Circle-Token", token)
    ids = {x["id"] for x in data["items"]}
    if data.get("next_page_token") or ids != CIRCLE_IDS:
        raise ValueError("Unexpected CircleCI pipeline list; stop")
    for run_id in sorted(ids):
        result = get(base + f"/pipeline/{run_id}/workflow", "Circle-Token", token)
        if result.get("next_page_token") or not result["items"] or any(
            x["status"] not in {"success", "failed", "canceled", "error", "not_run"}
            for x in result["items"]
        ):
            raise ValueError("CircleCI not terminal")
    print("All four known CircleCI pipelines terminal", flush=True)

    result = get(f"https://codemagic.io/api/v3/teams/{TEAM}/builds",
                 "x-auth-token", os.environ["CODEMAGIC_API_TOKEN"])
    data = result.get("data")
    print("Codemagic list envelope keys:", sorted(result.keys()), flush=True)
    pagination = ("cursor", "next", "next_page", "next_page_token", "next_cursor", "has_more")
    if any(result.get(key) for key in pagination):
        raise ValueError("Codemagic list not exhaustive")
    if isinstance(data, dict):
        if any(data.get(key) for key in pagination):
            raise ValueError("Codemagic list not exhaustive")
        data = data.get("builds", data.get("items"))
    if not isinstance(data, list) or len(data) != len(PREVIOUS_CODEMAGIC) or {row.get("id") for row in data} != PREVIOUS_CODEMAGIC:
        raise ValueError("Unexpected Codemagic history; no dispatch")
    for run_id in sorted(PREVIOUS_CODEMAGIC):
        previous = get_build(os.environ["CODEMAGIC_API_TOKEN"], run_id)
        if previous.get("id") != run_id or previous.get("status") not in CM_TERMINAL:
            raise ValueError("Previous Codemagic build not terminal")
    print("All five known Codemagic builds terminal", flush=True)


def start():
    preflight()
    ledger = GitHubLedger(GitHubStore(os.environ["GH_TOKEN"]))
    if ledger.active() or ledger.get(REF, os.environ["GITHUB_SHA"]):
        raise ValueError("Outstanding or duplicate durable reservation")
    try:
        result = submit(ledger, {
            "verified_at": VERIFIED_AT,
            "budgets": {"codemagic": {"verified": True, "paid_overage_disabled": True,
                                       "remaining_minutes": 132}},
            "config": {"codemagic_app_id": APP_ID},
        }, 120, REF, os.environ["GITHUB_SHA"], http, os.environ)
        if result.get("state") != "submitted" or result.get("provider") != "codemagic":
            raise ValueError("No build submitted")
        run_id = result["remote_id"]
        print("Submitted Codemagic build:", run_id, flush=True)
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            out.write(f"remote_id={run_id}\n")
    finally:
        ledger.close()


def monitor():
    token = os.environ["CODEMAGIC_API_TOKEN"]
    run_id = os.environ["REMOTE_ID"]
    deadline = time.monotonic() + 155 * 60
    previous = None
    while time.monotonic() < deadline:
        try:
            build = get_build(token, run_id)
        except (URLError, TimeoutError):
            print("Temporary read failure; no POST", flush=True)
            time.sleep(60)
            continue
        if build.get("id") != run_id:
            raise ValueError("Build identity mismatch")
        status = build.get("status")
        if status != previous:
            if status not in CM_ACTIVE and status not in CM_TERMINAL:
                raise ValueError("Unknown status")
            print("Codemagic build status:", status, flush=True)
            previous = status
        if status in CM_TERMINAL:
            # The remote job has ended, independently of archive verification.
            verify_identity(build, run_id, os.environ["GITHUB_SHA"], REF)
            ledger = GitHubLedger(GitHubStore(os.environ["GH_TOKEN"]))
            try:
                ledger.finish(REF, os.environ["GITHUB_SHA"], CM_TERMINAL[status],
                              confirmed_remote_id=run_id)
            finally:
                ledger.close()
            if status != "finished":
                raise ValueError("Provider build finished without success")
            break
        time.sleep(60)
    else:
        raise ValueError("Read-only monitoring timed out; reconcile before another test")
    # Only schema and non-secret validation facts are logged; never signed URLs.
    print("Build fields:", sorted(build.keys()), flush=True)
    print("Expected app/workflow match:", build.get("app_id") == APP_ID,
          (build.get("workflow") or {}).get("id") == "eink-macos", flush=True)
    rows = build.get("artifacts")
    if isinstance(rows, list):
        print("Artifact count:", len(rows), flush=True)
        for row in rows:
            print("Artifact fields:", sorted(row.keys()), flush=True)
            url = row.get("short_lived_download_url")
            if isinstance(url, str):
                parsed = urlsplit(url)
                print("Artifact hostname:", parsed.hostname,
                      "path begins /artifacts/:", parsed.path.startswith("/artifacts/"), flush=True)
            print("ZIP suffix:", str(row.get("name", "")).endswith("_artifacts.zip"), flush=True)
    result = fetch(lambda rid: get_build(token, rid), download, run_id,
                   os.environ["GITHUB_SHA"], REF, Path("external-macos-verified"))
    print("Verified packages:", len(result["files"]), flush=True)


if __name__ == "__main__":
    try:
        if os.environ.get("GITHUB_REF") != "refs/heads/" + REF or os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
            raise ValueError("Not the authorized test branch/attempt")
        {"submit": start, "fetch": monitor}[sys.argv[1]]()
    except HTTPError as exc:
        sys.exit(f"Read failed: HTTP {exc.code}; no automatic retry of submission")
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        # Never print server-provided exceptions which may contain signed URLs.
        sys.exit(f"Test stopped ({type(exc).__name__}); reconcile before any other external build")
