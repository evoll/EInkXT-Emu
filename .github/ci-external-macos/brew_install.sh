#!/usr/bin/env bash
# Recover only the observed preinstalled Homebrew CA formula link conflict.
set -euo pipefail
if [[ $# -eq 0 ]]; then
    echo 'Usage: brew_install.sh FORMULA ...' >&2
    exit 2
fi
log=$(mktemp)
trap 'rm -f "$log"' EXIT
export HOMEBREW_NO_COLOR=1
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
