# Stage 34.32 — Clear flash WEL after program and erase

Date: 2026-12-18
Repository: https://github.com/evoll/EInkXT-Emu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Base: `6e8f7d388a18d4cd53e9d045b4f4214b03e6f232`

## Latest factory firmware reproduction

Ran `eink-qemu/wasm/stock-latest-smoke.sh` against the current factory images
and the WASM artifact from Actions run `50196659537`. The X3 (`V6.5.5`), X4
(`V6.5.5`) and X4 Classic (`V7.2.5`) reached Home. X4 Pro (`V7.6.8`, app
SHA-256 `f68533a8c55c55144303605e6497a0178215d477ec2642375814e00612afe087`)
reproduced `assert failed: __esp_system_init_fn_init_flash` at
`esp_flash_spi_init.c:665` during QIO initialization, before SDMMC setup.

Enabled QEMU's `m25p80_command_decoded`, `m25p80_transfer`, and
`m25p80_read_data` trace events for a second run. After the bootloader's
erase/program of OTA metadata, the application read status `0x02` (WEL still
set), wrote `0x42` to set the ISSI QE bit, then read back `0x40` and asserted.
The M25P80 model cleared WEL for status-register writes, but not after sector
erase or page program. The stale WEL bit therefore contaminated the status
value that ESP-IDF preserved while enabling QIO. The unsupported `0x5a` and
`0x7a` warnings are not needed to explain this failure.

## Changes

- Clear WEL after a successful flash erase.
- Clear WEL when an accepted page-program transaction ends at CS deassertion.
- Add an X4 Pro qtest regression covering WREN, sector erase, page program,
  status reads and the subsequent ISSI QE write.

## Validation

- `python3 -m py_compile eink-qemu/tests/test_x4pro_boot.py` — passed.
- `git diff --check` — passed.
- The native qtest and a rebuilt-WASM rerun are pending CI; the local workspace
  does not contain a native QEMU build or an Emscripten toolchain.

## Next

- Confirm `test_flash_write_enable_latch_clears_after_program_and_erase` in
  the Linux Xtensa CI build.
- Rebuild the WASM artifact, rerun the latest X4 Pro factory app, and verify
  first-run screens and subsequent SDMMC initialization.
