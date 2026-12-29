#!/usr/bin/env bash
# Exact official ARM64 Node LTS release; independent of provider shims.
setup_node() {
    local prefix=$1 version=26.15.1 archive
    local checksum=61736b6519adcc3142aba5a7cffe0763cd750f96b58a27ea4c95f109d9fe6515
    [[ "$prefix" == /* && ! -e "$prefix" ]] || return 1
    [[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || return 1
    mkdir -p "$prefix" || return 1
    archive="node-v${version}-darwin-arm64.tar.gz"
    # Checksum from https://nodejs.org/en/blog/release/v26.15.1 (signed SHASUMS).
    (cd "$prefix" && curl --proto '=https' --tlsv1.2 --fail --location --retry 3 \
        "https://nodejs.org/dist/v${version}/$archive" -o "$archive" &&
        printf '%s  %s\n' "$checksum" "$archive" | shasum -a 256 -c - &&
        tar -xzf "$archive" --strip-components=1 && rm "$archive") || return 1
    export PATH="$prefix/bin:$PATH"
    hash -r
    [[ "$(command -v node)" == "$prefix/bin/node" && "$(node --version)" == "v$version" ]] || return 1
    [[ "$(command -v npm)" == "$prefix/bin/npm" ]] || return 1
    node --version && npm --version
}
