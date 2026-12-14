# Stage 34.26 — Restore QMI8658 shake controls

Date: 2026-12-14

## Changes

- Restored the two hold controls, Shake ← and Shake →, for X4 Classic and X4 Pro in desktop and browser interfaces.
- Pointer release, cancellation, focus loss, reset and stop return the QMI8658 `shake` property to `none`.
- X4 Classic Up and Down remain mapped to GPIO0 and GPIO7, respectively.

## Validation

- The existing QMI8658 register-model test covers both injected directions and range scaling.
- A QMP smoke run on the local QEMU build set `/machine/qmi8658.shake` to `left`, read back `left`, then restored and read back `none`.
- The same smoke check could not validate X4 Pro against the local `g8fafc4aa` binary because that older build does not expose `/machine/qmi8658`; current source adds QMI8658 to the X4 Pro profile, and the PR build is compiling that source.
- Frontend and native desktop build checks are running in GitHub Actions for PR #8.

## Follow-up

- Keep the shake injection limited to boards that expose the QMI8658 device.
- Check responsive layout and pointer-release behavior in the built desktop and browser interfaces.
