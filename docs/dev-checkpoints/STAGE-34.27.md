# Stage 34.27 — Preserve X4 Classic factory flash dumps

Date: 2026-12-14

## Changes

- Full X4 Classic dumps now pass through unchanged, including the original
  bootloader, partition table, OTA selection, NVS and LittleFS payload.
- Merged images preserve their supplied bytes and receive only erased `0xff`
  padding to the 16 MiB flash size.
- Removed the subtype rewrite from CLI, web and desktop import paths. The
  factory table marks the `spiffs` partition as SPIFFS subtype `0x82`; the
  stock app mounts it by label and the reference emulator runs its full dump as
  captured from the reader.
- Updated current documentation and added CLI and browser regression coverage.

## Validation

- `node --test eink-qemu/wasm/web/flash-image.test.mjs`
- `python3 -m unittest eink-qemu.tests.test_mkflash`
- Full desktop/browser validation and the stock firmware's actual LittleFS
  mount remain pending CI and a rebuilt emulator run.

## Follow-up

- Confirm CI compiles all targets after the import-path change.
- Re-run the exact X4 Classic dump and verify OTA state, NVS, filesystem and
  Stock SD-card detection all survive intact.
