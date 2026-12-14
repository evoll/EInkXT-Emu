# Stage 34.24 — Correct X4 Classic Up/Down GPIO wiring

Date: 2026-12-14

## Changes

- Corrected the X4 Classic physical key mapping to Up=GPIO7 and Down=GPIO0.
- Resolved the mismatch against the X4 Classic pinout recorded in
  `EINK-QEMU.md`.
- Updated the ESP32-S3 board wiring and key-model comments to match the board
  pinout documented in `EINK-QEMU.md`.
- Updated the existing qtest coverage so host key events and direct QOM key
  properties are checked against the corrected GPIO pins.

## Validation boundary

- The targeted test is `python3 -m unittest eink-qemu.tests.test_x4classic_boot`.
- The board-level qtest cases require a locally built
  `build/qemu-system-xtensa`; the source-only assertions check the wiring map
  without claiming a QEMU build or physical-device validation.
- No X4 Classic hardware test is claimed.

## Follow-up

- Build QEMU and run the X4 Classic test module, then verify Up and Down on the
  stock firmware against the physical device.
