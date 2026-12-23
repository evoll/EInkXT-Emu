# Stage 34.38 — WASM Plugin Hub network access

Date: 2026-12-19  
Repository: `https://github.com/evoll/EInkXT-Emu`  
Merged branch: `fix/wasm-pluginhub-fetch`  
Base: `2f60b5645d45b532e1eee05a2e4aecea5772be7d`  
Merge commit: `f86c9426fbb29343d04e6a612c775a55218fb6f9`  
Pull request: [#11](https://github.com/evoll/EInkXT-Emu/pull/11)

## Reproduced cause

The WASM Wi-Fi adapter uses browser `fetch` to supply HTTP response bodies to the emulated lwIP/TLS connection. The Plugin Hub manifest URL
`https://pluginhub.crosspointreader.com/manifest.json` returns a redirect to
`raw.githubusercontent.com` without `Access-Control-Allow-Origin` on the redirect response. Browser fetch therefore rejects the request with a network `TypeError`; the adapter translated that into a synthetic HTTP 502 seen by the guest wolfSSL client.

The redirect destination on `raw.githubusercontent.com` was verified to return `Access-Control-Allow-Origin: *`.

## Changes

- For the allowlisted Plugin Hub manifest and metadata paths, fetch the corresponding files directly from the CORS-enabled `crosspoint-plugin-hub/stable` raw GitHub path.
- Retry browser fetch `TypeError` failures and upstream HTTP 502/503/504 responses twice, with 250 ms and 750 ms delays.
- Keep the final persistent upstream status/body visible to the guest; abort retries when the guest closes the connection.
- Document the routing and retry behavior and add redirect, transient failure, and persistent gateway-error regressions.

## Verification

- GitHub Actions run [50470286624](https://github.com/evoll/EInkXT-Emu/actions/runs/50470286624): WASM build/package, full browser Wi-Fi TCP/TLS test suite, smoke test, and CrossPoint firmware compatibility tests on all profiles passed.
- All completed QEMU/CLI jobs passed. The Apple Silicon RISC-V QEMU job remained queued at merge time due to runner availability; it does not touch the changed WASM network code.
- Locally: JavaScript syntax checks, `git diff --check`, and three URL-mapping assertions passed. The complete WASM suite was run in GitHub Actions because the local environment does not have the Emscripten-built browser network module or prepared assets.

## Remaining limitation

Other cross-origin HTTP(S) downloads still depend on the target's CORS policy. This patch fixes the Plugin Hub redirect and retries transient failures; it does not add a general network proxy for arbitrary origins.
