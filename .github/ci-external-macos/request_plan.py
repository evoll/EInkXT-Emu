#!/usr/bin/env python3
"""Prepare exactly one validated API request. No network or credentials."""
import argparse
import json
import re
import sys
from urllib.parse import urlencode

from artifacts import version_for
from router import choose


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Missing or invalid provider project identifier")
    return value


def plan(budgets, required_minutes, ref, sha, config):
    version_for(ref, sha)
    if required_minutes < 120:
        raise ValueError("Reserve at least 120 minutes for the full build")
    provider = choose(budgets, required_minutes)
    if provider == "none":
        return {"provider": "none", "reason": "No verified free capacity"}
    key = "branch" if ref == "ci/runner-modernization" else "tag"
    if provider == "codemagic":
        app = identifier(config.get("codemagic_app_id"))
        return {"provider": provider, "method": "POST",
                "url": f"https://api.codemagic.io/api/v3/apps/{app}/builds",
                "body": {"workflowId": "eink-macos", key: ref,
                         "environment": {"variables": {"EXPECTED_SHA": sha, "BUILD_REF": ref}}}}
    pipeline = identifier(config.get("circleci_pipeline_id"))
    url = "https://circleci.com/api/v3/runs"
    if config.get("circleci_project_id"):
        url += "?" + urlencode({"filter[project_id]": identifier(config["circleci_project_id"])})
    return {"provider": provider, "method": "POST", "url": url,
            "body": {"data": {"attributes": {
                "config": {key: ref}, "checkout": {key: ref},
                "parameters": {"external_macos": True, "expected_sha": sha, "build_ref": ref}},
                "references": {"pipeline": {"id": pipeline}}}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--reserve-minutes", required=True, type=int)
    args = parser.parse_args()
    settings = json.load(sys.stdin)
    print(json.dumps(plan(settings["budgets"], args.reserve_minutes, args.ref,
                          args.sha, settings["config"]), indent=2))


if __name__ == "__main__":
    main()
