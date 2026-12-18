# Stage 34.34 — Keep Intel macOS dependency setup bounded

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`

## Diagnosis

The successful Intel macOS QEMU job `154807510534` spent about 81 minutes in
`prerequisites-macos.sh` before reaching QEMU configuration. Its Homebrew log
said the Intel runner had no current bottles and would build 19 formulae from
source. Homebrew treated already-installed GLib, libgcrypt, libpng and pkgconf
as outdated and started upgrading them, along with Python and SDL dependencies.
The QEMU build itself then completed successfully.

## Changes

- Disable Homebrew auto-update and automatic upgrades of already-installed
  formulae in both QEMU and desktop macOS dependency-install steps. Missing
  packages such as libslirp and dosfstools remain installable.
- Remove the extra debug `configure --help` invocation from the macOS configure
  script; the normal configure command already reports errors and its Meson log.

## Validation

- Both macOS shell scripts pass `bash -n`.
- `git diff --check` passes.
- A fresh Intel macOS workflow run is required to confirm the install step now
  finishes without rebuilding the runner's outdated Homebrew packages.
