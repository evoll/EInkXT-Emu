#!/usr/bin/env bash
# Source after installing rustup. Homebrew rustup may not install cargo/rustc
# proxies in ~/.cargo/bin, so resolve the actual pinned toolchain executables.
setup_rust_toolchain() {
    local version=$1 cargo_bin rustc_bin toolchain_bin cargo_version rustc_version installed target
    export RUSTUP_TOOLCHAIN="$version"
    rustup toolchain install "$version" --profile minimal --target aarch64-apple-darwin,x86_64-apple-darwin || return 1
    cargo_bin=$(rustup which --toolchain "$version" cargo) || return 1
    rustc_bin=$(rustup which --toolchain "$version" rustc) || return 1
    if [[ "$cargo_bin" != /* || "$rustc_bin" != /* || ! -x "$cargo_bin" || ! -x "$rustc_bin" || "${cargo_bin%/*}" != "${rustc_bin%/*}" ]]; then
        echo 'Pinned Rust toolchain executables are missing or inconsistent' >&2
        return 1
    fi
    toolchain_bin=${cargo_bin%/*}
    export PATH="$toolchain_bin:$PATH"
    hash -r
    cargo_version=$(cargo --version) || return 1
    rustc_version=$(rustc --version) || return 1
    if [[ "$cargo_version" != "cargo $version "* || "$rustc_version" != "rustc $version "* ]]; then
        echo "Unexpected Rust version: $cargo_version / $rustc_version" >&2
        return 1
    fi
    installed=$(rustup target list --installed --toolchain "$version") || return 1
    for target in aarch64-apple-darwin x86_64-apple-darwin; do
        if ! printf '%s\n' "$installed" | grep -Fxq "$target"; then
            echo "Required Rust target missing: $target" >&2
            return 1
        fi
    done
    printf '%s\n%s\n' "$cargo_version" "$rustc_version"
}
