# Stage 34.29 — Seed Stock X4 Classic LittleFS in the CLI

Date: 2026-12-15 (CI and firmware follow-up: 2026-12-17)
Repository: https://github.com/evoll/EInkXT-Emu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Base commit: `2e54a93067d6fc4b111a3d468702e390f14a0fb7`

## Changes

- `mkflash.py` copies the bundled Stock X4 Classic LittleFS seed into the
  expected `0xFD0000` / `0x14000` partition, alongside its initial OTA
  selection seed.
- The seed applies only when `--machine x4classic` and the stock LittleFS
  registration string are both detected. A custom table without the required
  partition is rejected.
- Updated the CLI composition regression case, usage documentation and
  composer docstring.
- The regression case checks the SPIFFS-subtype table variant and rejects a
  custom stock table missing the required filesystem partition.
- Added `test_mkflash` to the Linux Xtensa CI test step.

## Validation

- Local targeted run: `python3 -m unittest eink-qemu.tests.test_x4classic_boot
  eink-qemu.tests.test_mkflash -v` passed 22 tests; 6 skipped because the QEMU
  binary, ESP-IDF, or optional reference firmware was unavailable.
- Linux Xtensa CI job on the current source passed QEMU build, smoke test, and
  the X4 Classic board/flash-composition test. Its log reports 29 tests, 2
  optional skips. Linux CLI also passed.
- The supplied `x4c-stock-en.bin` (6,420,128 bytes, SHA-256
  `607a6ea1943fd40b8204e1df5aeafeaaeb7011292697ef745fc6557ba6227f06`) was
  composed locally with `mkflash.py --machine x4classic --panel uc8279-68` into
  a 16 MiB flash image. The composed image SHA-256 is
  `55d6f799d7c6cecfd73db075741727b7bc69ac787210850cffa5b576551ee8b0`.
- A local emulator launch was not completed: the available extracted QEMU
  binary cannot start in this environment because `libslirp.so.0` is absent.
  The current CI test uses the freshly built QEMU and passes board/flash tests,
  but it does not boot this supplied Stock firmware image.

## Next step

Run the composed Stock X4 Classic firmware in a QEMU build with its runtime
libraries available. Verify the language/first-use path reaches Home without a
manual reset, then verify the SD card is listed and a test book can be opened.
Use the physical device only if a missing behavior needs a new reference trace;
it is not a prerequisite for validating the emulator.
