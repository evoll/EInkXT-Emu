# macOS Universal 2

The Universal 2 job runs on Apple Silicon. It builds static third-party
libraries for arm64 and x86_64 with pinned vcpkg ports, compiles QEMU for
each host architecture, and merges the executable and heaptrace slices with
`lipo`. Rust builds both CLI slices and Tauri builds the universal app.

Run a test build with **macOS Universal 2** in GitHub Actions. Its DMG is
available as a workflow artifact. For a future release, the core release
workflow dispatches this workflow at the release tag. Only a DMG that passes
both architecture smoke tests is attached to that release. A missing macOS
runner does not prevent publication of Windows and Linux packages.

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
