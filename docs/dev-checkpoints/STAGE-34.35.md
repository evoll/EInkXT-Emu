# Stage 34.35 — Licorice UC8279 scan correction

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `main`
Previous checkpoint: Stage 34.34
Pull request: #9 — https://github.com/evoll/eink-qemu/pull/9
Merge commit: `5c4f7a1de1d79b18fc1adb98d0b7e8c8f70a6e68`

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
- GitHub Actions passed Linux x86_64/ARM64, Windows, macOS Intel builds, CLI,
  WASM and the other completed matrix jobs. Apple Silicon QEMU matrix jobs
  were cancelled by Actions; they did not report code failures and remain
  unverified in this run.

Firmware binaries and generated screenshots remain outside the repository.

## Version

Desktop package metadata is aligned at `0.9.6` for the post-merge release.

## Follow-up

- Retry the cancelled Apple Silicon QEMU matrix jobs before treating the full
  platform matrix as green.
- Keep this fix scoped to reverse UC8279 scan mapping; CrossPoint forward scan
  remains unchanged.
