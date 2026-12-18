#!/usr/bin/env bash

set -euo pipefail

# Keep the macOS runner's compatible preinstalled formulae. Intel macOS no
# longer has Homebrew bottles, so resolving a new dependency tree can otherwise
# compile OpenSSL, Python, and many unrelated formulae from source.
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_INSTALL_UPGRADE=1
export HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1

if [[ "$(uname -m)" == "x86_64" ]]; then
  # These libraries are already installed on the Intel runner. Listing them
  # explicitly prevents Homebrew from upgrading them as dependencies.
  brew install glib libgcrypt libpng cmake ninja pixman pkg-config

  # Use the runner's Python for Meson and build only the missing formulae.
  # SDL2 compatibility uses SDL3; libslirp builds against the existing GLib.
  meson_venv="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/eink-qemu-meson"
  python3 -m venv "$meson_venv"
  "$meson_venv/bin/pip" install --disable-pip-version-check --no-deps 'meson==1.11.1'
  export PATH="$meson_venv/bin:$PATH"

  brew install --ignore-dependencies sdl3
  brew install --ignore-dependencies sdl2
  brew install --ignore-dependencies libslirp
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
