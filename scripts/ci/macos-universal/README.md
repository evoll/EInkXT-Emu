# macOS build and desktop Universal 2

The single `build` workflow uses the same build order as the other platforms.
Native QEMU and CLI builds run independently after `Vars`. The desktop build
consumes the already packaged binaries and the shared `desktop-resources`
artifact. The default candidate is Apple Silicon (`macos-latest`), with Intel execution checks under Rosetta.
Manual runs can select `macos-15` or `macos-latest` for the ARM cross-build,
or `macos_mode: native` to build each QEMU and CLI slice on its native runner
(the selected ARM label and `macos-15-intel`). These matrix rows run sequentially per
component. The final Desktop job merges both architectures on Apple Silicon.
Only a version-tag push publishes the release. On the temporary modernization
branch, push builds skip macOS while the isolated allocation probe runs; manual
builds include macOS. This guard must be removed after diagnostics.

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
