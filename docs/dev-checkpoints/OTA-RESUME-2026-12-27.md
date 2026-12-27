# OTA range integrity, TLS idle cleanup and stock smoke evidence

Base: main `ae53134cd24a81734bc5ef68ef044c5d67110bbf`, stock-smoke
checkpoint `df4673eb2dbf8dbd767276b60f7367d06066abe3`.

[Build 731](https://github.com/evoll/EInkXT-Emu/actions/runs/52107149357)
completed CLI, Xtensa/RISC-V QEMU, and Desktop on Linux x86_64/ARM64
and Windows x86_64. The Windows Desktop test (including cargo test
--workspace), packaging, bundled CLI and QEMU smoke all succeeded.
WASM unit tests, real network tests, all-profile CrossPoint smoke, boot
timing comparison and Pages publication succeeded. macOS CLI/QEMU
were cancelled and macOS desktop skipped. This is not a complete release
matrix, nor a real physical Windows Bridge test.

## Reproduced defects

- An HTTP-to-HTTPS upgrade discarded If-Range while retaining Range.
  Keep the pair on the same origin or secure upgrade, and remove both
  across unrelated origins/mirrors.
- Direct HTTP 206 responses could be accepted with the wrong offset or
  inconsistent Content-Range and Content-Length. Validate the range
  before emitting guest headers, and treat its length as the promised
  stream size; abort a truncated or overlong body.
- A CDN response with hidden Content-Range (CORS) could not resume.
  For known XOTA sources or checksum-pinned assets, retry the existing
  whole-image fallback, then serve a correct local range. Explicit
  authorization errors still do not trigger recovery.
- Inactive relay connections could consume slots indefinitely if the
  browser remained connected. Bound DNS and origin connection time
  to 20 seconds, and close idle connections after 120 seconds without
  real traffic/guest acknowledgement. Active transfers are not subject
  to a fixed total-duration limit.

## Validation

- Local real lwIP browser network suite: 51 passed, 1 benchmark skipped,
  0 failed. Uses published browser-net WASM plus the updated JS adapter.
- Local relay: 7 passed, 1 live network test skipped (restricted network).
  Includes strict TLS verification, multi-megabyte OTA, timeout and
  active-stream tests. The new idle timeout test failed before the fix.
- Stock smoke screen/evidence fixtures: 8 passed. Recognizes old/new
  setup screens; rejects known factory-mode overlay and stale success
  evidence. Real Licorice first-boot still requires a firmware run.

No firmware, CI workflows, release order, runner settings or version
changes. Release 0.9.8 remains gated on actual stock OTA, Windows
physical Bridge, and the complete packaging matrix. The optional TLS
relay must be deployed separately for strict guest TLS in the browser.
