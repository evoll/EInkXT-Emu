# macOS build and desktop Universal 2

The single `build` workflow uses the same build order as the other platforms.
Native QEMU and CLI builds run independently after `Vars`. The desktop build
consumes the already packaged binaries and the shared `desktop-resources`
artifact. All macOS jobs run on Apple Silicon (`macos-26`); Intel execution
checks use Rosetta. The regular branch/PR and manual builds include macOS,
and only a version-tag push publishes the release.

The release contains seven macOS assets:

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
