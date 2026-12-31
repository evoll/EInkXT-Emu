#!/usr/bin/env python3
"""Prepare exactly one validated API request. No network or credentials."""
import argparse
import json
import re
import sys

from artifacts import version_for
from router import choose


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Missing or invalid provider project identifier")
    return value


def plan(budgets, required_minutes, ref, sha, config):
    version_for(ref, sha)
    if ref == "ci/runner-modernization":
        raise ValueError("External submission requires a version tag")
    if type(required_minutes) is not int or required_minutes < 120:
        raise ValueError("Reserve at least 120 minutes for the full build")
    provider = choose(budgets, required_minutes)
    if provider == "none":
        return {"provider": "none", "reason": "No verified free capacity"}
    if provider == "codemagic":
        app = identifier(config.get("codemagic_app_id"))
        return {"provider": provider, "method": "POST",
                "url": f"https://codemagic.io/api/v3/apps/{app}/builds",
                "body": {"workflow_id": "eink-macos", "tag": ref,
                         "environment": {"variables": {"EXPECTED_SHA": sha, "BUILD_REF": ref}}}}
    # This project uses GitHub OAuth, for which the V2 project pipeline
    # endpoint is the one confirmed by the isolated macOS tests. The V3 run
    # endpoint previously rejected the request. Do not silently substitute it.
    slug = config.get("circleci_project_slug")
    if slug != "gh/evoll/EInkXT-Emu":
        raise ValueError("Unverified CircleCI OAuth project slug")
    return {"provider": provider, "method": "POST",
            "url": f"https://circleci.com/api/v2/project/{slug}/pipeline",
            "body": {"tag": ref, "parameters": {"external_macos": True,
                                              "expected_sha": sha, "build_ref": ref}}}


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
