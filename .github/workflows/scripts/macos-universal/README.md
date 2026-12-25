# macOS Universal 2

The Universal 2 job runs on Apple Silicon. It builds static third-party
libraries for arm64 and x86_64 with pinned vcpkg ports, compiles QEMU for
each host architecture, and merges the executable and heaptrace slices with
`lipo`. Rust builds both CLI slices and Tauri builds the universal app.

Run a test build with **macOS Universal 2** in GitHub Actions. Its DMG is
available as a workflow artifact. For version tags, the standard build workflow
calls this workflow and waits for both architecture smoke tests. The release
then includes the Universal 2 desktop DMG, CLI archive and QEMU archives.
A missing or failing macOS job blocks publication of the complete release.
Ordinary pushes and pull requests do not start a macOS build unless the
Universal 2 workflow or its scripts changed.

The default runner is `macos-26`. To use an available self-hosted Apple
Silicon runner, set the repository Actions variable `MACOS_UNIVERSAL_RUNNER`
to its unique runner label. That runner needs the same build tools and
permissions as the hosted image.

The build requires Xcode command-line tools, Homebrew for build tools, and
Rosetta for the x86_64 execution test. The app is ad-hoc signed. Static
third-party libraries retain their respective licenses. The dependency
versions are pinned by the vcpkg revision in `build-qemu.sh`.

The x86_64 libgcrypt port disables assembly to avoid unresolved MPI symbols
in the cross-built static archive. The overlay is generated from the pinned
port and rejects unexpected port layouts. The ARM64 port retains its defaults.
