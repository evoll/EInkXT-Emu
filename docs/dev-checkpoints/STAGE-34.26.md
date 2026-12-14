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
into this QEMU tree; it does not yet prove that the Stock flow now mounts the
card.

## Validation

- Added a qtest case for inserted-card detect, writable-card status, and
  configuration-register readback.
- The behavioral qtest and full X4 Classic boot run require a QEMU binary
  rebuilt from this source. They are pending in this checkpoint.

## Follow-up

- Rebuild QEMU and run the SDMMC qtest plus the X4 Classic board tests.
- Repeat the Stock Folder interaction with the same SD image and check for
  first DWC command submission and a mounted-card message.
- If firmware still reports no card, trace its GPIO and SDMMC register reads
  before changing command/response behavior.
