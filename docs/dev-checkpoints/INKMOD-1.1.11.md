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
