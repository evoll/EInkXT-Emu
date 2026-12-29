#!/usr/bin/env bash
# Recover only the observed preinstalled Homebrew CA formula link conflict.
set -euo pipefail
refresh=0
if [[ ${1:-} == --update ]]; then
    refresh=1
    shift
fi
if [[ $# -eq 0 ]]; then
    echo 'Usage: brew_install.sh [--update] FORMULA ...' >&2
    exit 2
fi
log=$(mktemp)
trap 'rm -f "$log"' EXIT
export HOMEBREW_NO_COLOR=1
if [[ $refresh == 1 ]]; then
    # CircleCI's preinstalled brew code may be older than the current API
    # formula metadata (e.g. "unknown install step: run"). Refresh them
    # together once before installing anything, without global brew upgrade.
    brew --version
    # Hosted images may retain the retired Homebrew/autoupdate tap.
    # This build does not use it. Remove only this unused tap; never follow
    # its cross-owner redirect or install/trust the replacement.
    taps=$(brew tap)
    if grep -Fxq 'homebrew/autoupdate' <<< "$taps"; then
        echo 'Removing unused retired homebrew/autoupdate tap from CI runner.'
        brew untap homebrew/autoupdate
    fi
    brew update
    brew --version
fi
if brew install "$@" 2>&1 | tee "$log"; then
    exit 0
fi
if ! grep -Fq 'Cannot link ca-certificates' "$log" ||
   ! grep -Eq 'Another version is already linked: .*[/]ca-certificates/' "$log"; then
    echo 'Homebrew install failed (not the known CA formula link conflict).' >&2
    exit 1
fi
echo 'Repairing the preinstalled ca-certificates link; retrying tools once.' >&2
# No forced overwrites, removal of certificate stores, or TLS bypasses.
brew unlink ca-certificates
brew link ca-certificates
brew postinstall ca-certificates
brew install "$@"
