# External macOS release fallback

GitHub Actions remains the primary builder. Ordinary pushes and pull requests
build Windows, Linux and WASM, without allocating macOS runners. Version-tag
pushes build all platforms; manual GitHub dispatches can target macOS alone.
The base GitHub release is published independently of the macOS jobs. The
external fallback is manual, release-only, and never starts both providers
for one reservation.

## Prerequisites and operation

1. Wait for the original version-tag build to finish. Check the exact release
   run ID from **Build & Release** (`.github/workflows/build.yml`) and confirm
   that a macOS job failed to acquire a hosted runner,
   not that compilation or tests failed. The base release must exist and
   lack at least one macOS package. Ordinary branches cannot be submitted.
2. Check the actual remaining free balances and that paid usage is disabled
   in both providers. Convert CircleCI credits using the actual M4 Pro
   Medium rate. Submit only with at least 120 verified free minutes for
   the chosen provider. Do not retry compilation failures automatically.
3. In Actions, select **macOS — Backup Build** on the exact
   version tag. Default operation `status` is read-only. For `submit`,
   supply the completed GitHub run ID, fresh UTC balance timestamp (maximum
   30 minutes old), the remaining minutes, and free-only confirmations.
   The router prefers Codemagic and selects CircleCI only when Codemagic
   cannot fit within the verified free quota. Otherwise no job starts.
4. Save the provider run ID returned by the coordinator. Use `reconcile`
   on the same tag to confirm terminal status; unknown POST outcomes must
   be reconciled manually without retry or switching providers.
5. On successful completion, select **macOS — Publish Missing Packages** on
   the same tag. Supply the selected provider and its completed run ID.
   The default `apply=false` verifies and reports the proposed additions
   without writing to GitHub Releases. After inspecting the report,
   explicitly set `apply=true` to append missing packages and update
   the checksum. Existing uploaded assets are preserved. No new release or
   moved tag is permitted.

## Credentials and persistent state

Configure the GitHub environment `external-macos-ci` with
`CODEMAGIC_API_TOKEN` and `CIRCLECI_TOKEN`. Allow only project release tags
(e.g. tag pattern `[0-9]*.[0-9]*.[0-9]*`), not branches. The credential-consuming
jobs use `deployment: false` to avoid creating deployment records while retaining
environment access controls. The dedicated environment is the only supported
credential source for this workflow. The read-only token verification run
[52832692907](https://github.com/evoll/EInkXT-Emu/actions/runs/52832692907)
confirmed both provider identities in that environment; this does not prove a
live release build or upload. Do not expose the tokens
to ordinary builds, pull requests or the publishing job. Disable automatic
provider triggers in their project settings. Codemagic has no webhook
trigger definition; CircleCI ignores all branches, accepts version tags
and requires the explicit `external_macos` pipeline parameter.

The dedicated data-only branch `ci-state/macos` contains the SQLite
reservation ledger. Do not merge, delete, reset or force-push it. Each state
transition is committed with the observed parent and a non-force ref
update before the provider POST. A concurrent writer cannot advance the
same state twice. A failed or uncertain state update/POST is not retried.
A fresh balance must be confirmed again after the previous terminal run
of the selected provider. No credentials are stored in the ledger.
A separate persistent local SQLite ledger is supported for offline use;
do not initialise over an existing ledger or use an ephemeral CI workspace
as the authoritative coordinator state.

## Build and verification

Codemagic uses Mac mini M2; CircleCI uses M4 Pro Medium. Both use Xcode 27.3,
isolated CPython 3.15.3 with verified SSL/TLS, Node 26.15.1, pnpm 12.31.0
and Rust 1.101.0. The native Apple Silicon build verifies the exact
tag/commit before compilation, stages Intel and ARM64 QEMU/CLI packages
and the Universal 2 Desktop DMG, verifies architecture slices, and emits
seven packages with a SHA-256 manifest. The common build uses a 110-minute
execution cap plus a 10-minute reservation buffer. This is not a guarantee
about billing. The provider configurations do not publish to GitHub.

The provider retrieval helpers validate identity and SHA before downloading,
do not forward API credentials to artifact storage, and verify the exact
package set, size and digest. Historic test-branch manifests and provider
records remain readable for audit, but cannot start new builds or publish.

Local offline checks (no provider jobs, credentials or releases):
```sh
python3 -m unittest discover -s .github/ci-external-macos -v
python3 .github/workflows/scripts/test-ci-contract.py -v
python3 .github/workflows/scripts/test-macos-retry-plan.py -v
```

## Validation history

- [Both-provider package and simulated release verification](https://github.com/evoll/EInkXT-Emu/actions/runs/52571022349).
- [Persistent state-branch concurrency verification](https://github.com/evoll/EInkXT-Emu/actions/runs/52573633466).
- [Final Codemagic macOS build and seven verified packages](https://github.com/evoll/EInkXT-Emu/actions/runs/52705713219) (revision da6ba486).
- [Integrated Linux, Windows and WASM build](https://github.com/evoll/EInkXT-Emu/actions/runs/52722445778) (revision 37608423).
- [Full development log before cleanup](https://github.com/evoll/EInkXT-Emu/blob/3760842393e21fe40134bfc66cac02b2886ede23/.github/ci-external-macos/README.md).

Real release-tag dispatch and live late publication remain untested; no
new release is needed just to test the integration. The retained regression
tests use isolated fixtures, not real provider capacity or release assets.
