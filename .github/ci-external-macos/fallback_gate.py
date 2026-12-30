#!/usr/bin/env python3
"""Read-only production fallback gate: no external build on healthy GitHub CI."""
import importlib.util
from pathlib import Path

import artifacts
import late_release

spec = importlib.util.spec_from_file_location(
    "macos_retry", Path(__file__).resolve().parents[1] / "workflows/scripts/macos-retry-plan.py")
retry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retry)


def require(ref, sha, run_id, *, api=retry.api, analyze=retry.analyze,
            resolve=late_release.resolve_tag, idle=late_release.internal_is_idle,
            release_factory=late_release.release_assets.Release):
    late_release.release_version(ref, sha)
    if type(run_id) is not int or run_id < 1:
        raise ValueError("An exact GitHub release build run ID is required")
    run_path = f"repos/{late_release.REPO}/actions/runs/{run_id}"
    run = api(run_path)
    if (run.get("id") != run_id or run.get("path") != late_release.BUILD_WORKFLOW_PATH or
            run.get("event") != "push" or run.get("head_branch") != ref or
            run.get("head_sha") != sha or run.get("status") != "completed"):
        raise ValueError("GitHub run is not the completed exact release build")
    if resolve(ref) != sha or not idle(ref, sha):
        raise ValueError("Tag changed or original builds are active")
    result = analyze(late_release.REPO, run_id)
    jobs = result.get("jobs", [])
    if (result.get("status") != "completed" or result.get("attempt") != run.get("run_attempt") or
            not any(j.get("state") == "allocation-failure" for j in jobs)):
        raise ValueError("No verified hosted macOS runner allocation failure")
    if any(j.get("state") not in ("allocation-failure", "success") and
           not (j.get("state") == "inspect-build" and j.get("conclusion") == "skipped")
           for j in jobs):
        raise ValueError("Inspect other macOS failures before falling back")
    existing = release_factory(late_release.REPO, ref).assets()
    late_release.release_assets.checksum_content(existing, artifacts.PROJECT, artifacts.version_for(ref, sha), [])
    missing = {n for n in artifacts.expected(ref, sha)
               if n not in existing or existing[n].get("state") != "uploaded"}
    if not missing:
        raise ValueError("All macOS release packages already exist")
    current = api(run_path)
    if (current.get("path") != late_release.BUILD_WORKFLOW_PATH or current.get("id") != run_id or
            current.get("status") != "completed" or current.get("run_attempt") != run.get("run_attempt") or
            resolve(ref) != sha or not idle(ref, sha)):
        raise ValueError("GitHub run or tag changed during fallback check")
    return sorted(missing)
