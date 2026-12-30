# External macOS CI — preparation

The offline router selects one provider using a verified free-minute balance
and an explicit confirmation that paid overage is disabled. It returns "none"
when neither provider has enough confirmed capacity. CircleCI credits must be
converted using the actual selected resource class rate. Reserve enough time
for the entire build, including setup and packaging.

Run tests with:
```sh
python3 -m unittest discover -s .github/ci-external-macos -v
```

Example (simulated balances only):
```sh
echo '{"codemagic":{"remaining_minutes":20,"verified":true,"paid_overage_disabled":true},"circleci":{"remaining_minutes":150,"verified":true,"paid_overage_disabled":true}}' |
  python3 .github/ci-external-macos/router.py --tag 0.9.9 --reserve-minutes 90
```

This is a preparation step. No service is triggered by this module. Live
integration requires provider accounts, credentials, authoritative balance
checks or a durable usage ledger with reservations, and disabled paid usage.
Before enabling release triggers, implement and validate a single serialized
dispatch, exact commit verification, artifact retrieval and existing release
publication checks. A build failure must be investigated before switching
providers. Keep ordinary pushes and pull requests on GitHub Actions.

## Build and artifact preparation

The root `codemagic.yaml` and `.circleci/config.yml` define one Apple Silicon
build. Codemagic has no webhook trigger definition. CircleCI requires an
explicit boolean pipeline parameter (false by default) and accepts only
version tags or the designated test branch. Disable automatic triggering
in the providers' project settings as well.

The common build script checks the exact commit before compiling, uses the
existing thin binary and universal packaging scripts, and stages seven
packages with a SHA-256 manifest. The test branch uses a gSHA version name.
No external job contains GitHub release credentials or publishing steps.
The archive manifest can be checked locally with:
```sh
python3 .github/ci-external-macos/artifacts.py verify --output external-macos-dist --sha EXPECTED_SHA --ref VERSION_TAG
```

The build process is capped at 110 minutes with a 10-minute reservation
buffer (minimum reservation 120 minutes). This is only an initial budget
estimate, not a measured runtime or a guarantee about billing. Provider
free-only limits and disabled overage remain mandatory. A cold build may
exceed the time cap. Do not retry blindly or switch after a compilation
failure.

The API request planner is read-only. It uses a verified balance snapshot,
selects one provider and produces its request body without any credentials.
It rejects ordinary branch builds and requires the precise SHA and a
120-minute reservation. For Codemagic use the app ID; CircleCI uses the verified GitHub OAuth
v2 project slug `gh/evoll/EInkXT-Emu` (the v3 trigger returned HTTP 400).

```sh
python3 .github/ci-external-macos/request_plan.py --ref ci/runner-modernization --sha EXPECTED_SHA --reserve-minutes 120 < verified-settings.json
```

Production authenticated dispatch and durable reservations/idempotency are
not enabled. An isolated CircleCI test verifies provider dispatch, remote
status and commit identity; artifact download runs only on successful
completion. Release attachment remains disabled. Verify free-only billing
before every real build. Codemagic execution is not yet verified.

References:
- https://docs.codemagic.io/rest-api/builds/
- https://help.codemagic.io/articles/8304243676-how-do-i-trigger-builds-and-pass-dynamic-configuration-using-the-codemagic-api-v3
- https://circleci.com/docs/guides/orchestrate/triggers-overview/
- https://circleci.com/docs/guides/execute/using-macos/

During preparation, the GitHub-hosted macOS jobs run on version-tag pushes or
explicit manual dispatches only. External release automation remains disabled.
Ordinary pushes and pull requests continue Windows, Linux and WASM CI.

## Persistent reservation guard (offline)

`ledger.py` stores a single active reservation across both providers in a
SQLite database. Initialise it explicitly once on private persistent storage;
subsequent invocations must open the existing database. Do not use a temporary
GitHub Actions workspace, cache, or artifact as the authoritative ledger.
Use one coordinator and a fresh verified provider balance on every reservation.

The coordinator must call `begin_submission` before making a single API POST,
then persist the remote ID with `submitted`. A timeout, transport failure, or
crash after `begin_submission` keeps the reservation locked until the remote
provider is reconciled. A verified terminal status or proof that no build was
started can unlock it. The same ref/SHA and moved release tags cannot silently
be submitted again. This module does not itself send requests, query account
balances, retrieve artifacts, or publish releases.

In Codemagic, `eink-macos-test` supports a manual isolated branch test with the
exact 40-character commit SHA as an input. It checks the provider's branch and
commit metadata before calling the shared build. The standard `eink-macos`
workflow still requires explicit API-supplied SHA and ref. Neither workflow
has automatic triggers or publishing configured.

## 2026-12-28 test checkpoint

- GitHub Actions on `main` completed `macos-qemu` on macOS 15 ARM64 on
  run [51823488152](https://github.com/evoll/EInkXT-Emu/actions/runs/51823488152).
  All four native QEMU archives were uploaded; CLI and Desktop were cancelled.
  Prefer `macos-15` for the cross-build default while retaining manual runner choices.
- CircleCI pipeline 1 (`c90ff692-32ec-4b73-9518-418a2d869b7a`) acquired its
  M4 Pro macOS executor, checked out the exact requested commit
  `af5c309f37f773b848ec93981db9ef93d65cf1ab`, then failed during Homebrew
  install: `Cannot link ca-certificates` / `Another version is already linked`.
  [Read-only diagnosis](https://github.com/evoll/EInkXT-Emu/actions/runs/52363368748).
- The shared external build now repairs that precise CA formula link conflict
  using ordinary `brew unlink`, `brew link` and `brew postinstall`, then retries
  the tools installation once. It does not force-overwrite files or disable TLS.
  Other errors remain terminal. No remote build is triggered by this correction.
- Local regression tests exercise the known conflict, unrelated failures, failure
  of relinking, and a failed retry. A new approved free-only macOS test is still
  required to verify the fix on the actual executor.

## CircleCI retest and read-only package verification

- Retest build revision `392c1e4296d7f564441fbd13fb41a9814ea2ee77`, CircleCI pipeline ID
  `f2bc41a0-5528-427b-94c6-c03dcbd858cb`.
  [Dispatch/monitor](https://github.com/evoll/EInkXT-Emu/actions/runs/52365192351).
  The existing run was submitted once, only after the previous run ended.
- `circleci_artifacts.py` checks the successful workflow/job and exact pipeline
  identity, rejects extra/duplicate/unsafe paths, downloads the manifest first,
  verifies each file size and SHA-256, and writes the verified directory only when
  the complete set matches. Only known CircleCI artifact hosts are accepted;
  the Circle-Token is never forwarded to redirects. Unsupported hosts fail closed.
- The isolated verification workflow only reads the already submitted run. It
  does not dispatch, change account settings, attach release assets, or start
  Codemagic. No external build result is yet assumed successful.
- Local tests: `python3 -m unittest discover -s .github/ci-external-macos -v`
  (37 tests) and `python3 .github/workflows/scripts/test-ci-contract.py -v` (6 tests).

## Retest result — Homebrew runner image

The second CircleCI run `f2bc41a0-5528-427b-94c6-c03dcbd858cb` reached the
exact checked-out revision. The CA unlink/link repair succeeded, but Homebrew
failed during postinstall with `unknown install step: run` and explicitly
requested a Homebrew update. [Diagnosis](https://github.com/evoll/EInkXT-Emu/actions/runs/52365917737).
The build now performs one explicit `brew update` before the first tool install,
logs the before/after Homebrew version, and keeps the narrow CA recovery.
No global formula upgrade or security bypass is used. Update failure stops the
build, and an unrelated installation error remains terminal. Local mocked tests
verify ordering and failure behavior (40 external CI tests + 6 contract tests).
The third isolated external test was subsequently submitted; see below.

## Migration overview (before vs after)

Baseline of this test branch: [ae53134](https://github.com/evoll/EInkXT-Emu/tree/ae53134cd24a81734bc5ef68ef044c5d67110bbf).
The independent macOS upload jobs were already present in that baseline; this
branch preserves them rather than counting them as a new feature.

| Area | Baseline | Test branch |
| --- | --- | --- |
| Ubuntu native runners and containers | 22.04 / 22.04-arm | 24.04 / 24.04-arm, matching 24.04 containers |
| Windows | windows-2022 | unchanged |
| Linux desktop DEB dependencies | older ABI baseline | Noble ABI dependencies updated |
| Rust | floating stable | 1.101.0 across CLI/Desktop |
| Node / pnpm | 24 / 12.5.1 | unchanged versions; shared pin for pnpm |
| GitHub Actions | mostly version tags | updated and pinned to reviewed commit SHAs |
| macOS scheduling | all regular pushes / PRs | version tags or explicit manual macOS scope only |
| macOS runner | fixed macos-15 cross-build | validated macos-15 default, selectable ARM label, opt-in native Intel mode |
| Cache | general platform key | OS, Xcode, SDK, compiler and architecture-specific key |
| Concurrency | cancellation of every superseded run | release tags and manual invocations protected from automatic cancellation |
| Release assets | independent macOS QEMU/CLI/Desktop uploads | same contract; ordinary Windows/Linux/WASM unaffected |
| External macOS | none | isolated CircleCI/Codemagic configuration and common build, budget router and ledger, no automatic dispatch/publishing yet |
| External package verification | none | exact commit, seven packages, manifest, independent SHA-256 verification |

Third CircleCI test [52367871253](https://github.com/evoll/EInkXT-Emu/actions/runs/52367871253),
run `2f39e529-5835-4f3c-b921-85f4760aef19`, revision `10d3088c4b498de2066696c3dc06a18b9ead44de`.
It was submitted after confirming both previous runs terminated and total observed
job duration of 78.6 seconds (not a billing total). The monitor verifies exact
revision and package content on success. No release publishing is enabled for
this test. Codemagic accepted the repository connection but its branch selector
still did not finish loading; no simultaneous build was started there.

## Late release attachment (offline, not enabled)

`late_release.py` checks the existing published base release, exact tag-to-commit
identity, full external package manifest, and terminal state of original tag
builds. It appends only missing macOS packages, preserves already uploaded
packages even if an external rebuild differs, and regenerates the canonical
checksum after verifying all expected release assets. Applying requires an
explicit workflow dispatch on the exact version tag. No active workflow invokes
this write path: it must be enabled only after a real external build passes and
under the same per-tag serialization lock as release publication. The offline
suite (49 external tests and 6 workflow contract tests) covers success, wrong
identity, missing base, active original builds, tampering, and idempotent retry.

## Codemagic ZIP verification and manual GitHub test

The current Codemagic v3 Builds API guide and parallel-workflow example (Nov–Dec
2026) use `workflow_id`; use this spelling, not the older October help example's
`workflowId`. A live Codemagic submission is still unverified. Its ZIP collector
is separate from CircleCI: `codemagic_artifacts.py` verifies a locally downloaded
ZIP's exact eight files (manifest plus seven packages), rejects duplicate or unsafe
paths, symlinks, oversized entries and mismatched hashes without extracting arbitrary
paths. Provider success and identity must be checked separately before publication.
It does not create public URLs or upload files. Local tests: 56 external + 6 contract.

Manual GitHub Actions macOS-only test (cross-build on macos-15):
[52369807020](https://github.com/evoll/EInkXT-Emu/actions/runs/52369807020).
The ordinary Linux/Windows/WASM run on the earlier branch checkpoint
[52321749324](https://github.com/evoll/EInkXT-Emu/actions/runs/52321749324)
completed successfully with macOS skipped as intended. No tag or release changed.

## 2026-12-29 checkpoint — actual QEMU success and CLI preflight repair

- Third CircleCI test compiled and installed both QEMU slices (Xtensa and RISC-V),
  then failed with `cargo: command not found` at the CLI stage. The updated
  Homebrew preparation passed on the actual executor. The pipeline is terminal;
  [monitor](https://github.com/evoll/EInkXT-Emu/actions/runs/52367871253),
  [diagnosis](https://github.com/evoll/EInkXT-Emu/actions/runs/52370336499).
- `rust_setup.sh` resolves the actual installed pinned Rust toolchain binaries
  through `rustup which`, prepends their directory (even without Cargo proxies),
  checks cargo/rustc versions and both installed target triples before expensive
  compilation, and the shared build checks the pnpm version. Four regression
  cases cover wrong/missing executables and missing target. Local tests: 60
  external + 6 contract; no real macOS retest claimed yet.
- GitHub Actions macOS-only test 52369807020 completed four QEMU archives;
  CLI was cancelled before runner allocation, with explicit capacity annotation.
  Desktop was skipped as dependent on CLI. One targeted CLI rerun was requested;
  previous QEMU artifacts are retained. The complete native non-macOS workflow
  [52370336560](https://github.com/evoll/EInkXT-Emu/actions/runs/52370336560)
  passed Linux, Windows and WASM, with ordinary macOS jobs skipped as intended.
- Further external execution is gated on verified free credit balance; CircleCI
  browser signup error prevented a fresh Plan Overview check. Neither paid
  usage nor a simultaneous Codemagic run is authorized. No release changed.

## Explicit coordinator and fourth isolated test

`coordinator.py` connects the previously offline budget router and persistent
ledger to explicit HTTP submission and reconciliation. It requires a fresh
(time-zone-aware, no more than 30 minutes old) free-balance snapshot and uses
the secret of exactly one selected provider. A submission is durably marked
before the single POST, and a transport/response error locks both providers
until reconciliation. Terminal status does not mean packages are verified:
run the independent artifact checker before any release attachment. This
CLI is not installed as a service nor wired to production release automation;
its persistent ledger must be on one private trusted host. Local tests: 68
external and 6 contract.

Example, with a private settings file containing `verified_at`, `budgets`, and
`config` from the previously described request planner (no secrets in that file):

```sh
python3 .github/ci-external-macos/coordinator.py --ledger /private/path/ci.db init
python3 .github/ci-external-macos/coordinator.py --ledger /private/path/ci.db submit --ref VERSION_TAG --sha EXACT_SHA --settings /private/path/balances.json --reserve-minutes 120 --github-run-id GITHUB_RELEASE_RUN_ID --confirm-free-only
python3 .github/ci-external-macos/coordinator.py --ledger /private/path/ci.db reconcile --ref VERSION_TAG --sha EXACT_SHA
```

A fourth isolated CircleCI test is authorized by the user after confirmation
of at least 24,000 free credits and no paid top-up. It checks all three prior
terminal failures, their exact revisions and total observed duration (not a
billing total); no Codemagic run is submitted. The monitor independently
verifies seven artifacts and stores them as a short-lived GitHub Actions
artifact, never as GitHub Releases assets. The isolated test does not run
through the new persistent coordinator; that live integration still needs
validation on a trusted host.

Fourth CircleCI run: `6505fe86-c302-4a30-85d3-5cfc4deba0e6`, exact revision
`b449b7f455f8d1de9ea109261efee156b244158f`,
[dispatch/monitor 52418603475](https://github.com/evoll/EInkXT-Emu/actions/runs/52418603475).
Dispatch succeeded after validating previous three failed jobs (867.7 seconds
combined observed runtime). No release change and no Codemagic dispatch.

## CircleCI build and verified transfer — 2026-12-29

Pipeline `6505fe86-c302-4a30-85d3-5cfc4deba0e6`, revision
`b449b7f455f8d1de9ea109261efee156b244158f`, completed successfully.
The initial transfer failed because the signed manifest redirect used
`circleci-tasks-prod.s3.us-east-1.amazonaws.com`; only this exact newly
observed host was allowed for redirects, without forwarding the token.
No additional macOS build was submitted. All seven files were independently
checked against the manifest and retained as
[verified artifact 18103346271](https://github.com/evoll/EInkXT-Emu/actions/runs/52422518907/artifacts/18103346271)
(94,173,297 bytes, SHA-256
`f5032281df7782ff2f6f459d54fcefe04d0f2fa306696e0cfd798798a988b4b2`).
[Successful read-only verification](https://github.com/evoll/EInkXT-Emu/actions/runs/52422518907).
No GitHub Releases assets were changed.

The new manual `external-macos-late-release.yml` workflow accepts the
completed CircleCI pipeline ID on an exact release tag. The default is
read-only: verify the artifacts and show the proposed additions. Only an
explicit `apply=true` permits a write; the separate write job re-verifies
the manifest and checks the original tag build is terminal. It shares the
original build's tag-push concurrency group. This definition has not been
run on a real tag; it is on the isolated branch, and no release/tag has
been created or modified. Codemagic retrieval and live coordinator deployment
remain pending. Local tests: 68 external + 7 workflow contract.

## Production fallback gate

The coordinator now refuses production submission without an exact completed
GitHub release run ID. It checks the immutable tag resolution, complete run
history, explicit macOS runner-acquisition failure, absence of other unresolved
build failures, an existing base release, and actual missing macOS assets.
A successful/full existing release, ordinary push, or unconfirmed cancellation
cannot trigger external macOS compilation. The persistent SQLite ledger and
fresh free-only balance snapshot still gate a single provider. The test branch
can use explicit isolated submission; this does not enable webhook or tag
automation. The gate is offline-tested; hosted coordinator deployment and
live Codemagic are not yet verified.

Tests: 75 external CI, 7 workflow contract, 7 allocation-triage tests.

## Codemagic retrieval preparation

Current official Jenkins integration uses `https://codemagic.io/api/v3/apps/{app_id}/builds`
for API v3 submission; the request plan now uses that exact host. The
read-only downloader takes a successful build ID, requires the configured app
and workflow identity, downloads its one short-lived ZIP without forwarding
the API token, and verifies the exact ref/SHA and seven-package manifest.
Unknown metadata or storage destinations are rejected. The manual late-release
workflow accepts either provider's completed run ID. The Codemagic metadata
and actual download still require live verification; the 250 free minutes and
disabled pay-as-you-go were visible in the account, but repository configuration
was stuck loading branches. No Codemagic build was started by this checkpoint.
Tests: 79 external CI + 7 workflow contract + 7 runner triage.

## Integration checkpoint — real CircleCI package bytes

The full [read-only integration test](https://github.com/evoll/EInkXT-Emu/actions/runs/52467773054)
succeeded (79 external CI tests, 7 workflow contract tests, 7 runner triage
tests). The seven original CircleCI artifacts were retrieved from GitHub
Actions and reverified, then used in a filesystem-only simulated release.
Six missing packages were appended, one existing package preserved, an empty
starter repaired, the checksum regenerated, repeat apply performed no
writes, and tampering was rejected. The synthetic version names and manifest
were strictly temporary test fixtures, not release packages. No live release,
tag, external build, or paid usage was initiated.

Temporary CircleCI probe, one-shot dispatch, diagnosis, verification and
fixed-run integration workflows have been removed from the candidate branch.
The historical source and logs remain available at their commits/runs. The
runner probe is manual-only. The durable verification and simulated release
scripts remain. For routine regression checks use `ci-contract.yml`.
Codemagic's real API operation and durable coordinator deployment remain
unverified.


## Codemagic isolated retest — 2026-12-29

The first Codemagic API dispatch succeeded, acquired the Mac mini M2 runner
and fetched the correct revision, but failed in the Homebrew stage because
the runner's preinstalled `homebrew/autoupdate` tap redirects to
`DomT4/homebrew-autoupdate`. Build
[6b335b6cddf4d4e19cd337b1](https://codemagic.io/app/6b321ff6e6bf091fcb09dd4b/build/6b335b6cddf4d4e19cd337b1),
[GitHub monitor 52469538253](https://github.com/evoll/EInkXT-Emu/actions/runs/52469538253).
The shared installer now removes that exact retired, unused tap before its
explicit update, preserving all other taps and the existing CA repair. No
forced removal, redirect, automatic trust, or global upgrade is enabled.
Four new regression cases cover exact tap removal, preservation of unrelated
taps, and stopping on tap-list or untap failures (12 installer tests passed).
The account shows 4 of 250 free minutes used, with pay-as-you-go disabled.
The one-shot retest checks the four previous CircleCI pipelines and the
single known failed Codemagic build are terminal and does not retry POST.
The monitor marks terminal provider status independently of archive
verification. Release publication remains disabled for this test.


## Codemagic third isolated build — 2026-12-29

Second build [6b33a3ef41d073c39bbac153](https://codemagic.io/app/6b321ff6e6bf091fcb09dd4b/build/6b33a3ef41d073c39bbac153)
passed Homebrew and the pinned Rust setup, then stopped at pnpm preflight:
`ERR_PNPM_OTHER_PM_EXPECTED` (parent project configured for Yarn).
The npm log also reported skipped pnpm lifecycle scripts.
The desktop manifest now declares `packageManager: pnpm@12.5.1` matching
GitHub Actions. The shared external setup installs exactly that pnpm in a
private temporary prefix, allows scripts for the pinned pnpm only, prepends
its bin directory, and verifies the actual version in the desktop directory
before QEMU compilation. No global package-manager check is disabled.
Three mocked tests cover the provider shim, parent Yarn manifest, wrong
project pin, failed install, missing executable, and version failure.
The latest normal [build 52518097257](https://github.com/evoll/EInkXT-Emu/actions/runs/52518097257)
passed Windows, Linux (both architectures) and WASM before these changes.
The account shows 8 of 250 free minutes used with paid billing off.
The third one-shot test checks both previously failed Codemagic builds and
four terminal CircleCI pipelines before a single POST. No release changes.


## Frozen pnpm lockfile correction — 2026-12-29

The project package-manager pin introduced by 7092cd2 exposed
`ERR_PNPM_FROZEN_LOCKFILE_WITH_OUTDATED_LOCKFILE` on all normal desktop/WASM
jobs ([52526855880](https://github.com/evoll/EInkXT-Emu/actions/runs/52526855880)).
pnpm 12.5.1 adds a separate lockfile document for packageManagerDependencies.
Regenerated with the exact installed pnpm, confirmed the original application
dependency lock document is byte-for-byte unchanged, and verified a full
Linux install with `CI=true pnpm install --frozen-lockfile`. No dependency
version was changed. The contract now checks the frozen lock before heavy
builds, including explicit path triggers for the manifest and lock.
The third Codemagic run was already submitted on the prior SHA; its result
must be reconciled before another external run. This correction intentionally
does not submit any external job or modify release assets/tags.

## Codemagic build success and retrieval schema — 2026-12-29

Codemagic build `6b33b02f41d073c39bbac850` completed successfully at
revision `7092cd239d5dbdffa544e435072f4dd9aac38f12` and produced one ZIP
(94,094,960 bytes as reported by API). The original monitor failed during
transfer validation, not compilation. A separate [GET-only diagnostic](https://github.com/evoll/EInkXT-Emu/actions/runs/52570242314)
confirmed the actual v3 API schema: `workflow.id`, `commit.hash`, exact
branch, and the short-lived HTTPS path `//artifacts/<opaque>`. The
collector now verifies those identities independently of the manifest and
accepts only the narrow observed path shape, without forwarding a token.
Unrecognized redirect destinations are rejected. No new external run.
The ordinary [build 52530137418](https://github.com/evoll/EInkXT-Emu/actions/runs/52530137418)
and [contract 52530137398](https://github.com/evoll/EInkXT-Emu/actions/runs/52530137398)
passed after the frozen lockfile correction. Actual Codemagic package
transfer remains to be verified; no published release or tag changed.

## Codemagic complete build and verified transfer

The existing successful run redirected its short-lived ZIP to
`storage.googleapis.com`. The collector now accepts only a signed object
URL on that exact HTTPS host following a trusted provider URL, requiring
Google V2 or V4 signature parameters, never forwarding the API token and
rejecting further redirects from storage. [Read-only verification 52570820737](https://github.com/evoll/EInkXT-Emu/actions/runs/52570820737)
verified all seven actual packages and retained
[artifact 18164699864](https://github.com/evoll/EInkXT-Emu/actions/runs/52570820737/artifacts/18164699864)
(94,176,841 bytes; SHA-256 `bf35a739ed788586a9f37d022701d277f5b9e9bb1015fd9a58c3d45ccf960c3a`).
The known historical one-shot dispatch and readback definitions have been
removed from the candidate; no further external build was started.
The two retained verified provider package sets now feed the same isolated
late-release simulation, with no release API writes. Production coordinator
still requires deployment on a private persistent host and a fresh verified
free-only budget snapshot. No paid spending or tag/release changes authorized.

## Both-provider integration — successful

[Integration 52571022349](https://github.com/evoll/EInkXT-Emu/actions/runs/52571022349)
passed 88 external CI tests, 7 workflow contract tests and 7 allocation tests.
It independently reverified seven actual packages from CircleCI and seven
from Codemagic against their original exact revisions and manifests. For each
provider it appended six missing packages to a simulated release, preserved
an existing asset, repaired an empty starter, validated the updated checksum,
confirmed idempotency and rejected tampering. All writes targeted temporary
local fixtures. The isolated integration workflow is removed, with its logs
and run still available at the historical checkpoint. The two provider
archives remain available for the artifact retention period.

The persistent coordinator's terminal-status handling now also uses the
live Codemagic API identity checks (app, workflow, ref, commit hash) before
unlocking the shared reservation. A mismatch keeps the reservation locked;
the submit path rejects the wrong app before POST. Local targeted tests:
11 coordinator and 6 Codemagic collector tests passed. No provider dispatch,
release modification, or paid use was performed in this checkpoint.

## GitHub-backed shared reservation state

The owner selected a dedicated data-only branch `ci-state/macos` instead of
running a VPS. The initial SQLite ledger is stored in this branch, with no
credentials and no workflow definitions. `github_ledger.py` opens a temporary
copy of the exact state commit, then persists each transition using a new Git
commit with the observed parent and a **non-force** ref update. A concurrent
writer cannot advance the same state twice. A failed/uncertain ref update is
never retried: the provider POST cannot happen until the durable transition
has been acknowledged. A crash or uncertain provider POST keeps both providers
locked. Do not delete, reset, merge, or force-push the state branch. The database
contains only reservation metadata (ref, SHA, provider, IDs and outcome), not
API credentials. The latest free balance must be confirmed again after a
previous terminal run of the selected provider.

`external-macos-coordinate.yml` is manual dispatch only and defaults to a
read-only status check. Submit/reconcile require an exact release tag; submit
additionally requires the completed GitHub release run ID, fresh verified
free-only provider balances, and the existing allocation-failure gate. The
provider is selected automatically (Codemagic first, CircleCI second) but no
provider is started on ordinary branch pushes. The reserve workflow does not
publish releases. After successful terminal reconciliation, use the separate
late-release workflow for verified packages. No VPS is needed. The workflow
becomes available for routine manual dispatch after approved transfer to the
default branch; real tag dispatch and live release writes remain untested.

No automatic charged builds: if free balances or paid-overage protection are
unverified, the dispatcher refuses to submit. No budget scraping or automatic
assumption about renewal dates. The selected provider must have at least 120
minutes remaining. An unresolved POST needs manual reconciliation, not retries.

### Live state-branch test — successful

[GitHub CAS probe 52573633466](https://github.com/evoll/EInkXT-Emu/actions/runs/52573633466)
used the actual `ci-state/macos` branch with two simultaneous synthetic
reservation attempts. Exactly one succeeded; fresh independent reads
confirmed the reservation and its terminal `not-started` outcome. The state
branch is idle, with two fast-forward state commits after initialization.
The probe did not possess provider credentials, call either provider, create
a tag, or publish a release. [CI contract 52573633431](https://github.com/evoll/EInkXT-Emu/actions/runs/52573633431)
passed 94 external CI, 8 workflow contract and 7 allocation tests (109 total).
The single-use probe workflow is now removed. Keep the dedicated service
branch; it is not part of the source-branch merge. Only the implementation
on `ci/runner-modernization` is a candidate for later transfer on owner command.

## 2026-12-30 Python/TLS correction

Codemagic build 4 (6b34014c39b5d8e5a1ab7c2b, revision 9b2cefd) confirmed
Xcode 27.3, Node 26.15.1, pnpm 12.31.0 and Rust 1.101.0; QEMU configure
selected provider pyenv Python 3.12.7 without SSL and could not get qemu.qmp
from PyPI. The build failed before packaging. The durable reservation ended
with failed status, no active reservation remained.

External builds now download the exact CPython 3.15.3 standalone installation
for the host architecture, validate the published SHA-256, and test SSL,
venv/pip and verified HTTPS to PyPI before QEMU. The GitHub macOS jobs pin
Python 3.15.3 via setup-python. QEMU receives the explicit interpreter path
for both target slices. No TLS bypass is used. A real external retest is still
needed; Linux unit tests do not establish Darwin toolchain compatibility.


## 2026-12-30 Universal 2 packaging correction

Codemagic build 5 (6b3437d2f9d6b701b71a9abf, d48e700) successfully
installed Python 3.15.3 with OpenSSL 3.5.10, verified HTTPS to PyPI, built
QEMU and CLI slices, and reached Desktop staging. Apple's lipo rejected the
multi-architecture verification invocation. All three production call sites
now share the exact architecture check using lipo -archs; missing, additional
or duplicate architectures fail closed. The native preflight creates a small
Universal 2 Mach-O and rejects a thin slice before external QEMU compilation.
The real DMG and final artifact verification still require a macOS run.

## 2026-12-30 verified macOS build (Codemagic 6)

[One-shot verification 52705713219](https://github.com/evoll/EInkXT-Emu/actions/runs/52705713219)
completed successfully for da6ba4864b279f73a0abc1016f243d6f942fae41,
provider run 6b34b6ce6164454f230aab9f. Seven packages passed verification
and were uploaded with their manifest as artifact 18224391118 (94,112,898
bytes, SHA-256 ba6f1a8afbef033e077da74dbadb9adf743b0fafb11113816469a5964df42e08).
The single-use test workflow and dispatch helper are removed; the production
manual coordinator and provider configs remain. No release was published.
The parallel native build passed except Linux ARM64 Desktop, where Ubuntu
ports IPv6 connectivity failed during apt update (exit 100). A shared,
bounded APT retry helper now handles transient update/install failure; ARM64
retries prefer IPv4, with no repository or signature-policy changes. A fresh
native CI run is required. No extra external provider run is requested.
