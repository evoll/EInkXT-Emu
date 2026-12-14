# Stage 34.26 — Stock SDMMC card status

Date: 2026-12-14

## Changes

- The ESP32-S3 DWC SDMMC model reports card detect as active low from the
  attached SD bus and reports write protection from the image's read-only
  state.
- The controller now stores and returns IDF configuration registers used by
  stock firmware read/modify/write sequences: timeout, UHS, IDMAC mode, card
  threshold, and eMMC DDR configuration. The IDMAC software-reset bit remains
  self-clearing; the timeout reset value matches the controller specification.
- Shake controls remain absent from the UI until the user directly requests
  them. X4 Classic Up/Down remain mapped to GPIO0/GPIO7.

## Motivation

The X4 Classic Stock Folder flow displayed `No Micro SD Card` before issuing a
command. The reference `kycube/x4pro-emu` model handles the DWC `CDETECT` and
`WRTPRT` registers from the SD bus, and stores configuration registers that
the ESP-IDF driver reads back. This stage ports that relevant SDMMC behavior
into this QEMU tree.

## Validation

- `QEMU_XTENSA=/tmp/eink-qemu-ci-xtensa/qemu/bin/qemu-system-xtensa LD_LIBRARY_PATH=local-libs/usr/lib/x86_64-linux-gnu python3 -m unittest eink-qemu.tests.test_x4classic_boot -v` — 9 tests passed on QEMU built from commit `1c763be`, including inserted-card detect, configuration-register readback, GPIO mapping, and shake-control absence.
- `node --test eink-qemu/wasm/web/flash-image.test.mjs` — 14 passed.
- `python3 -m unittest eink-qemu.tests.test_mkflash` — 18 passed; 2 optional reference-image tests skipped.
- The same full Stock X4 Classic flash image and SD image were booted in the rebuilt QEMU. The Folder flow still displayed `No SD Card`.
- At the sample point, GPIO1 was configured high and GPIO6 was configured low (the board's active-low SD power enable); `CDETECT` read `0` and `WRTPRT` read `0`.
- Ran the same Folder interaction with `dwc_sdmmc.trace=true`. No `DWC_SDMMC: CMD...` entries appeared, and sampled `CTRL`, `CMD`, `RINTSTS`, `STATUS`, and `BYTCNT` were zero after the interaction. The UI rejection happens before any observed DWC command; the evidence does not yet identify which firmware-side precheck rejects the card.

## Follow-up

- Trace the Stock firmware's GPIO reads and SD host/slot initialization against
  the reference emulator before changing command/response behavior or adding
  power gating.
- Use the exact same flash and SD images for the next comparison.
- Preserve the standard firmware path as the compatibility target. Keep the
  shake controls absent until directly requested.
