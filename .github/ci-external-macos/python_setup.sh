#!/usr/bin/env bash
# Exact self-contained CPython release, independent of provider pyenv and Homebrew Python.
setup_python() {
    local prefix=$1 version=3.15.3 revision=20261211 target checksum archive ca
    [[ "$prefix" == /* && ! -e "$prefix" ]] || return 1
    [[ "$(uname -s)" == Darwin ]] || return 1
    case "$(uname -m)" in
        arm64) target=aarch64; checksum=6481800a99099ac2ec9fb995eb5ac4e44fd978d810219dfcce38a44e1cf20927 ;;
        x86_64) target=x86_64; checksum=8605476470d3fedd34330aa4f4180aed2a4202357148b50feb7827382e574c1f ;;
        *) echo "Unsupported macOS Python host" >&2; return 1 ;;
    esac
    archive="cpython-${version}+${revision}-${target}-apple-darwin-install_only.tar.gz"
    mkdir -p "$prefix" || return 1
    # https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261211
    (cd "$prefix" && curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --location --retry 3 \
        "https://github.com/astral-sh/python-build-standalone/releases/download/${revision}/$archive" -o "$archive" &&
        printf '%s  %s\n' "$checksum" "$archive" | shasum -a 256 -c - &&
        tar -xzf "$archive" --strip-components=1 && rm "$archive") || return 1
    unset PYTHONHOME PYTHONPATH VIRTUAL_ENV
    export PYTHONNOUSERSITE=1
    export PATH="$prefix/bin:$PATH"
    hash -r
    export EINK_BUILD_PYTHON="$prefix/bin/python3"
    [[ -x "$EINK_BUILD_PYTHON" && "$(command -v python3)" == "$EINK_BUILD_PYTHON" ]] || return 1
    # Use a normal trusted CA bundle. Never turn verification off.
    if command -v brew >/dev/null; then
        ca="$(brew --prefix)/etc/ca-certificates/cert.pem"
        if [[ -s "$ca" ]]; then export SSL_CERT_FILE="$ca"; fi
    fi
    "$EINK_BUILD_PYTHON" -I -c 'import ssl, sys; assert sys.version_info[:3] == (3, 15, 3); print(sys.version); print(ssl.OPENSSL_VERSION)' || return 1
    "$EINK_BUILD_PYTHON" -I -m venv "$prefix/probe-venv" || return 1
    "$prefix/probe-venv/bin/python" -I -m pip --version || return 1
    "$prefix/probe-venv/bin/python" -I -c 'import ssl, urllib.request; ctx=ssl.create_default_context(); assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED; response=urllib.request.urlopen("https://pypi.org/simple/qemu-qmp/", context=ctx, timeout=30); assert response.status == 200; response.close(); print("Verified HTTPS to PyPI")' || return 1
    rm -rf "$prefix/probe-venv"
}
