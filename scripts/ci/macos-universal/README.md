# macOS Universal 2

The `build` workflow builds macOS only for version tags. To check the
same build without publishing, run **build** manually with
`macos_test` enabled. The regular Linux and Windows checks also run.

The macOS job builds QEMU and CLI slices on Apple Silicon, merges them with
`lipo`, and builds the Universal 2 desktop app. The job checks both
architectures, signs the bundle ad hoc and runs the bundled QEMU under
arm64 and Rosetta x86_64. The release collects separate desktop DMG,
CLI, Xtensa QEMU and RISC-V QEMU archives. Each macOS archive contains
both architectures. WASM is deployed to Pages and is not a release asset.

`build-qemu.sh` pins vcpkg and builds static dependencies for both
architectures. The triplets describe the two targets. The libgcrypt
overlay disables assembly for x86_64 to avoid unresolved MPI symbols.
`stage.py` merges and checks binaries, `package.py` creates the
release archives and manifests. The `test_*.py` files cover staging
and the libgcrypt overlay.

The runner requires Xcode command-line tools, Homebrew and Rosetta.
The minimum deployment target is macOS 12.3. Third-party license notices
are included in the QEMU bundle.
