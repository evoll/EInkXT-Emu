# Release gates: 0.9.8, 0.9.9 and 0.10.0

Decision (2026-12-27): stabilize the existing emulator first. Do not change
CI workflows, runner selection, the macOS universal package scheme or release
assembly order in this development track. Keep CLI packages separate from
desktop packages. No version bump until the corresponding gates are met.

## 0.9.8 — stabilization

| Gate | Evidence / status |
| --- | --- |
| WASM starts and processes keys, reset, SD and display | Automated CrossPoint profile smoke tests and targeted runtime regressions; real Licorice cold boot/idle still required |
| WASM HTTP(S) download: redirects, large bodies, byte ranges, cancellation | Real lwIP CI tests plus targeted Fetch/relay regressions; actual stock CDN and strict guest TLS still need live validation |
| Stock X4 Classic / Pro: OTA discovery, download, install, reboot | User previously confirmed manual XOTA retry install; automatic end-to-end update not yet demonstrated |
| Licorice: verified origin TLS independent of guest firmware patches | Strict TLS byte relay tests, host certificate probes; live reachable relay and real firmware run still required |
| Desktop NAT | Native Wi-Fi/libslirp redirect + multi-megabyte TLS test; actual Windows installed-app OTA for CrossPoint and stock firmware still required |
| Desktop bridged networking | Existing bridge data and setup contract tests; Windows physical adapter setup must be inspected without relaxing fail-safe restoration checks |
| RTC | Native RTC/NVRAM and browser SNTP regression tests; confirm actual guest date/time and timezone after cold boot and sync |
| Packages | Build/installation and executable dependencies on Windows/Linux/macOS; CI runner cancellation is not a successful build |
| Publication | WASM stays on Pages, desktop and CLI release artifacts remain separate; no tag or release replacement before the acceptance gates |

Do not treat a successful HTTP status, relay socket, CI packaging run, or
synthetic firmware test as proof that the stock firmware's OTA succeeded.

## 0.9.9 — intermediate maintenance release

Decision (2026-12-27): after 0.9.8 meets its release gates, replace its old
release, tag and obsolete release-branch snapshot with the verified main
state, subject to the existing release workflow. Then develop 0.9.9 as a
separate maintenance checkpoint: boot and input responsiveness, network
reliability, platform parity, additional regression coverage, documentation
and individually verified low-risk upstream fixes. Keep the release CI order
and macOS strategy unchanged. Do not mix incomplete 0.10.0 feature ports
into the 0.9.8 stabilization release.

## 0.10.0 — feature parity

After stabilization, use [KYCUBE-2026-12-26](KYCUBE-2026-12-26.md) as the
per-patch comparison ledger. Maintain equivalent functionality without
blindly applying patches from different QEMU bases. Review changes in
kycube/x4pro-emu, serialx/eink-qemu, prokrypt/x4prosim and espressif/qemu
against the then-current main. Prioritize unported peripheral/register models,
SMP memory ordering tests, guest-time input acknowledgement, deterministic
record/replay, panel golden comparisons and CLI/MCP capabilities. Record
source commits, register-level tests, cross-platform status and real firmware
validation for each port. Preserve existing networking, heap and SD features.

## Evidence refresh (2027-01-02)

Audited main at `63e0f12090fb5e4dda4eb888dc6eca69ac6f3110`.

- [Main platform CI](https://github.com/evoll/EInkXT-Emu/actions/runs/53219664149)
  passed Windows, Linux x86/ARM64, WASM and Pages. macOS was intentionally
  skipped on the ordinary branch build.
- [TLS tests](https://github.com/evoll/EInkXT-Emu/actions/runs/53306258930)
  passed; [browser Classic OTA regression](https://github.com/evoll/EInkXT-Emu/actions/runs/53216423714)
  exercised the 7.2.5 to Licorice 20261229 flow using a loopback relay.
  The user also confirmed a real VPS-relayed OTA and subsequent update check,
  but reported a panic on the first reboot and sluggish interaction. Repeat
  the complete scenario against the deployed managed relay on current Pages.
- The current reserve CI environment has both provider secrets and a release
  tag-only rule. [Read-only token check](https://github.com/evoll/EInkXT-Emu/actions/runs/52832692907)
  succeeded. Offline on the audited revision: 107 external fallback tests,
  15 CI contract tests, 7 retry-plan tests and 14 release asset tests passed
  (143 total). These use fixtures, not a live macOS build or upload.
- Directly rechecked the actual [Codemagic build 6](https://codemagic.io/app/6b321ff6e6bf091fcb09dd4b/build/6b34b6ce6164454f230aab9f):
  finished in 35m 56s on M2, revision `da6ba4864b279f73a0abc1016f243d6f942fae41`.
  Downloaded its 94,031,186-byte ZIP and verified all seven packages against
  the original manifest using current `codemagic_artifacts.py` and `artifacts.py`.
  The old branch identity is intentionally ineligible for release upload.
  At audit time Codemagic showed 250 of 250 free minutes left, pay-as-you-go
  disabled; CircleCI Free showed 23,219 of 30,000 credits remaining, or
  about 116 minutes at 200 credits/min, under the 120-minute reservation floor.
  Recheck both quotas before dispatch.
- The published 0.9.8 release still points to an earlier revision
  (`2395ac5debf82fb2b01664d1cdb45cc0b12a96a1`) and has no macOS packages.
  Do not dispatch a reserve build from that old tag as proof for current main.
- Outstanding release blockers: real Windows installed-app NAT and physical
  bridge checks, real current Pages OTA/reboot/input/RTC validation for both
  stock profiles, current macOS package build and late upload validation.
  The production fallback must remain free-only and exact-tag gated; do not
  manufacture a hosted runner failure or rewrite the release just for testing.
