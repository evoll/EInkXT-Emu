# Stage 34.34 — Bound Intel macOS dependency setup

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`

## Diagnosis

The earlier successful Intel macOS QEMU job `154807510534` spent about
81 minutes in `prerequisites-macos.sh`. A first mitigation disabled Homebrew
auto-update and upgrades of explicitly requested installed formulae.

The fresh Intel jobs on commit `169f353` still spent 57m31s and 73m43s in
prerequisite setup. Their Homebrew logs say there are no bottles for Intel
macOS and show 15 formulae building from source. Installing the missing
`libslirp`, `python3`, and `sdl2` also pulled upgrades such as OpenSSL 4,
Python 3.15, and other unrelated dependencies. QEMU configure and both
x86_64 macOS targets ultimately succeeded, but the first mitigation did not
remove the long dependency build.

## Changes

- Retain the no-auto-update/no-upgrade settings and suppress the installed
  dependents check.
- On Intel, reuse preinstalled GLib, libgcrypt, libpng, CMake, Ninja, Pixman,
  pkg-config, and Python. Install a pinned Meson into a temporary Python venv,
  then install SDL3, SDL2 compatibility, and libslirp without pulling their
  Homebrew dependency trees.
- Keep the standard Homebrew installation path on Apple Silicon, where bottles
  are available.
- Remove the debug-only `configure --help` invocation from the macOS
  configure script.

## Validation

- The prior Intel run proves that configure and QEMU build succeed, but its
  dependency install remains too slow.
- The new Intel installation path is awaiting CI on the next branch commit.
