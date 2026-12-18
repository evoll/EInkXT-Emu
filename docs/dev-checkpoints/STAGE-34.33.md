# Stage 34.33 — X4 Pro stock cold-boot key hold

Date: 2026-12-18
Repository: https://github.com/evoll/eink-qemu
Branch: `feature/x4classic-stock-otadata-seed-stage34-25`

## Reproduction and diagnosis

On the rebuilt WASM artifact from Actions run `50246031999`, the live factory
matrix again passed X3 V6.5.5, X4 V6.5.5, and X4 Classic V7.2.5. X4 Pro V7.6.8
no longer asserted during QIO after the Stage 34.32 WEL fix. Its serial log
then showed that the app reached `app_main()` but the cold-boot preflight
rejected startup and entered deep sleep: the emulated Power key was released
before the factory firmware's required hold window.

The stock X4 Pro app reports `configured=1000ms effective=600ms` and requires
at least 600 ms of observed Power hold. With the prior 1500 ms synthetic boot
hold, preflight observed no key. A 2500 ms hold produced only 395 ms and was
rejected; 3000 ms produced 605 ms and reached the region picker, language
screen, and Home. A 4000 ms board setting provides more margin and also passed
the full X4 Pro first-run flow when temporarily applied through QEMU's global
device property.

## Changes

- Configure the X4 Pro board's `x4pro-keys` device to hold Power for 4000 ms
  on a cold start. The shared key-device default remains unchanged for Picco.
- Update the ESP32-S3 sleep qtest to verify the X4 Pro board setting and wait
  for the configured hold to end; include this suite in the Linux Xtensa CI
  test command.
- Keep the Stage 34.32 flash WEL fix: its qtest passed in the Linux Xtensa
  Actions job, and the new WASM build passed the pinned five-profile
  CrossPoint compatibility smoke.

## Validation

- Fresh WASM artifact `eink-qemu-g4b5f152b-wasm` (Actions run `50246031999`):
  X3, X4, and X4 Classic reached Home. X4 Pro reached Home with the verified
  4000 ms initial Power hold and SSD1677 panel.
- The X4 Pro qtest regression for WEL-after-erase/program passed in the same
  Linux Xtensa job. The first Stage 34.33 run exposed an older qtest that still
  expected the former 1500 ms key hold; it now verifies the 4000 ms property
  and checks release immediately before and after that interval.
- The initial Stage 34.32 smoke without the longer boot hold now serves as a
  regression record for the factory boot preflight's required physical input;
  the emulator no longer silently treats that shutdown as a QIO/display issue.
