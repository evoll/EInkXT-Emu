#!/usr/bin/env bash

set -euo pipefail

# Do not allow a network hiccup to look like a hung macOS build. GitHub's
# runner images include these variables for git's HTTP transport.
export GIT_TERMINAL_PROMPT=0
export GIT_HTTP_LOW_SPEED_LIMIT=1024
export GIT_HTTP_LOW_SPEED_TIME=30

# Keep the macOS runner's compatible preinstalled formulae. Intel macOS no
# longer has Homebrew bottles, so resolving a new dependency tree can otherwise
# compile OpenSSL, Python, and many unrelated formulae from source.
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_INSTALL_UPGRADE=1
export HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1

if [[ "$(uname -m)" == "x86_64" ]]; then
  # GitHub's Intel macOS image includes these build and QEMU libraries.
  # Avoid Homebrew install requests for them because their outdated formulae
  # are intentionally retained on this Tier 3 Homebrew platform.
  for formula in glib libgcrypt libpng cmake ninja pixman pkgconf; do
    brew list --versions "$formula" >/dev/null || {
      printf 'required runner formula is missing: %s\n' "$formula" >&2
      exit 1
    }
  done
  command -v python3 >/dev/null
  command -v cmake >/dev/null
  command -v ninja >/dev/null
  command -v pkg-config >/dev/null

  brew_prefix=$(brew --prefix)
  work_dir="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/eink-macos-dependencies"
  mkdir -p "$work_dir"

  # Build upstream SDL2 directly. The small source archive is pinned and
  # checksum-verified; this avoids Homebrew's SDL3 compatibility dependency.
  sdl_archive="$work_dir/SDL2-2.32.10.tar.gz"
  curl --fail --location --silent --show-error \
    --connect-timeout 20 --max-time 180 --retry 3 --retry-max-time 420 \
    'https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/SDL2-2.32.10.tar.gz' \
    --output "$sdl_archive"
  echo '5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165  '"$sdl_archive" \
    | shasum --check
  tar -xzf "$sdl_archive" -C "$work_dir"
  cmake -S "$work_dir/SDL2-2.32.10" -B "$work_dir/SDL2-build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$brew_prefix" \
    -DSDL_SHARED=ON \
    -DSDL_STATIC=OFF \
    -DSDL_TEST=OFF \
    -DSDL_TESTS=OFF
  cmake --build "$work_dir/SDL2-build" --parallel 2
  cmake --install "$work_dir/SDL2-build"

  # Build the exact libslirp revision already pinned by QEMU's slirp.wrap,
  # using the runner's GLib, Meson, Ninja, and pkg-config.
  meson_venv="$work_dir/meson-venv"
  python3 -m venv "$meson_venv"
  "$meson_venv/bin/pip" install --disable-pip-version-check \
    --retries 3 --timeout 30 --no-deps 'meson==1.11.1'
  export PATH="$meson_venv/bin:$PATH"
  slirp_src="$work_dir/libslirp"
  git init "$slirp_src"
  git -C "$slirp_src" -c http.lowSpeedLimit=1024 -c http.lowSpeedTime=30 \
    fetch --depth=1 --no-tags \
    'https://gitlab.freedesktop.org/slirp/libslirp.git' \
    26be815b86e8d49add8c9a8b320239b9594ff03d
  git -C "$slirp_src" checkout --detach FETCH_HEAD
  meson setup "$work_dir/libslirp-build" "$slirp_src" \
    --prefix="$brew_prefix" -Ddefault_library=both
  ninja -C "$work_dir/libslirp-build"
  ninja -C "$work_dir/libslirp-build" install

  pkg-config --modversion sdl2
  pkg-config --modversion slirp
else
  brew install \
    glib \
    libgcrypt \
    libpng \
    libslirp \
    ninja \
    pixman \
    pkg-config \
    python3 \
    sdl2
fi

# QEMU configure installs its bundled Meson into build/pyvenv.
command -v python3
python3 --version
