# Upstream firmware compatibility audit — 2026-12-17

Compared with `serialx/eink-qemu` main at
[`7697d47e55934203eecb94e2ceab2d8d84116d03`](https://github.com/serialx/eink-qemu/commit/7697d47e55934203eecb94e2ceab2d8d84116d03).
The compatibility changes and tests were merged through `evoll/eink-qemu` PR #7
([`feature/x4classic-stock-otadata-seed-stage34-25`](https://github.com/evoll/EInkXT-Emu/pull/7)).
The Git histories diverge after `08ab82fc6a74e6dbde3aac9cd118f7191b543261`;
GitHub reports 31 commits on upstream's side. That count is not a count of
missing features: the fork already contains the functional changes below, in
several cases with the same source and regression-test files.

## Compatibility work already present in the fork

| Upstream change | Firmware-facing behavior | Evidence in the fork |
| --- | --- | --- |
| `167adfb726` Marigold/C3 boot and Back key | C3 interrupt status/priority, SPI2 GDMA readiness and completion, battery-gauge I2C ACK, and calibrated Back-key ADC input. | C3 GDMA, interrupt-matrix, key, and I2C-NACK regression tests; corresponding upstream implementation/test files match the fork. |
| `902f753b7f` ESP32-S3 CPU-only resets after OTA switch | Resets only the requested core and preserves shared peripherals; retains full-reset and `-no-reboot` behavior. | `test_esp32s3_reset.py` matches upstream; the fork's S3 reset handler has the local CPU-reset path. |
| `bc98329f4d` fixed-rate idle timer deadlines | A delayed host wake does not skip an earlier guest timer/watchdog deadline. | `accel/tcg/icount-common.c` and the timer-wakeup regression test match upstream. |
| `578c46aee8` exact scripted input timing | CLI key/touch holds use guest time and pause-at-deadline behavior. | Guest-clock, input, script implementation and regression test match upstream. |
| `b6d571c775` TLSF heap-pool discovery | Validates allocator metadata before walking the heap, avoiding false pool starts and corrupted snapshots. | `heap.rs` matches upstream; heap regression suite is in the fork. |
| `85aa1b3665` Wi-Fi receive backpressure | Resumes queued bridged frames after receive bursts and avoids dropping packets when the queue is full. | AP receive implementation matches upstream and Wi-Fi DMA/burst tests are present. |
| `133cc53021` CLI build-directory firmware selection | Keeps the prepared flash image selected so Stop/Start can boot build-directory inputs again. | The fork's desktop launch path includes the automation firmware selection. |
| `6392251878` Windows Wi-Fi frame layout | Keeps packed 802.11 frame offsets correct under MinGW's bitfield layout. | Windows Xtensa and C3 targets build in CI; Wi-Fi packet tests cover the frame handling. |

Screen rotation, exact scripted-input controls, package version metadata, and
managed bridge lifecycle improvements are also present in the desktop fork.
They are application/platform features rather than additional guest hardware
models.

## Compatibility changes ported for this PR

| Upstream work | Compatibility effect | Regression coverage |
| --- | --- | --- |
| `290d89d0651b` Wi-Fi RX DMA | Honors RX enable, descriptor ownership/status, linked-list resume, and descriptor termination. | `test_wifi_dma.py`; Xtensa and C3 jobs. |
| `65f0b7d478da`, `c45b9299d6f8` C3 X4 panel selection | Supports SSD1677, UC8179, or UC8279-68 on C3 X4, including launcher selection. | `test_panel_launchers.py`, `test_x4_boot.py`; C3 protocol probes. |
| `c9acb9ba1900`, `8801ffef9229` UC8253 Data Stop | Models BUSY after cropped old-plane writes and overlapping refreshes during the stop interval. | `test_panel_counters.py`; Linux QEMU jobs. |
| `b1c555c769546c39b21aadba84565998347f60e6`, `77357babd717a1f824ff16a63b21639a406ba7fb` timer divider and tick accounting | Models DIVIDER 0/1 rates, preserves slow fractional ticks, schedules non-integral periods, and retains counter state on DIVCNT_RST. | `test_gpio_reset.py`, `test_esp32s3_timg.py`; Xtensa and C3 jobs. |
| `36be16a12ca1001787f699a0d3754637f17f8d33` C3 peripheral reset pulses | Routes SYSTEM reset edges to supported timer, UART, USB JTAG, TWAI, SAR ADC, and system timer models. | `test_c3_perip_reset.py`; C3 job. |
| `77e56517a7886681186cc61bf936f3881ca05876`, `7bdfd4220377706a4981c954c577bf60f07cf0d0` S3 interrupt matrix | Implements INTR_STATUS_0..3, correct narrow reads, ignores reserved narrow writes, clears stale source levels on reset. | `test_esp32s3_timg.py`; Xtensa job. |
| `9b68994f0044dc89f46ffbcb082d50b679bc7c14` S3 CPENABLE reset | Starts the Xtensa CPU with coprocessors enabled, matching ESP32-S3 reset state. | Xtensa boot/timer regression job. |

The PR also fixes an independently discovered SSD1677 decrementing-X/window-edge
bug: RAM bit order and byte-cursor advancement now match the panel protocol.
`test_x4_boot.X4Panel.test_ssd1677_pixels_and_busy_polarity` exercises it.

The X4 Classic factory path additionally has profile-specific flash composition:
stock-only OTA selection and LittleFS seed, SPI3 SD attachment for the
recognized stock image, and SDMMC retained for other firmware. The full 16 MiB
dump path preserves supplied flash contents.

## Firmware matrix

Checkpoint [Stage 34.31](STAGE-34.31.md) records unmodified firmware results
across every profile at emulator commit
`d8b5c02dd7c805db19432d17766e713a687b32f1`:

- CrossPoint Reader 2.1.0 reached Home on X3, X4, X4 Classic, X4 Pro, and BOOX
  Picco.
- Factory English XTEINK firmware reached first-run Home on X3, X4,
  X4 Classic, and X4 Pro. X4 Classic also listed and opened a sample TXT file.
- Picco has no XTEINK factory image; its profile was checked with CrossPoint
  Picco.

These tests use firmware inside the emulator; no physical device is required.
The exact private firmware binaries remain outside the repository. A CrossPoint
2.1.0 development build has now reached Home on all five profiles on the latest
PR QEMU artifact; the detailed hashes and panel results are in
[Stage 34.31](STAGE-34.31.md). This does not refresh the factory XTEINK
first-run/reader matrix, which remains anchored to emulator commit
`d8b5c02dd7c805db19432d17766e713a687b32f1`. The user-supplied inkMOD 1.1.11
Pro binary has a separate guest-side null-framebuffer fault documented in
[INKMOD-1.1.11.md](INKMOD-1.1.11.md).

## Upstream items still deferred

| Upstream work | Status |
| --- | --- |
| `68fcb6568a5329687718223f138f623ba01012a6` heaptrace completion receipt, digest, durable finalization, exclusive output creation | Deferred diagnostic-file integrity work; it does not change guest-visible hardware behavior. |
| `6dadc612c767`, `8407f89e91c6c99dd840a6a9a446a148db17cc0f` e-ink wire-trace plugin and panel-trace handling during CPU-only reset | Deferred tracing/diagnostic tooling; the panel's guest-visible emulation is unchanged by these commits. |
| `c32524163613755a2bd076b2fd6b40cc42a6b5c1` lighter CI and Intel macOS removal | Not adopted; this is a build-resource policy, and the fork retains Intel macOS coverage. |
| Upstream release metadata/version 0.10.0 | Not copied; the fork keeps its own release versioning. |

## Verification status

At software commit `b3c07074e8b5db1a99e59ae976657dbafc7259a1`, Actions run
[`50141392763`](https://github.com/evoll/EInkXT-Emu/actions/runs/50141392763)
passed WASM, both Linux architectures for Xtensa and C3, Windows MinGW builds,
and the Windows/Linux CLI jobs. Several macOS build jobs were cancelled when a
newer documentation-only commit superseded the run. The current branch CI must
finish before recording the cross-platform matrix as fully green.

## Status update — 2026-12-19

- PR #7 was merged on 2026-12-18; its changes are in `main`.
- PR #9, correcting the UC8279 reverse-scan offset used by Licorice's `PSR 3B 48`,
  was also merged on 2026-12-18. Stage 34.36 records the supplied X4 Pro and
  X4 Classic firmware replay results.
- The Intel macOS prerequisite fix is in `main`. Actions run 435 showed the
  Intel dependency setup completed, then desktop packaging failed because the
  separate packaging job ran QEMU before resolving SDL2 from Homebrew's
  `@rpath` (`DYLD_LIBRARY_PATH` was absent). The macOS bundler now supplies
  Homebrew's library directory for its pre-bundle checks and reports loader
  errors directly. PR run 437 then exposed the overly broad SDL3 bundling rule;
  the bundler now distinguishes native SDL2 from Homebrew `sdl2-compat`, with
  a no-skip regression for each variant. The network/job timeouts and updated
  bundler remain pending CI verification.
