# ESP32-S3 cache / interrupt / GPIO parity — 2026-12-26

Continues [KYCUBE-2026-12-26](KYCUBE-2026-12-26.md). Based on the upstream kycube patch series at [7df1a46](https://github.com/kycube/x4pro-emu/tree/7df1a46360e16ab9b1165f883572020dbf84b7c9/qemu-patches).

- 0022 cache bus shut: existing register gates already match the upstream behavior. No duplicate fix.
- 0025 cache lock: native qtests reproduced missing DONE for instruction/data cache; implement command completion, address/size readback, 16-bit size mask and idle reset values. The actual cache-line locking effects are not simulated.
- 0030 interrupt matrix: only recompute mapped outputs when a source level changes; routing writes remain independent, shared IRQ stays asserted until all sources deassert.
- 0031 GPIO: decode interrupt and wake masks on per-pin register writes, preserving raw edge/level status even while IRQ delivery is masked. High GPIO index, level relatching, mode changes and reset covered. The same source is used by C3, which needs separate target verification.
- 0035 panel BUSY: existing panel models already drive BUSY on timing transitions; no duplicate implementation.

Native Linux x86_64: relinked existing QEMU Xtensa build and ran 100/100 tests (stock X4 Pro and Classic, Picco, cache, USB OTG, GDMA, S3 sleep, QMI8658 and SDMMC). These are synthetic peripheral tests, not factory firmware boots. No C3 executable or ARM64 host was available for this run. No measured improvement in WASM startup yet; compare identical firmware, SD image, browser/cache and first-frame vs settled-screen times after CI publication.

No firmware modification, build workflow changes, release or tag changes.
