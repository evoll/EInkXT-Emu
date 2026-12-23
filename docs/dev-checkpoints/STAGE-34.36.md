# Stage 34.36 — Licorice UC8279 scan correction and 0.9.6 preparation

Date: 2026-12-19
Repository: https://github.com/evoll/EInkXT-Emu
Branch: `main`
Previous checkpoint: Stage 34.35
Pull request: #9 — https://github.com/evoll/EInkXT-Emu/pull/9
Merge commit: `5c4f7a1de1d79b18fc1adb98d0b7e8c8f70a6e68`
Version metadata commit: `8c4c15073f76584b8ba17ced83970b191bc85788`

## Change

Licorice writes UC8279 PSR `3B 48` (UD=1, SHL=0). The emulator previously
applied the forward-scan 120-gate offset after reversing the gate scan, moving
the image. Reverse scan now maps visible rows from RAM 479 down to 0; forward
scan retains rows 120 through 599. The shared UC8279 model covers X4 Pro and
X4 Classic. A regression case records the Licorice PSR mapping.

The panel test helper was also corrected to select only the requested QMP
properties, excluding the final QMP quit response.

## Verification

- Replayed the provided factory Licorice X4 Pro and X4 Classic firmware images
  with their matching profiles, UC8279-68, and SLIRP networking. Both show the
  complete 480x800 first-run language screen after the fix; pre-fix captures
  show the displacement.
- Linux Xtensa test set: 120 tests, 105 passed and 15 skipped because optional
  C3 binaries, reference files, or ESP-IDF were unavailable.
- X4 Pro and X4 Classic display setup UI checks: 4 passed.
- `git diff --check`: passed.
- Main Actions run `50329256319`: all completed Linux, Windows, Intel macOS,
  WASM and Apple Silicon RISC-V jobs passed. Apple Silicon CLI and Xtensa jobs
  were cancelled; desktop packaging and release upload were skipped because
  the required matrix was incomplete. A retry also ended with those two jobs
  cancelled.

## Release 0.9.6

- Desktop package, Tauri, and Cargo lock metadata were bumped from 0.9.5 to
  0.9.6.
- A draft release with notes exists but has no built assets. Its tag must be
  published to start the tagged release workflow; publish the final release
  only after the workflow has produced and attached its artifacts.
- No physical XTEINK hardware was available for acceptance testing.
