# X4 Classic stock factory-mode audit (2026-12-28)

Scope: direct composition of the reported Licorice 20261218 application, without
editing its executable or uploading the test firmware. Tested on native QEMU;
these observations are not a WASM acceptance result.

- The factory popup reproduced on a no-input cold boot. During 2,738 sampled
  GPIO input reads both GPIO0 and GPIO7 stayed released. The RTC IO input
  register was not read during this trace.
- IO_MUX register readback was independently incorrect (writes read as zero).
  The diagnostic branch fixes register storage, but the popup still reproduced.
- Read-only execution tracing identified a separate factory provisioning
  condition. In a disposable copy of the composed flash, adding NVS u8
  `fw/fct_no_msel=1` alongside the existing `hw_calib/screenType=2` prevented
  the unsolicited popup. The application bytes remained unchanged.
- Cold boot with Up+Down, Left+Right, and all four directional buttons held
  did not reproduce the intentional popup with that seed, despite GPIO
  levels reflecting the presses. Do not make the provisioning seed a
  default until intentional physical factory-mode entry is verified.
- With the provisioning seed present, holding Power+Up+Down from a paused
  cold boot opened the stock "Flash from SD card" screen. Power alone
  reached Language. This establishes that at least one boot gesture reaches
  stock firmware, but it does not establish the reported factory-mode chord.
- Actions TLS origin and relay tests passed; the browser diagnostic entered
  the factory SD test during language selection before reaching the network.
  The language confirmation guard now checks a fresh screen, fails closed
  when a modal or refresh is ambiguous, and does not navigate blindly.

Next acceptance: reproduce the intended physical chord, confirm normal boot
without a factory dialog, then rerun the stock browser TLS request against
the real origin. Preserve the existing release workflow and full flash dumps.
