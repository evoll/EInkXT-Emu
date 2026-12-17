# Stage 34.30 — Run Stock X4 Classic in the WASM headless launcher

Date: 2026-12-17
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Base commit: `cacdafee74a043225bf5939d9156580e02cc63a0`

## Changes

- `wasm/run-node.sh` now accepts `X4MACHINE=x4classic`, routes it to the ESP32-S3 WASM core with the X4 Classic's zero icount shift, and applies `X4PANEL` to X4 Classic as well as X4 Pro.
- Added launcher regression coverage for X4 Classic native and WASM Node argument routing.
- Documented the headless X4 Classic launch.

## Validation

- `python3 -m unittest eink-qemu.tests.test_panel_launchers -v` passed.
- `bash -n eink-qemu/wasm/run-node.sh` and `git diff --check` passed.
- Composed the supplied `x4c-stock-en.bin` (6,420,128 bytes, SHA-256 `607a6ea1943fd40b8204e1df5aeafeaaeb7011292697ef745fc6557ba6227f06`) into a 16 MiB X4 Classic image using `mkflash.py --machine x4classic --panel uc8279-68`; composed image SHA-256: `55d6f799d7c6cecfd73db075741727b7bc69ac787210850cffa5b576551ee8b0`.
- Ran that image in the WASM build from CI artifact `eink-qemu-wasm` (run 273, source commit `g799e0ee3`) through the updated headless launcher. The Stock firmware displayed language selection, reached First Use, then Home after the normal Back input, without a manual reset. Folder showed the attached 62.0 MB FAT32 card and reported no files.
- This validates firmware execution, first-use navigation, Home rendering and SD detection in the emulator. It does not yet validate opening a book from the card; the test card was blank. Physical-device testing was not needed.

## Next step

Add a repeatable X4 Classic Stock firmware smoke scenario that drives the language/First Use path, checks Home and verifies a test file on SD; keep firmware as a local test input rather than committing it to the public repository.
