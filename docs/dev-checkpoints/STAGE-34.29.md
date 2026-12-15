# Stage 34.29 — Seed Stock X4 Classic LittleFS in the CLI

Date: 2026-12-15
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
- Push and pull-request workflows 265/266 for base commit `2e54a93` were still
  running with no failures observed at the last check. This follow-up's CI
  result is pending.
- No X4 Classic hardware test is claimed.

## Next step

Check the CI run triggered by this commit and confirm the new flash-composition
test and platform build matrix.
