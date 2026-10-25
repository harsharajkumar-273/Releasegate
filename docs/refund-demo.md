# Second incident: refund rounding

Prepared locally; no live refund Duo run is claimed yet. This is a second defect,
not a second replay of the checkout defect. A $100 payment with one of three days
used must refund 6667 cents. The seeded implementation truncates to 6666.

## 1. Publish the prepared application and validator changes

Commit the reviewed changes on your application feature branch and push that branch.
The separate checkout in `artifacts/checkout-repair-validator` already has the
updated seven verification modules prepared locally. Commit and push its protected
main using your existing owner credentials. It now selects checkout or refund
from the MR's allowlisted incident target branch; CI inputs remain only `mr_iid`.
Keep all seven modules on the trusted side. Do not copy candidate code or agents
into the validator project. No CI has been triggered by this preparation.

## 2. Prepare and publish an isolated defective source branch

Run from the Mac application checkout, after committing all prepared changes:

    python3 scripts/prepare_refund_incident.py
    python3 scripts/prepare_refund_incident.py --apply
    git push origin incident/refund-rounding

The first command is a plan. The second creates a separate LOCAL worktree at
`artifacts/refund-incident-source`, based on the committed application. It changes
only app/refund.py and that branch's AGENTS.md and commits the seeded defect.
It refuses dirty source, existing branches or an existing worktree; never deletes,
resets or overwrites them. The branch policy permits the repair agent to edit
app/refund.py and add regressions only. The application checkout remains correct.

## 3. Enable the separate Duo flow

In GitLab AI → Flows, create **Refund Release Recovery** using the complete contents
of `.gitlab/duo/flows/refund-recovery.yaml`. Enable it for Showcase with a Mention
trigger. Copy its actual service-account username (without @). Do not reuse the
Checkout Release Recovery account: that flow targets the other incident branch.
The YAML is prepared, not platform-validated; check that GitLab accepts it and
that the saved version matches the file. The investigator reads fixed issue #2.

## 4. Capture a real local HTTP failure

In a second Mac terminal:

    cd /Users/harsharajkumar/Downloads/gitlab/artifacts/refund-incident-source
    HOST=127.0.0.1 PORT=8081 ALLOW_DEMO_RELEASES=0 python3 -m app.server

Leave that terminal running. In the original application checkout:

    python3 -m scripts.canary http://127.0.0.1:8081 --target refund --output artifacts/refund-incident.json

Exit code 2 means the canary captured a failure. Inspect the numeric amounts.
This is real HTTP observation against a seeded LOCAL service, not cloud production.
Stop if this instead reports a connection error or an unexpected defect.

## 5. Trigger Duo and independent CI

Preview first:

    python3 scripts/incident_to_repair.py --incident artifacts/refund-incident.json --output artifacts/refund-connected.json

Then use the actual enabled refund flow account, replacing REFUND_FLOW_USERNAME:

    python3 scripts/incident_to_repair.py --incident artifacts/refund-incident.json --output artifacts/refund-connected.json --agent REFUND_FLOW_USERNAME --apply

The bridge posts to issue #2, reuses its event marker on resume, waits for a new
refund MR and passing MR CI, then starts private validation using that MR number.
The validator independently infers refund policy from incident/refund-rounding,
permits app/refund.py and new regressions only, and challenges the result with its
own oracle and adversarial cases. A checkout evidence artifact cannot satisfy it.
A successful bridge run refreshes local `artifacts/evidence.json`; final status
is awaiting_human_review. It never merges, deploys or changes IAM.

Preserve the report and actual MR/CI URLs before documenting a successful run.
No success is claimed here until that evidence exists. Stop after the flow's
maximum two failed repairs. Do not delete checkpoints to force another repair.

## Rejection demonstration

`python3 scripts/build_rejection_demo.py` executes repository-prepared patches
locally and refreshes evidence/rejection-demo.json. Both plausible rounding patches
pass their incident example, yet adversarial boundary checks find:

- Checkout: inputs [1, 50, 0], expected 1 cent, actual 0.
- Refund: inputs [1, 1, 2], expected 1 cent, actual 0.

The correct implementations survive the same challenges. These are actual
captured counterexamples from a controlled experiment, not agent reliability
measurements or proof of correctness. Source hashes and a fixed adversarial seed
are retained. Passing this demonstration alone does not qualify a real MR for approval.
