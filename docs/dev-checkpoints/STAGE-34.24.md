# Stage 34.24 — SDMMC register compatibility

Date: 2026-12-14
Repository: https://github.com/evoll/eink-qemu
Branch: `fix/sdmmc-register-compat`
Pull request: #4 — `fix(sdmmc): implement card status and configuration readback`

## Changes

- Added readback for card detect and write-protect status from the SD bus.
- Added storage/readback for `TMOUT`, `UHS_REG`, `BMOD`, `CARDTHRCTL` and `EMMC_DDR_REG`, with reset defaults.
- Preserved the IDMAC software-reset behavior and made `BMOD.SWR` self-clearing.
- Added QEMU integration regressions for reset/readback behavior and card status with no card, a writable card and a read-only card.
- Added the SDMMC regression module to the Linux Xtensa CI job.

## Validation boundary

- The Python test module compiles and `git diff --check` passes.
- The current checkout has no local `qemu-system-xtensa` build, so the new QEMU-backed cases have not run locally.
- The rerun of the existing pull-request workflow is rebuilding the previously cancelled macOS ARM64 RISC-V job and its dependent desktop jobs. CI for this checkpoint's new regression module remains pending until the branch is pushed.
- No stock X4 Classic SD mount success is claimed. The code changes cover SDMMC register compatibility; they do not establish that the Stock firmware now detects or mounts the card.

## Next step

After CI runs on this checkpoint, compare SDMMC traces from CrossPoint and Stock X4 Classic using the same emulator build and SD image. Identify the first divergent command before changing GPIO, card-power or clock behavior. The earlier GPIO6 experiment was reverted; do not restore power gating without trace evidence.
