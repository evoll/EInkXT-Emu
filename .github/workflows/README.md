# CI and release workflow map

- **build — Build & Release** (`build.yml`, stable workflow and run identity `build`):
  normal pushes to main/release branches and PRs build QEMU, CLI and
  Desktop for Windows/Linux and the WASM emulator. Main pushes deploy Pages.
  Version tags also build the macOS packages and publish the base release,
  then independently append the macOS groups and refresh the checksum.
- **Build Configuration Tests** (`ci-contract.yml`): reusable read-only
  checks of pinned toolchains, package lock, package/asset validation,
  provider coordination, and runner diagnosis. Called once by the build
  and required by WASM, so release/Pages publication cannot bypass it.
  Standalone dispatch and CI-path pushes on other branches remain supported.
- **macOS — Backup Build**: explicit tag-only reserve/submit/reconcile
  using the persistent shared ledger and verified free-only balance.
- **macOS — Publish Missing Packages**: verify external packages and
  explicitly append to an existing release; default is read-only.
- **Network & TLS Tests**: independent TLS/relay regression and public
  certificate probe, including scheduled checks. The build retains its own
  relay tests as a release gate.

QEMU per-platform artifacts keep their file lists; a redundant separate
upload is no longer needed. Failed build Ninja evidence remains. Firmware
compatibility tests still run on all WASM builds. The extra X4 Pro paced
versus unpaced boot timing benchmark runs on release tags or when selected
in a manual dispatch (compare_boot_timing).

The workflow identity `build`, YAML job IDs, macOS job names, tag lock
group, provider workflow IDs and artifact naming contracts remain stable.
See [macOS CI packaging](../../scripts/ci/macos-universal/README.md) and
[external fallback instructions](../ci-external-macos/README.md).
