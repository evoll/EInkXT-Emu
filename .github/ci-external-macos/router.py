#!/usr/bin/env python3
"""Choose at most one external macOS provider using verified remaining budgets."""
import argparse
import json
import math
import re
import sys


def choose(budgets, required_minutes):
    if required_minutes <= 0:
        raise ValueError("Reservation must be positive")
    for provider in ("codemagic", "circleci"):
        entry = budgets.get(provider, {})
        # Unknown balances or enabled billing must never authorize a build.
        remaining = entry.get("remaining_minutes")
        if (entry.get("verified") is True and entry.get("paid_overage_disabled") is True
                and type(remaining) in (int, float) and math.isfinite(remaining) and remaining >= required_minutes):
            return provider
    return "none"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--reserve-minutes", type=int, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*", args.tag):
        parser.error("Expected a release version tag")
    budgets = json.load(sys.stdin)
    print(choose(budgets, args.reserve_minutes))


if __name__ == "__main__":
    main()
