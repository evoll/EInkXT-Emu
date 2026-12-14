# Stage 34.24 — Restore the verified X4 Classic key mapping

Date: 2026-12-14

## Changes

- Kept X4 Classic Up on GPIO0 and Down on GPIO7, matching the previously
  verified mapping in the emulator source and key tests.
- Updated the hardware profile text so it no longer describes the reversed
  pin assignment.
- Closed PR #5 without merging its proposed GPIO swap.

## Validation

- `python3 -m unittest eink-qemu.tests.test_x4classic_boot` — 7 tests passed
  against the unchanged `main` source.
- This verifies the QEMU model and input mapping; no new physical-device test
  was performed for this checkpoint.

## Follow-up

- Continue the paired Stock/CrossPoint SDMMC trace investigation after the
  Stock firmware reaches its initialized UI and accesses the SD-backed folder.
