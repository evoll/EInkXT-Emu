# inkMOD 1.1.11 X4 Pro emulator startup investigation

Input supplied by the user: `firmware-x4pro-v1.1.11(1).bin`, 4,428,576 bytes; SHA-256 `e8c005041aa78976ba0e63067132c861d7e3d7f1f85b015b4d3c132fb3910146`.

## Finding

The unmodified firmware reproduced a `LoadProhibited` panic in the previous packaged WASM QEMU build (`PC=0x4204548c`, `EXCVADDR=0x000060f0`, ELF hash prefix `c927d60b0`). The faulting instruction was the first pixel write to a null renderer framebuffer while inkMOD entered its `AfterUSBPower` sleep route.

The trigger was an emulator board-model error: X4 Pro uses active-high GPIO21 for charger status. The X4 Pro QEMU machine left GPIO21 floating. Reading the GPIO input register in the reproducing run returned `0xfffff8d3`; bit 21 was high, so the firmware interpreted the emulated board as charging from USB. The previous QEMU model did not drive that board input to its idle/not-charging level. The X4 Classic model already explicitly drives its corresponding GPIO21 input low.

This explains why the symptom was specific to emulation: the test run falsely reported charger status. The firmware remains unchanged; do not use the separately built firmware candidate or source patch as the fix.

## Emulator change and verification

`hw/xtensa/esp32s3.c` now drives X4 Pro GPIO21 low by default, matching its idle/not-charging state and the existing X4 Classic model. `eink-qemu/tests/test_x4pro_boot.py` adds a regression assertion that the X4 Pro charger-status bit is low on machine startup. The stock smoke helper now accepts either the region-selection screen or Home as the first ready screen, since an image with existing user state can validly boot straight to Home.

PR #12 (`fix/x4pro-charger-status-default`) was built by GitHub Actions. The native Xtensa build and the `test_x4pro_boot.py` test suite, including the new GPIO21 regression assertion, passed. The WASM build and its standard smoke tests also passed.

The exact unmodified user BIN was then composed for X4 Pro / UC8279-68 and run against the WASM emulator binary built from the PR commit. The first run reached Home but the older smoke helper timed out because it only accepted the first-run region screen; it showed no panic. After updating the helper to recognize Home, the rerun passed: `PASS screen region-or-home` and `PASS: Stock x4pro`. OCR showed `no open book`, `browse files`, `recent books`, `file transfer`, and `settings`; the QEMU log contained no `Guru Meditation` or `LoadProhibited`.

The test used the original input firmware image without source or binary changes. No physical-device test was needed to make this emulator fix, and no firmware repository was modified.
