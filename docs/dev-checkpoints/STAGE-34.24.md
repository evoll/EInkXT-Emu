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

## Stock/CrossPoint SDMMC check

- CrossPoint 2.0.0 on the same X4 Classic model and SD image issued CMD52,
  CMD0, CMD8, CMD5, CMD55, CMD41, then continued through card identification
  and CMD17 sector reads.
- A freshly composed Stock image (SHA-256
  `c616427d4b0d03aba0e5a181afada29d8de4bd257856457fabb943a9c84ea4a9`)
  asserted in `__esp_system_init_fn_init_flash` at 659 ms, then logged a
  Core Dump CRC mismatch and rebooted. Its trace contained no DWC SDMMC
  commands, so it did not reach card initialization in this run.
- The run also logged unsupported M25P80 commands `0x5a` and `0x7a`; this is
  recorded as a correlation only, not as the proven cause of the assertion.
- A separate M25P80 trace of the same freshly composed image shows the order
  `0xab`, `0x9f`, `0x5a`, `0x7a`, followed by status reads and later `0xeb`
  quad reads. The emulator selects its `is25lp128` flash model for a 16 MiB
  drive. The ISSI datasheet defines `0x5a` as Read SFDP (with SFDP support
  dependent on order option) and `0x7a` as Program/Erase Resume. This makes
  flash command coverage worth investigating, but does not establish that
  either unsupported-command warning caused the startup assertion.
- The CrossPoint control emitted the same `0x5a` and `0x7a` warnings, then
  continued with `0xbb` reads and the SDMMC initialization/read sequence.
  Those warnings alone therefore do not explain the Stock failure.

## Follow-up

- Investigate the Stock first-boot flash assertion separately from SDMMC.
- Avoid changing generic SPI flash emulation from the `0x5a`/`0x7a` warnings
  alone; the CrossPoint control produces the same warnings and continues.
- Resume paired SDMMC trace comparison once Stock reaches the SD-backed UI;
  do not change DWC SDMMC response behavior without a first divergent command.

## Reference

- [ISSI IS25LP128 datasheet, Read SFDP and Program/Erase Resume](https://www.issi.com/WW/pdf/IS25LP128.pdf)
