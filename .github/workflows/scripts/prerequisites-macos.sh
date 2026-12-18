#!/usr/bin/env bash

set -euo pipefail

# Intel GitHub runners do not receive current Homebrew bottles. Avoid turning
# an install of one missing dependency into source builds for every outdated
# runner formula; keep existing compatible versions and install what is missing.
export HOMEBREW_NO_AUTO_UPDATE=1
export HOMEBREW_NO_INSTALL_UPGRADE=1

brew install \
  glib \
  libgcrypt \
  libpng \
  libslirp \
  ninja \
  pixman \
  pkg-config \
  python3 \
  sdl2 \
&& :

# QEMU configure installs its bundled Meson into build/pyvenv.
command -v python3
python3 --version
