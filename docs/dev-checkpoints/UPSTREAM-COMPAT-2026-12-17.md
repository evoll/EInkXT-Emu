# Upstream firmware compatibility audit — 2026-12-17

Compared with `serialx/eink-qemu` main at
[`7697d47e55934203eecb94e2ceab2d8d84116d03`](https://github.com/serialx/eink-qemu/commit/7697d47e55934203eecb94e2ceab2d8d84116d03).
Implementation is on `evoll/eink-qemu` PR #7,
[`feature/x4classic-stock-otadata-seed-stage34-25`](https://github.com/evoll/eink-qemu/pull/7).

## Firmware behavior changes ported in this PR

| Upstream work | Compatibility effect | Ported changes and regression coverage |
| --- | --- | --- |
| `290d89d0651b` Wi-Fi RX DMA | Honors RX enable, descriptor ownership/status, linked-list resume, and descriptor termination so firmware DMA can receive packets. | `test_wifi_dma.py`; Xtensa and C3 CI jobs. |
| `65f0b7d478da`, `c45b9299d6f8` C3 X4 panel selection | Lets the C3 X4 profile select SSD1677, UC8179, or UC8279-68, with launcher/timing parity. | `test_panel_launchers.py`, `test_x4_boot.py`; C3 panel protocol probes. |
| `c9acb9ba1900`, `8801ffef9229` UC8253 Data Stop | Models BUSY after cropped old-plane writes and keeps overlapping refreshes consistent. | `test_panel_counters.py`; both Linux QEMU build jobs. |
| `b1c555c769546c39b21aadba84565998347f60e6`, `77357babd717a1f824ff16a63b21639a406ba7fb` timer divider and tick accounting | Models DIVIDER 0/1 rates, preserves fractional slow ticks, schedules non-integral periods safely, and retains counter state on DIVCNT_RST. | `test_gpio_reset.py`, `test_esp32s3_timg.py`; Xtensa and C3 jobs. |
| `36be16a12ca1001787f699a0d3754637f17f8d33` C3 peripheral reset pulses | Resets supported timer, UART, USB JTAG, TWAI, SAR ADC, and system timer peripherals when firmware pulses SYSTEM reset bits. | `test_c3_perip_reset.py`; C3 job. |
| `77e56517a7886681186cc61bf936f3881ca05876`, `7bdfd4220377706a4981c954c577bf60f07cf0d0` S3 interrupt matrix | Supplies INTR_STATUS_0..3, correct byte/halfword reads, ignores reserved narrow writes, and clears stale source levels on reset. | `test_esp32s3_timg.py`; Xtensa job. |
| `9b68994f0044dc89f46ffbcb082d50b679bc7c14` S3 CPENABLE reset | Starts the Xtensa CPU with coprocessors enabled, matching ESP32-S3 reset state used by esp-hal interrupt handling. | Covered by Xtensa boot/timer regression job. |

The branch also carries earlier upstream-compatible changes for the stock X4 Classic startup/flash layout, X4 panel models, and the ESP32-S3 peripherals used by the tested stock and CrossPoint images.

## Compatibility matrix already recorded

Checkpoint [Stage 34.31](STAGE-34.31.md) records unmodified firmware results on every emulator profile:

- CrossPoint Reader 2.1.0 reached Home on X3, X4, X4 Classic, X4 Pro, and BOOX Picco.
- Factory English firmware reached its first-run Home flow on X3, X4, X4 Classic, and X4 Pro. X4 Classic additionally listed and opened a sample TXT file.
- Picco has no XTEINK factory image; its profile was checked with the matching CrossPoint Picco application.

That checkpoint used emulator commit `d8b5c02dd7c805db19432d17766e713a687b32f1`. Re-run the full private-firmware matrix on the new PR artifact after the current regression CI completes; the firmware binaries remain outside the repository.

## Upstream work still not ported

| Upstream work | Status and reason |
| --- | --- |
| `68fcb6568a5329687718223f138f623ba01012a6` heaptrace completion receipt, digest, durable finalization and exclusive output creation | Deferred. Improves trace-file integrity and crash diagnosis, but does not change guest hardware behavior or firmware compatibility. |
| `6dadc612c767`, `8407f89e91c6c99dd840a6a9a446a148db17cc0f` E-ink wire trace plugin and CPU-only reset handling | Deferred. Adds protocol tracing and diagnostic tests; it does not change the panel model's guest-visible behavior. |
| `c32524163613755a2bd076b2fd6b40cc42a6b5c1` lighter CI and Intel macOS removal | Not ported. CI policy and supported build coverage are project decisions, not firmware emulation changes. |
| Upstream release metadata/version 0.10.0 | Not copied; fork versioning and release schedule are maintained independently. |

## Verification status

The feature regression run is Actions run `50137781835` at commit
`4e417d67d6470631eac68a2875c16117e2656294`; it was queued when this note was
prepared. The audit-document commit `9899c9727f42b38bf8b31c67999be4e8a5890a89`
triggered follow-up run `50138542761`. No green result is claimed until the
feature regression run completes. The PR remains open and `main` does not yet
include these changes.
