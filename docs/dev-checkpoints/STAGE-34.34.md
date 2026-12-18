# Stage 34.34 — Bound Intel macOS dependency setup

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`

## Diagnosis

The earlier successful Intel macOS QEMU job `154807510534` spent about
81 minutes in `prerequisites-macos.sh`. A first mitigation disabled Homebrew
auto-update and upgrades of explicitly requested installed formulae.

The fresh Intel jobs on commit `169f353` still spent 57m31s and 73m43s in
prerequisite setup. Their Homebrew logs reported no bottles for Intel macOS
and 15 formulae building from source, including dependency upgrades such as
OpenSSL 4 and Python 3.15. QEMU configure and both x86_64 macOS targets
ultimately succeeded, but the first mitigation did not remove the long build.

The next attempt on `feebddf` avoided those dependency trees, but Homebrew's
unsupported `--ignore-dependencies` option caused the SDL3 build to fail
during CMake configuration. That approach was discarded.

## Changes

- Keep the no-auto-update/no-upgrade settings for Homebrew and suppress its
  installed-dependents check.
- On Intel, use the runner's preinstalled GLib, libgcrypt, libpng, CMake, Ninja,
  Pixman, pkgconf, and Python without asking Homebrew to upgrade them.
- Build SDL 2.32.10 from the upstream release archive with a checked SHA-256.
- Build libslirp from the exact commit already pinned in QEMU's
  `subprojects/slirp.wrap`, using Meson, Ninja, and the runner's GLib.
- Keep Homebrew binary-package installation for Apple Silicon.

## Validation

- The previous Intel run confirms that the x86_64 macOS configure and QEMU
  build succeed, but its dependency setup remains too slow.
- The source-build path in this checkpoint is awaiting CI on the next branch
  commit. Its setup script is syntax-checked before publication.
