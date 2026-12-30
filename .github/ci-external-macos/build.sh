#!/usr/bin/env bash
# Shared build for an explicitly selected external macOS provider.
set -Eeuo pipefail
stage=checkout
trap 'printf "macOS build failed in stage %s at line %s (exit %s)\n" "$stage" "$LINENO" "$?" >&2' ERR
die() { echo "macOS build: $*" >&2; exit 1; }
start_stage() { stage=$1; printf '\n=== macOS build: %s ===\n' "$stage"; }
cd "$(git rev-parse --show-toplevel)"
: "${EXPECTED_SHA:?Expected exact commit SHA}"
: "${BUILD_REF:?Version tag or ci/runner-modernization}"
[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]] || die 'Invalid expected SHA'
[[ "$(git rev-parse HEAD)" == "$EXPECTED_SHA" ]] || die 'Checked-out commit differs from expected SHA'
if [[ "$BUILD_REF" == ci/runner-modernization ]]; then
    export VERSION="g${EXPECTED_SHA:0:8}"
else
    [[ "$BUILD_REF" =~ ^[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*$ ]] || die 'Invalid build ref'
    git fetch --no-tags origin "refs/tags/$BUILD_REF"
    [[ "$(git rev-parse 'FETCH_HEAD^{commit}')" == "$EXPECTED_SHA" ]] || die 'Tag no longer identifies expected commit'
    export VERSION="${BUILD_REF//-/_}"
fi
export GITHUB_REPOSITORY=evoll/EInkXT-Emu
export MACOSX_DEPLOYMENT_TARGET=12.3
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1
export RUNNER_TEMP="$(mktemp -d)"
trap 'rm -rf "$RUNNER_TEMP"' EXIT
start_stage runner
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || die 'Requires native Apple Silicon macOS runner'
sw_vers
xcodebuild -version
xcrun --show-sdk-version
if ! arch -x86_64 /usr/bin/true; then
    sudo softwareupdate --install-rosetta --agree-to-license
fi
arch -x86_64 /usr/bin/true

start_stage homebrew
bash .github/ci-external-macos/brew_install.sh --update cmake ninja pkgconf meson autoconf automake libtool autoconf-archive dosfstools
export PATH="$HOME/.cargo/bin:$PATH"
start_stage python
source .github/ci-external-macos/python_setup.sh
setup_python "$RUNNER_TEMP/python"
source .github/ci-external-macos/node_setup.sh
setup_node "$RUNNER_TEMP/node"
start_stage rust-node
if ! command -v rustup >/dev/null; then
    bash .github/ci-external-macos/brew_install.sh rustup
fi
source .github/ci-external-macos/rust_setup.sh
setup_rust_toolchain 1.101.0
source .github/ci-external-macos/pnpm_setup.sh
setup_pnpm 12.31.0 "$PWD/eink-qemu/desktop" "$RUNNER_TEMP/pnpm"

start_stage universal-preflight
bash scripts/ci/macos-universal/test_lipo.sh

start_stage qemu
bash scripts/ci/macos-universal/build-qemu.sh both
python3 scripts/ci/macos-universal/package.py qemu --work "$RUNNER_TEMP/eink-universal" --arch both
start_stage cli
(
    cd eink-qemu/desktop
    for target in aarch64-apple-darwin x86_64-apple-darwin; do
        cargo build --locked --release -p eink-qemu-cli --target "$target"
        cargo test --locked -p eink-qemu-cli --target "$target"
    done
)
python3 scripts/ci/macos-universal/package.py cli --arch both
start_stage desktop
mkdir "$RUNNER_TEMP/macos-dist"
find release-dist -name '*.tar.xz' -exec cp '{}' "$RUNNER_TEMP/macos-dist/" \;
sh eink-qemu/desktop/scripts/prepare-resources.sh
python3 scripts/ci/macos-universal/stage.py "$RUNNER_TEMP/macos-dist" "$RUNNER_TEMP/eink-desktop-slices"
(
    cd eink-qemu/desktop
    pnpm install --frozen-lockfile
    # Build with the same tests and packaging contract as GitHub Actions.
    tests=()
    for test in ../tests/*.mjs; do
        [[ "$test" == ../tests/test_sd_erase.mjs ]] || tests+=("$test")
    done
    node --test "${tests[@]}"
    pnpm exec tsc --noEmit
    cargo test --workspace
    pnpm tauri build --target universal-apple-darwin --bundles app,dmg \
        --config src-tauri/tauri.bundle.conf.json \
        --config '{"build":{"beforeBuildCommand":"pnpm build:web"}}'
    app=target/universal-apple-darwin/release/bundle/macos/EInkXT-Emu.app
    executable=$(/usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$app/Contents/Info.plist")
    for binary in "$app/Contents/MacOS/$executable" "$app/Contents/MacOS/eink-qemu" \
        "$app/Contents/Resources/qemu/bin/qemu-system-xtensa" \
        "$app/Contents/Resources/qemu/bin/qemu-system-riscv32" \
        "$app/Contents/Resources/qemu/plugins/libheaptrace.dylib"; do
        python3 ../../scripts/ci/macos-universal/stage.py --verify-universal "$binary"
    done
    codesign --verify --deep --strict "$app"
    for cpu in arm64 x86_64; do
        arch "-$cpu" "$app/Contents/MacOS/eink-qemu" --version
        for qemu in qemu-system-xtensa qemu-system-riscv32; do
            arch "-$cpu" "$app/Contents/Resources/qemu/bin/$qemu" -machine none -netdev help | grep vmnet-bridged
        done
        EINK_SMOKE_ARCH="$cpu" python3 ../../.github/workflows/scripts/smoke-bundled-qemu.py "$app/Contents/Resources/qemu"
    done
)
start_stage artifacts
python3 scripts/ci/macos-universal/package.py desktop
python3 .github/ci-external-macos/artifacts.py collect --source release-dist --output external-macos-dist --sha "$EXPECTED_SHA" --ref "$BUILD_REF"
