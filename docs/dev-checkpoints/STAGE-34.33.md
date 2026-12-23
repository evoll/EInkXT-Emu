# Stage 34.33 — X4 Pro stock cold-boot key hold

Date: 2026-12-18
Repository: https://github.com/evoll/EInkXT-Emu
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
screen, and Home. A 4000 ms board setting provides more margin and passed the
full first-run flow.

## Changes

- Configure the X4 Pro board's `x4pro-keys` device to hold Power for 4000 ms
  on a cold start. The shared key-device default remains unchanged for Picco.
- Update the ESP32-S3 sleep qtest to verify the X4 Pro board setting and wait
  for the configured hold to end; include this suite in the Linux Xtensa CI
  test command.
- Keep the Stage 34.32 flash WEL fix: its regression qtest passes in Linux
  Xtensa CI.

## Validation

The latest WASM artifact `eink-qemu-g169f353b-wasm` (Actions run
`50251954279`) passed the live factory first-run matrix with an empty FAT32
card. Every matching profile reached Home:

| Profile | Factory version | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| X3 | V6.5.5 | 6,497,824 | `20b8bc9371f9f0c80f63b81df6a6326eb4c2076c77039863718193870533d817` |
| X4 | V6.5.5 | 6,205,984 | `c81680aa23aa835720acaa2698ae47e2a4f4d8e76da064987be7d07272805aec` |
| X4 Classic | V7.2.5 | 6,422,448 | `aa3abbbabd30bd8cba1ef200394e7842812d42091e5e2b284fd14010f14d0c07` |
| X4 Pro | V7.6.8 | 6,250,640 | `f68533a8c55c55144303605e6497a0178215d477ec2642375814e00612afe087` |

The Linux Xtensa job in PR Actions run `50251963081` passed 105 tests
(15 skipped). The log explicitly records success for
`test_flash_write_enable_latch_clears_after_program_and_erase`,
`test_power_held_then_released`, and the S3 sleep suite. The first Stage 34.33
run exposed an older qtest that still expected 1500 ms; the corrected test
checks the 4000 ms board property and the release deadline.
