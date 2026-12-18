# Stage 34.34 — Bound Intel macOS dependency setup

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`

## Diagnosis

The earlier successful Intel macOS QEMU job `154807510534` spent about
81 minutes in `prerequisites-macos.sh`. A first mitigation disabled Homebrew
auto-update and upgrades of explicitly requested installed formulae.

Fresh Intel jobs on commit `169f353` still spent 57m31s and 73m43s in
prerequisite setup. Homebrew reported no Intel bottles and 15 formulae building
from source, including OpenSSL 4 and Python 3.15. QEMU configure and both
x86_64 targets eventually succeeded, but that approach remained too slow.

The `feebddf` attempt used Homebrew's unsupported `--ignore-dependencies`
option and failed during SDL3 CMake configuration. That path was discarded.
On `196c0f2`, the replacement source-build path completed prerequisites in
2m25s: SDL2 2.32.10 and the QEMU-pinned libslirp source were installed into the
runner's Homebrew prefix.

## Changes

- Keep the no-auto-update/no-upgrade Homebrew settings and avoid installing
  newer dependency trees on Intel.
- On Intel, use the runner's preinstalled GLib, libgcrypt, libpng, CMake, Ninja,
  Pixman, pkgconf, and Python.
- Build SDL2 from the official 2.32.10 archive after verifying its SHA-256.
- Build libslirp from the commit pinned by QEMU's `subprojects/slirp.wrap`.
- Keep Homebrew binary-package installation on Apple Silicon.
- Restore the executable `configure-macos.sh` after it was accidentally
  omitted from the generated tree for commit `196c0f2`.

## Validation

- The source-build script passed `bash -n` before publication.
- Intel prerequisites completed successfully in 2m25s. The following configure
  step did not run because the prior commit omitted `configure-macos.sh`; this
  checkpoint restores the script and awaits a fresh configure/build run.
