# Stage 34.37 — Intel macOS desktop packaging

Date: 2026-12-19  
Repository: `https://github.com/evoll/EInkXT-Emu`  
Merged branch: `fix/intel-macos-build-timeouts`  
Base: `94d373b2b5c9849b7b46ba16b5961cfc8630bd5f`  
Merge commit: `540058a08a3595808abc2c38295cb3d7a291216e`

## Reproduced issue

GitHub Actions run [50404392079](https://github.com/evoll/EInkXT-Emu/actions/runs/50404392079)
passed the Intel macOS QEMU Xtensa and RISC-V builds and the Intel CLI build.
Its Intel desktop job then failed during QEMU staging:

```text
Library not loaded: @rpath/libSDL2-2.0.0.dylib
Reason: no LC_RPATH's found
bundle-qemu.sh: qemu-system-riscv32 needs --enable-vmnet for bridged Wi-Fi
```

The dependency step completed in about 4 minutes 52 seconds. It compiled the
pinned SDL2 and libslirp dependencies and installed `dosfstools`; this was a
slow step, not an infinite build. The QEMU binaries required Homebrew's library
path before bundling, but the desktop job did not set it.

After fixing that loader path, PR workflow run 437 exposed a second issue:
the bundler assumed every `libSDL2-2.0.0.dylib` came from Homebrew
`sdl2-compat` and therefore required SDL3. The Intel build instead uses the
upstream SDL2 library with the same install name; it must not bundle SDL3.

## Changes

- Make `bundle-qemu.sh` add `$(brew --prefix)/lib` to `DYLD_LIBRARY_PATH` for
  its pre-bundle QEMU checks. If QEMU cannot start, print the loader error
  instead of reporting only a misleading missing-vmnet message.
- Add SDL3 to the bundle only when the resolved SDL2 library is in Homebrew's
  `sdl2-compat` Cellar; native SDL2 does not load it. Keep this rule in a
  small testable helper and cover both library variants.
- Remove the extra macOS `brew install dosfstools`. macOS SD tests use the
  system `/sbin/fsck_msdos`; the Linux/WASM job tests with `dosfstools`.
- Add GitHub Actions job and step time limits and network timeouts/retries to
  the Intel macOS dependency path.
- Add regression tests for Homebrew runtime path propagation and SDL2 variant
  detection.
- Correct the upstream audit: PR #7 and PR #9 are merged to `main`.

## Verification

- Local launcher tests: 6 passed; complete desktop Node suite: 95 passed,
  0 skipped.
- `sh -n eink-qemu/desktop/scripts/bundle-qemu.sh`,
  `bash -n .github/workflows/scripts/prerequisites-macos.sh`,
  `git diff --check`, and workflow YAML parsing passed.
- Full PR workflow run
  [50413008113](https://github.com/evoll/EInkXT-Emu/actions/runs/50413008113)
  passed. It covered WASM tests/package, all QEMU and CLI targets, and all
  desktop platform tests/packages.
- Intel macOS `xtensa-softmmu`, `riscv32-softmmu`, CLI, QEMU staging,
  desktop tests, `.dmg` build, and bundled CLI verification all passed.

## Remaining items

- PR #4 (`fix/sdmmc-register-compat`) remains a separate SDMMC register
  fidelity change; it does not address card detection/mounting and is not
  required for the Intel macOS packaging fix.
- GitHub release `0.9.6` remains a draft without a tag or assets. The
  connected GitHub actions available in this session support reading releases
  but do not expose publishing a release.