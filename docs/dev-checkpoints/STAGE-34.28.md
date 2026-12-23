# Stage 34.28 — Align CLI panel selection

Date: 2026-12-15
Repository: https://github.com/evoll/EInkXT-Emu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`
Base commit: `3613030d6c00398c66e432ca3f2f2b701e1caf9b`

## Changes

- `mkflash.py` now seeds `hw_calib/screenType` for newly composed X4 Pro and
  X4 Classic app images. The default is UC8279 revision `0x68`; `--panel`
  selects UC8179 or SSD1677.
- The native launcher now accepts `X4PANEL` for both X4 Pro and X4 Classic.
- Updated the existing CLI composition expectation for X4 Pro's default NVS
  panel selector.
- Full and merged images remain byte-preserving; their existing NVS and panel
  selections are not changed.
- Updated the root README, boot-asset notes and NVS utility description to
  document the shared mapping.

## Validation and limits

- `sh -n eink-qemu/run.sh` passed.
- Python AST parsing passed for `eink-qemu/mkflash.py`.
- `git diff --check` passed.
- Automated tests and QEMU builds were not run in this turn. No physical panel
  or firmware validation is claimed.

## Next step

Run the targeted `test_mkflash` and CLI composition checks when test/verification
is requested, then boot the X4 Classic stock app with each panel selector and
compare its NVS panel value with the selected QEMU controller.
