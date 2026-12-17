# Stage 34.29 — Seed Stock X4 Classic LittleFS in the CLI

Date: 2026-12-15 (CI follow-up: 2026-12-17)
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Base commit: `2e54a93067d6fc4b111a3d468702e390f14a0fb7`

## Changes

- `mkflash.py` now copies the bundled Stock X4 Classic LittleFS seed into the
  expected `0xFD0000` / `0x14000` partition, alongside its existing initial
  OTA selection seed.
- The seed applies only when `--machine x4classic` and the stock LittleFS
  registration string are both detected. A custom table without the required
  partition is rejected.
- Updated the CLI regression case, usage documentation and composer docstring.
- The regression case also checks the SPIFFS-subtype table variant and that a
  custom stock table missing the required filesystem partition fails clearly.
- Added `test_mkflash` to the Linux Xtensa CI test step; the Python composer
  tests were not previously part of the workflow.

## Validation and limits

- `git diff --check` and Python syntax parsing passed for the implementation
  and updated test module.
- Local targeted run: `python3 -m unittest eink-qemu.tests.test_x4classic_boot
  eink-qemu.tests.test_mkflash -v` passed 22 tests; 6 were skipped because the
  QEMU binary, ESP-IDF, or optional reference firmware was unavailable.
- Push workflow run [271](https://github.com/evoll/eink-qemu/actions/runs/49512989162)
  completed with an overall `failure` conclusion because some matrix jobs were
  cancelled. The Linux Xtensa job passed, including “Test X4 Classic board and
  flash composition”; the x86_64 Linux CLI job passed. The cancelled macOS ARM
  CLI and selected macOS build jobs mean the full matrix is not confirmed.
- No X4 Classic hardware test is claimed.

## Next step

Repeat the cancelled CI jobs if the full platform matrix must be confirmed,
then test the composed Stock X4 Classic image on hardware. The current evidence
confirms flash composition in CI, not a successful physical boot to the home
screen.
