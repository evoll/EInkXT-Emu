# inkMOD 1.1.11 X4 Pro startup investigation

Input supplied by user: firmware-x4pro-v1.1.11.bin, 4428576 bytes.
SHA256 e8c005041aa78976ba0e63067132c861d7e3d7f1f85b015b4d3c132fb3910146.

Composed with mkflash.py --machine x4pro and ran on packaged WASM 241 under Node, icount shift=0,sleep=on, writable FAT32 card. Reproduced Core 1 LoadProhibited at PC 0x4204548c, EXCVADDR 0x000060f0. Backtrace starts 0x42045489, 0x4204666d, 0x420467f1, 0x42046afb, 0x42046ddb, 0x42046ed5. ELF SHA prefix reported c927d60b0. Card CMD13 exchange completed before the crash. Guest reboots afterward.

Binary strings identify inkMOD 1.1.11 x4pro and reference alpzoloto-sudo/inkmod. The v1.1.11 tag has GfxRenderer::drawPixel using a framebuffer pointer; GfxRenderer::begin obtains it from HalDisplay. An initial live disassembly at the fault address showed a byte read and bit-update sequence consistent with pixel manipulation. Later live disassembly after reboots differed, so exact source attribution requires stable mapping or the matching ELF. A null/uninitialized graphics target is a hypothesis, not a confirmed root cause.

Next: inspect HalDisplay initialization and selected driver at v1.1.11; capture stable guest instruction trace around the first exception; compare display detection and allocation with working CrossPoint. Do not mask the guest exception. Keep user binary out of repository. Power investigation for Classic remains open.

## First-execution instruction trace

Captured translated instructions before the first panic using -d in_asm,guest_errors and -dfilter 0x42045440..0x420454c0. Unlike live disassembly after reboot, this records the executed block reliably.

At 0x42045473 the code loads the target pointer from A2+20, loads row stride at A2+28, multiplies the row, adds x/8, then reads the target byte at 0x4204548c. The non-strip branch and this sequence match GfxRenderer::drawPixel. The panic address is 0x60f0, consistent with a null target plus pixel offset. Capture the base load directly next to distinguish null allocation from later pointer corruption.

At tag v1.1.11 FreeInkDisplay::begin sets frameBuffer0=allocFrameBufferStorage(), then frameBuffer=frameBuffer0. Failure is tolerated during memset but later clear/draw routines dereference the pointer. allocFrameBufferStorage only attempts MALLOC_CAP_SPIRAM when FREEINK_FB_PSRAM is set, otherwise malloc(bufferSize). platformio.ini sets FREEINK_FB_PSRAM=1 for Classic, while x4pro-release has BOARD_HAS_PSRAM without that framebuffer flag. main calls display.begin then renderer.begin in order. Allocation failure remains a hypothesis until the returned pointer and heap state are captured.

## Direct pointer capture (native QEMU, X4 Pro)

Reran the supplied binary with `-machine x4pro` under the native QEMU build and an instruction/data watch plugin. At the first execution of `drawPixel`, the object pointer is `A2=0x3fca1664`; the 32-bit read at `A2+20` (`0x3fca1678`) returns zero. The following pixel-byte access faults at `0x4204548c` with `EXCVADDR=0x60f0`. This confirms that the renderer's framebuffer pointer is null at the first fault; the crash is not an unsupported instruction or a comparison against the Classic machine profile.

The write watch also saw zero stores to `0x3fca1678` before that first fault and no nonzero pointer value. This does not yet prove whether the allocation itself returned null or whether the renderer failed to receive/copy a valid pointer. The Pro-versus-Classic build-flag difference remains the leading source-level cause: Pro does not enable `FREEINK_FB_PSRAM`, while Classic does. The emulator machine already exposes the X4 Pro's configured 8 MiB PSRAM; do not change the Pro machine profile or suppress the guest fault to hide this firmware state.

## Attempt to verify the build-flag fix

Created a disposable PlatformIO control environment for v1.1.11 with only `FREEINK_FB_PSRAM=1` added to the Pro flags. The build has not reached compilation: PlatformIO's package manager fails certificate validation while fetching the pioarduino RISC-V tool package from GitHub. The PlatformIO core archive and framework packages are present locally, but the X4 Pro control ELF/BIN has not been produced. Treat the PSRAM-flag fix as unverified until a Pro control image boots without the null-framebuffer panic on `-machine x4pro`.


## Build-profile differential (v1.1.11)

User reports that the same inkMOD 1.1.11 Classic firmware boots correctly on the X4 Classic profile, while the Pro firmware crashes on X4 Pro. This is now the primary comparison: inkMOD Pro versus known-working Pro firmware on the same emulator profile; Classic is a control for inkMOD's target-specific build configuration, not the hardware profile used for reproducing the Pro crash.

Source inspection of tag v1.1.11 confirms a framebuffer allocation difference:

- `x4classic-release` explicitly defines `FREEINK_FB_PSRAM=1`.
- `x4pro-release` defines `BOARD_HAS_PSRAM` but does not define `FREEINK_FB_PSRAM`.
- `BoardConfig.h` defaults `FREEINK_FB_PSRAM` to `FREEINK_DEVICE_M5PAPER`; for this X4 Pro target that default is false.
- `FreeInkDisplay::allocFrameBufferStorage()` only attempts `heap_caps_malloc(..., MALLOC_CAP_SPIRAM)` when that macro is true; otherwise it falls back to ordinary `malloc()`.
- The first-fault trace records 800x480 geometry. At 1 bit per pixel the packed framebuffer is (800 / 8) * 480 = 48,000 bytes.

This makes an internal-RAM framebuffer allocation failure on the Pro build a concrete leading hypothesis. It is not yet a proven root cause: the existing trace identifies the first failing access in the renderer's pixel-write path and an address consistent with a bad target pointer, but does not yet show the returned allocation pointer or prove that `malloc(48000)` failed. If the allocation succeeds, investigate pointer lifetime/corruption and profile-specific display initialization next. Do not paper over this in QEMU by accepting null framebuffer access.

Next: obtain a diagnostic Pro ELF/BIN (or matching ELF/map) built from v1.1.11 with the allocation pointer and heap diagnostics around `display.begin()`. First test the control build with `FREEINK_FB_PSRAM=1` on `-machine x4pro`; if the pointer becomes non-null and the panic disappears, propose that build-flag correction in the inkMOD Pro configuration. If it remains null, inspect display initialization/renderer handoff and heap availability. Then continue the standard-stock X4 Pro boot matrix on the same machine profile.
