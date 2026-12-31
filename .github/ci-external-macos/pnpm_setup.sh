#!/usr/bin/env bash
# Install the pinned pnpm into CI-private storage, not a provider's global bin.
setup_pnpm() {
    local version=$1 project=$2 prefix=$3 actual resolved
    [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$project" == /* && "$prefix" == /* ]] || return 1
    # Require explicit project ownership of the package-manager selection.
    node -e 'const p=require(process.argv[1]); if(p.packageManager !== "pnpm@" + process.argv[2]) process.exit(1)' \
        "$project/package.json" "$version" || return 1
    mkdir -p "$prefix" || return 1
    # pnpm 12 ships a native executable; allow only the pinned package's
    # lifecycle scripts, not all scripts in the provider's npm configuration.
    (cd "$project" && npm install --global --prefix "$prefix" \
        --allow-scripts="pnpm@$version" "pnpm@$version") || return 1
    [[ -x "$prefix/bin/pnpm" ]] || return 1
    export PATH="$prefix/bin:$PATH"
    hash -r
    resolved=$(command -v pnpm) || return 1
    [[ "$resolved" == "$prefix/bin/pnpm" ]] || return 1
    # Check within the actual pnpm project, not the runner's parent Yarn
    # project. This also catches a provider shim that resolves the wrong tool.
    actual=$(cd "$project" && pnpm --version) || return 1
    if [[ "$actual" != "$version" ]]; then
        echo "Unexpected pnpm version: $actual" >&2
        return 1
    fi
    printf 'Pinned pnpm %s\n' "$actual"
}
