# macOS build and desktop Universal 2

The single **Build & Release** workflow (`build.yml`) uses the same build order as the other platforms.
Native QEMU and CLI builds run independently after `Vars`. The desktop build
consumes the already packaged binaries and the shared `desktop-resources`
artifact. The default is Apple Silicon (`xcode-27`), with Intel execution checks under Rosetta.
Manual runs can select `macos-15`, `macos-26`, `macos-latest` or `xcode-27`
for the ARM cross-build, or `macos_mode: native` to build each QEMU and CLI
slice on its native runner (the selected ARM label and `macos-15-intel` or
`macos-26-intel`). These matrix rows run sequentially per component. The final
Desktop job merges both architectures on Apple Silicon. The manual-only
`build_scope` input can restrict execution to `macos-only` (including shared
resources) or `non-macos`. Ordinary pushes and pull requests build Windows, Linux and WASM.
macOS runs on release tags or explicit manual dispatch. Only a version-tag push publishes the release; manual scope runs
produce test artifacts only, not release assets.

## Hosted runner allocation incidents (December 2026)

GitHub staff acknowledged a Mac runner capacity shortage on December 13 and
planned gradual public-repository recovery in January–February 2027 (not a
service guarantee): [Community #211885](https://github.com/orgs/community/discussions/211885).
Other reports include [runner #4833](https://github.com/actions/runner/issues/4833)
and [Community #215654](https://github.com/orgs/community/discussions/215654).
Our [minimal probe](https://github.com/evoll/EInkXT-Emu/actions/runs/52143566023)
failed to acquire all three tested labels in attempt 1 (runner ID 0, no steps).
The [non-macOS CI](https://github.com/evoll/EInkXT-Emu/actions/runs/52144144179)
passed QEMU, CLI, Desktop and WASM. A green GitHub Status page does not rule
out per-image capacity shortages. Changing compilation or job execution
`timeout-minutes` cannot make an unassigned runner available.

Recovery procedure:

1. Inspect the affected run attempt and its job annotations. A cancelled job
   with an empty runner name, runner ID 0 and zero steps is consistent with
   allocation failure; also exclude a user/workflow cancellation by checking
   the annotations for the hosted-runner acquisition error.
2. Retry only the affected job and its dependents once from the original run
   (`gh run rerun RUN_ID --job JOB_ID`, where `JOB_ID` is the `databaseId`
   from `gh run view RUN_ID --json jobs --jq '.jobs[] | {name, databaseId}'`), rather than
   rebuilding successful Linux/Windows jobs. If it fails again at allocation,
   wait before any further attempt. Do not retry actual build/test failures
   without investigating them. Do not use an unattended infinite retry loop.
   The read-only helper gives a conservative diagnosis and prints at most one
   immediate retry recommendation per eligible job (only on attempt 1):
   `python3 .github/workflows/scripts/macos-retry-plan.py RUN_ID`.
   It needs authenticated GitHub CLI access to Actions and check-run annotations;
   if annotations are unavailable, it reports an unconfirmed allocation failure
   and emits no command. It never submits a retry. Choose only one command
   at a time and inspect the new attempt before taking further action.
3. For non-publishing tests, manually select `build_scope: macos-only` and
   choose another supported image. `macos-latest` currently maps to macOS 26,
   so switching between those two labels alone is not a distinct image test.
   No image guarantees availability. See the [hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
   and [Xcode 27 announcement](https://github.com/actions/runner-images/issues/15397).
   A manual run cannot publish a tag release.
4. If urgency requires a different provider, validate the exact commit and
   binaries on an independent Mac service first; do not attach an untrusted
   persistent self-hosted runner to public pull requests.

Publication is incremental on version-tag pushes. The Windows/Linux QEMU,
CLI and Desktop packages, source archive and initial SHA-256 manifest are
published first, after the non-macOS builds and WASM checks pass. A delayed or
failed macOS runner does not block this release. Each successful macOS build
(QEMU, CLI and Desktop) then attaches its own packages to the existing release,
independently of the other macOS upload jobs. A failed macOS component can be
retried using **Re-run failed jobs** in the original tag workflow; do not move
the tag or create another release. The final checksum job regenerates the
single checksum file from GitHub's uploaded asset digests after the upload jobs
settle, even if a component failed. Until then, the initial manifest may not
list newly attached macOS packages; GitHub also exposes the asset SHA-256
digest. Existing identical assets are skipped on retry; differing published
macOS assets are not silently replaced. A mutable GitHub release is required.

A complete release contains seven macOS assets:

- one `desktop-<version>-universal-apple-darwin.dmg` for Intel and Apple Silicon;
- two `cli-<version>-{aarch64,x86_64}-apple-darwin.tar.xz` archives;
- two `xtensa-softmmu-<version>-{aarch64,x86_64}-apple-darwin.tar.xz` archives;
- two `riscv32-softmmu-<version>-{aarch64,x86_64}-apple-darwin.tar.xz` archives.

All names start with the repository name. Only Desktop is a Universal 2
distribution: the CLI and QEMU archives contain a single host architecture.
The native archives retain the original `qemu/bin`, `qemu/share/qemu` and
`qemu/plugins` layout. WASM is a Pages build artifact, not a release asset.

`build-qemu.sh` pins vcpkg and builds static dependencies for both
architectures. The triplets describe the two targets; the libgcrypt overlay
disables assembly for x86_64 to avoid unresolved MPI symbols.
`package.py qemu --work <build-directory>` and `package.py cli` create and
check the architecture-specific release archives. `stage.py` extracts their
payloads and uses `lipo` only for the Desktop bundle. After signing and checking
both architecture slices, including QEMU display startup under Rosetta,
`package.py desktop` copies the single verified DMG into the release artifacts.

The runner requires Xcode command-line tools, Homebrew and Rosetta.
The minimum deployment target is macOS 12.3. Third-party license notices
are included in the QEMU archives and desktop bundle.
