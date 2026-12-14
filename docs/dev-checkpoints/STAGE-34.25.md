# Stage 34.25 — Seed Stock X4 Classic boot selection

Date: 2026-12-14

## Changes

- Newly composed Stock X4 Classic app images now include a valid `otadata`
  record selecting `app0` in the desktop app, browser and `mkflash.py` CLI.
- The behavior is limited to the existing Stock X4 Classic detector
  (`esp_vfs_littlefs_register`) and does not change the generic OTA path or
  other X4 Classic application images.
- The composition status identifies the Stock OTA selection seed.
- `mkflash.py` only enables the seed when `--machine x4classic` is selected and
  the Stock LittleFS registration string is present. Generic X4 Classic CLI
  images still leave `otadata` erased.

## Controlled boot comparison

- The unseeded fresh image has SHA-256
  `c616427d4b0d03aba0e5a181afada29d8de4bd257856457fabb943a9c84ea4a9`.
  Its `otadata` partition is erased (`0xff`); fresh QEMU starts reproduced
  `__esp_system_init_fn_init_flash` assertion, Core Dump CRC errors and reboot.
- The paired image has SHA-256
  `55d6f799d7c6cecfd73db075741727b7bc69ac787210850cffa5b576551ee8b0`.
  It differs only in the 12 OTA-record bytes within `otadata`; fresh starts
  reached the stock language-selection UI without that assertion or core-dump
  error.
- The tested QEMU build was `g8fafc4aa`; both runs used the same X4 Classic
  model, app, NVS, partition table, factory LittleFS seed, SD image and
  `-icount shift=0,sleep=on` setting.
- This confirms the OTA-record change prevents the observed first-boot failure
  in this emulator run. It does not establish Stock SD-card detection: the
  subsequent Folder interaction displayed `No Micro SD Card` and still issued
  no DWC SDMMC commands. The controller therefore has not yet reached the
  command/response path in this test. QMP shows the same SD image attached as
  `child[0]` on `/machine/soc/sdmmc/sd-bus`; a fresh CrossPoint control with
  that attachment submitted 72 DWC commands, beginning with CMD52/CMD0/CMD8.
  The Stock divergence is before its first command submission, not an absent
  QEMU SD-card device or a demonstrated response mismatch.

## Validation

- `QEMU_XTENSA=test-build/qemu/bin/qemu-system-xtensa LD_LIBRARY_PATH=local-libs/usr/lib/x86_64-linux-gnu python3 -m unittest eink-qemu.tests.test_x4classic_boot` — 8 tests passed.
- `python3 -m unittest eink-qemu.tests.test_mkflash` — 18 tests passed, 2 optional reference-image tests skipped.
- The paired boot experiment was repeated from fresh copies of each image:
  unseeded asserted; seeded did not.
- The X4 Classic Up/Down GPIO mapping remains Up=GPIO0, Down=GPIO7.

## Follow-up

- Find why the Stock Folder flow reports no card before issuing any DWC SDMMC
  command. Inspect the firmware's card-presence check and host/slot setup
  before changing command/response handling.
- Once Stock submits commands, compare them with CrossPoint under the same SD
  image and emulator build.
- Keep flash-command warnings separate from the observed OTA-data correlation;
  this change does not add unsupported SPI flash opcodes.
