# Stock OTA acceptance checkpoint — 2026-12-28

- [TLS relay verification and browser smoke run 52304376550](https://github.com/evoll/EInkXT-Emu/actions/runs/52304376550), commit `bc9c59745d4d723f6b55e9a59fec4a6950ba6927`: all three jobs passed. The browser reused PR 28's WASM artifact and an unmodified official Licorice 20261218 XOTA.
- The guest selected the emulated PICSimLabWifi access point and displayed **You are up to date** after end-to-end TLS to `api-prod.xteink.cc`. No firmware patch, certificate bypass, or fabricated update response was used.
- Local native board regression: 44 X4 Classic/Pro tests passed; the synthetic station HTTP redirect and TLS stream test also passed (1 test). These local results do not prove a real desktop OTA.
- The next gate is a real older stock version downloading a new XOTA and booting the new version without manual import. Discovery queries only the official XTOS manifest for a viable V7.2.5 baseline; it records validated metadata, not firmware.
- The separate [GPIO mux PR 29](https://github.com/evoll/EInkXT-Emu/pull/29) is not part of this acceptance run. Linux, Windows and WASM jobs passed; macOS jobs were cancelled in run 52258905222. No release matrix changes or release publication were made.
- The project's companion downloader in [evoll/xteink-os-downloader](https://github.com/evoll/xteink-os-downloader/blob/10494e2e5ed094ff5f3720dde2282bec563e6a17/web/firmware.js) recognizes `fw.cdn-xteink.com` as a firmware CDN. This audit adds it to the explicitly scoped TLS relay defaults and public TLS origin checks; no general open proxy is enabled.
- Public GitHub Pages still requires a reachable TLS relay for this guest. Actions is validation, not a persistent deployment. Verify Codespaces or an external relay separately.

## Follow-up

[Run 52305660284](https://github.com/evoll/EInkXT-Emu/actions/runs/52305660284) passed all three jobs again. The official XTOS API supplied the precise V7.2.5 X4 Classic XOTA named in the test report (6,422,650 bytes); its plain SHA-256 `aa3abbbabd30bd8cba1ef200394e7842812d42091e5e2b284fd14010f14d0c07` matches the privately supplied 6,422,448-byte BIN. The additional CDN passed public TLS 1.3. The older BIN booted locally on the native X4 Classic and reached the English home and Settings without modification. The full migration test is now queued separately; it must verify the new version and CDN transport, not just a successful update check. Local browser launching is unavailable because its Chromium executable is missing; the hosted Actions job provides the browser.
