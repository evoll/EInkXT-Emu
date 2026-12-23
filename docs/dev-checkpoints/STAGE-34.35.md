# Stage 34.35 — Merge, final validation, and 0.9.5 release preparation

Date: 2026-12-18
Repository: https://github.com/evoll/EInkXT-Emu
Base merge: `eefea3fe8a3fee6e338df3d5d7a3e0cef483bdb3` (PR #7)

## Result

Merged the XTEINK factory boot and X4 Classic SPI SD work into `main`.
The previous release tag is `0.9.4`; this checkpoint prepares the next
version, `0.9.5`. Desktop package, Tauri, and Cargo lock metadata are aligned
to that version.

## Final checks

- Local: `python3 -m unittest eink-qemu.tests.test_mkflash` — 18 passed,
  2 optional reference-image tests skipped.
- Local: `node --test eink-qemu/wasm/web/flash-image.test.mjs` — 14 passed.
- Local: Python compilation for `test_x4pro_boot.py` and
  `test_s3_sleep.py`, Bash syntax checks for the stock smoke and macOS
  scripts, and `git diff --check` — passed.
- PR #7 latest Actions run `50291741601`: WASM compatibility smoke, Linux
  Xtensa/RISC-V, Windows Xtensa/RISC-V, Intel macOS Xtensa/RISC-V/CLI, and
  Apple Silicon Xtensa builds passed. Apple Silicon RISC-V and Apple Silicon
  CLI jobs were cancelled and did not provide results.
- Factory firmware matrix on artifact `eink-qemu-g169f353b-wasm`, run
  `50251954279`: X3 V6.5.5, X4 V6.5.5, X4 Classic V7.2.5, and X4 Pro V7.6.8
  all reached Home. This is emulator validation, not physical-device testing.
- X4 Classic stock SD folder listing and TXT read were validated in the
  earlier recorded tests; the latest four-profile factory run used an empty
  card and validated first-run Home only.

## Release

Tag `0.9.5` is intended to run the repository's tagged release workflow.
The workflow creates a draft release after the full tag build matrix succeeds.
Publish the draft only after confirming all required release jobs and assets.

## Remaining checks

- Re-run the cancelled Apple Silicon RISC-V and CLI jobs in a future full
  matrix if full coverage is required; the tagged release workflow will build
  those targets again.
- No physical XTEINK hardware was available for acceptance testing.
