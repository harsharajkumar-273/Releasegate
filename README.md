# Release recovery lab

Catch incorrect checkout outcomes even when health checks and basic tests pass.
Restore the working local revision and capture evidence for a GitLab Duo repair.
This is the first local milestone, not a finished hackathon submission.

## Run

Requires Python 3.10+; no dependencies.

```sh
ALLOW_DEMO_RELEASES=1 python3 -m app.server
```

Open http://127.0.0.1:8080. Run the faulty release, inspect the 9000 vs 8800 cent
failure, and check the restored checkout. Healthy and missing-evidence scenarios
show when the controller retains or holds a release. All amounts are synthetic;
there is no payment integration.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/evaluate.py
python3 -m scripts.verify_live http://127.0.0.1:8080
```

`artifacts/evaluation.json` records deterministic controller checks, not agent
evaluations. UI labels distinguish local routing from cloud execution.
Demo release controls are disabled by default; enable only for a local session.

## GitLab next steps

1. Complete https://contributors.gitlab.com/transcend-hackathon onboarding.
2. Push this repository to the provisioned project and run its CI pipeline.
3. In the AI Catalog register `.gitlab/duo/flows/recovery.yaml` as a custom flow;
   enable it for the project and configure an issue mention trigger.
4. Configure flow execution with Python available and without deployment secrets.
5. Exercise investigation/repair on a real defective branch and capture session
   and MR evidence. The current flow configuration is not yet platform-tested.
6. Add Google Cloud revision deployment and independent acceptance jobs, then
   protect verification policy and production approval in GitLab settings.

See docs/architecture.md for implementation boundaries and planned controls.

## Incident handoff and differential repair gate

After a faulty release, download incident JSON from the UI. Replay the captured
failure with `python3 -m scripts.reproduce_incident incident-1.json`.

For two trusted local checkouts of the same project, validate a proposed repair:

```sh
python3 scripts/validate_repair.py --baseline /path/to/defective-checkout --candidate /path/to/repair-checkout
```

The candidate may change only `app/checkout.py` and add Python files under
`tests/regressions/`. Existing tests, contracts, and infrastructure remain
protected by comparison. A new regression must produce an assertion failure on
the baseline and pass on the candidate; existing tests and baseline acceptance
contracts must pass on the candidate. Results go to artifacts/repair-validation.json.

This executes Python from the supplied checkouts. It is for trusted local inputs,
not a sandbox for hostile code. Run external repair submissions in credential-free,
network-restricted disposable runners. CI must obtain the validation script and
baseline contracts from a protected source, not the repair branch. Local incident
reproduction uses the seeded calculator; real commit-based reproduction remains
part of the GitLab integration milestone.

## Persistent local evidence

The server saves revision state, incidents, timeline events, and processed event
IDs to `artifacts/state.sqlite3`. Restarting the server preserves this evidence.
Set `STATE_DB` to choose another writable location. Releases commit their state
in one SQLite transaction; failed writes roll back, and controllers sharing the
same database serialize duplicate events. This is local disk persistence, not a
cloud persistence solution. Cloud Run containers need an external shared store;
their writable filesystem is not durable across instance replacement.


## Deployment preparation

See deployment/README.md for the Cloud Run candidate-verification script and
protected validation template. These are prepared tooling, not a live deployment
or a configured protected CI gate. Repair validator CLI defaults to Docker;
use --backend local only for trusted developer checkouts. Cloud release commands
require a Cloud project, billing, authenticated gcloud, and a stable service.
