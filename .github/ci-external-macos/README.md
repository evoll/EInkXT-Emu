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
