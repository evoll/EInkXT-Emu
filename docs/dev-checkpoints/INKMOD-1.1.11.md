# inkMOD 1.1.11 X4 Pro emulator startup investigation

Input supplied by the user: `firmware-x4pro-v1.1.11(1).bin`, 4,428,576 bytes; SHA-256 `e8c005041aa78976ba0e63067132c861d7e3d7f1f85b015b4d3c132fb3910146`.

## Finding

The unmodified firmware reproduces a `LoadProhibited` panic in the previous packaged WASM QEMU build (`PC=0x4204548c`, `EXCVADDR=0x000060f0`, ELF hash prefix `c927d60b0`). The faulting instruction is the first pixel write to a null renderer framebuffer while inkMOD enters its `AfterUSBPower` sleep route.

The trigger is an emulator board-model error: X4 Pro uses active-high GPIO21 for charger status. The X4 Pro QEMU machine left GPIO21 floating. Reading the GPIO input register in the reproducing run returned `0xfffff8d3`; bit 21 was high, so the firmware interpreted the emulated board as charging from USB. The previous QEMU model did not drive that board input to its idle/not-charging level. The X4 Classic model already explicitly drives its corresponding GPIO21 input low.

This explains why the symptom was specific to emulation: the test run falsely reported charger status. The firmware remains unchanged; do not use the separately built firmware candidate or source patch as the fix.

## Emulator change

`hw/xtensa/esp32s3.c` now drives X4 Pro GPIO21 low by default, matching the idle/not-charging hardware state and the existing X4 Classic model. `eink-qemu/tests/test_x4pro_boot.py` adds a regression check that the X4 Pro charger-status bit is low on machine startup.

The existing binary was reproduced before applying the model correction. The current environment does not contain a usable native QEMU build (`build/qemu-system-xtensa` is a broken symlink) or Emscripten compiler, so the modified machine could not yet be rebuilt and run against the original BIN here. The prior smoke run of the separately patched firmware is not evidence that the emulator correction works. Validate the original BIN after a fresh QEMU build/CI run; expected outcome is that the input no longer falsely selects `AfterUSBPower` and boots through its ordinary Pro startup route.
