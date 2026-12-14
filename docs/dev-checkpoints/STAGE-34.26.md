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

- `QEMU_XTENSA=/tmp/qemu-trace-mask-linux/root/qemu/bin/qemu-system-xtensa LD_LIBRARY_PATH=local-libs/usr/lib/x86_64-linux-gnu python3 -m unittest eink-qemu.tests.test_x4classic_boot -v` — 9 tests passed on QEMU built from commit `da22850`, including inserted-card detect, configuration-register readback, GPIO mapping, and shake-control absence.
- `node --test eink-qemu/wasm/web/flash-image.test.mjs` — 14 passed.
- `python3 -m unittest eink-qemu.tests.test_mkflash` — 18 passed; 2 optional reference-image tests skipped.
- The exact Stock X4 Classic flash and the same writable 2.1 GB SD image were booted with the rebuilt QEMU. After the first language confirmation the panel stalled; a machine reset completed startup. Navigating to Folder then displayed `No Micro SD Card`.
- Read before and after the Folder selection: DWC `CDETECT=0`, `WRTPRT=0`; QMP `query-block` reported the SD image inserted and writable. The optional `gpio-trace-mask=0x42` trace showed the Stock GPIO6 low/high/low power sequence at startup and again on the Folder attempt; this option is disabled by default.
- The optional DWC register trace confirms that Stock reads `CDETECT` and `WRTPRT` on the Folder attempt and receives `0` for both (inserted and writable). It emits no `DWC_SDMMC: CMD...` entries. The reference CrossPoint control used the same X4 Classic machine and SD image, logged `SDMMC card mounted`, and produced 72 DWC command/response lines. Both firmwares use the GPIO6 power cycle; the divergence is after the expected status reads but before the first SD command. The exact Stock-side decision remains unidentified.

## Follow-up

- Instrument the Stock firmware's SD-card presence decision and identify the
  exact precheck that rejects the card before the first SDMMC command. Keep
  command/response behavior and power gating unchanged until that divergence is
  understood.
- Use the exact same flash and SD images for the next comparison.
- Preserve the standard firmware path as the compatibility target. Keep the
  shake controls absent until directly requested.
