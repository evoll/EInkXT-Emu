#!/usr/bin/env bash
# Keep signed APT repositories and package set unchanged; tolerate transient network faults.
set -euo pipefail
if (($# == 0)); then
    echo "Usage: apt-install.sh [APT install options] PACKAGE..." >&2
    exit 2
fi
for attempt in 1 2 3; do
    opts=(-o Acquire::Retries=3 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30)
    # ARM hosted runners have occasionally resolved unreachable IPv6 ports mirrors.
    # First use the system default, then try IPv4 if the initial attempt fails.
    if [[ "${RUNNER_ARCH:-}" == ARM64 && "$attempt" -gt 1 ]]; then
        opts+=(-o Acquire::ForceIPv4=true)
    fi
    if sudo apt-get "${opts[@]}" --error-on=any update &&
        sudo apt-get "${opts[@]}" install -y "$@"; then
        exit 0
    fi
    if [[ "$attempt" == 3 ]]; then
        echo "APT dependency installation failed after three attempts" >&2
        exit 1
    fi
    sleep "$((attempt * 15))"
done
