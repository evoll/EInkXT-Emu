# Stock OTA acceptance checkpoint — 2026-12-28

- [TLS relay verification and browser smoke run 52304376550](https://github.com/evoll/EInkXT-Emu/actions/runs/52304376550), commit `bc9c59745d4d723f6b55e9a59fec4a6950ba6927`: all three jobs passed. The browser reused PR 28's WASM artifact and an unmodified official Licorice 20261218 XOTA.
- The guest selected the emulated PICSimLabWifi access point and displayed **You are up to date** after end-to-end TLS to `api-prod.xteink.cc`. No firmware patch, certificate bypass, or fabricated update response was used.
- Local native board regression: 44 X4 Classic/Pro tests passed; the synthetic station HTTP redirect and TLS stream test also passed (1 test). These local results do not prove a real desktop OTA.
- The next gate is a real older stock version downloading a new XOTA and booting the new version without manual import. Discovery queries only the official XTOS manifest for a viable V7.2.5 baseline; it records validated metadata, not firmware.
- The separate [GPIO mux PR 29](https://github.com/evoll/EInkXT-Emu/pull/29) is not part of this acceptance run. Linux, Windows and WASM jobs passed; macOS jobs were cancelled in run 52258905222. No release matrix changes or release publication were made.
- The project's companion downloader in [evoll/xteink-os-downloader](https://github.com/evoll/xteink-os-downloader/blob/10494e2e5ed094ff5f3720dde2282bec563e6a17/web/firmware.js) recognizes `fw.cdn-xteink.com` as a firmware CDN. This audit adds it to the explicitly scoped TLS relay defaults and public TLS origin checks; no general open proxy is enabled.
- Public GitHub Pages still requires a reachable TLS relay for this guest. Actions is validation, not a persistent deployment. Verify Codespaces or an external relay separately.
