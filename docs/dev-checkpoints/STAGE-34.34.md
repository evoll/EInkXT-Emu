# Stage 34.34 — Bound Intel macOS dependency setup

Date: 2026-12-18
Repository: https://github.com/evoll/EInkXT-Emu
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
- Commit `35620f4` restored the executable `configure-macos.sh`. On commit
  `648cdb0`, both Intel macOS targets completed prerequisite setup, configure,
  QEMU build, native backend verification, and package upload. The verification
  initially failed because the build-tree executable had an `@rpath` SDL2
  dependency but no embedded `LC_RPATH`; the app bundle normally supplies its
  own runtime layout later.
- The macOS verification step now exports Homebrew's `lib` directory through
  `DYLD_LIBRARY_PATH`, which lets dyld resolve the source-built SDL2 and
  libslirp while running the pre-bundle build artifact.
- On the new PR run for `648cdb0`, Intel Xtensa and RISC-V passed through
  packaging; Apple Silicon Xtensa also passed through packaging. Apple Silicon
  RISC-V and its CLI job were cancelled by Actions before completion. The
  previous PR run's Apple Silicon RISC-V target passed on `35620f4`; rerunning
  the cancelled `648cdb0` RISC-V job was also cancelled before it began.
- Both Intel native backend checks now pass, including the previously failing
  `vmnet-bridged` execution. The initial 2m25 prerequisite duration is confirmed
  by the successful Intel Xtensa run; the new paired Intel run also completed
  prerequisites successfully.
