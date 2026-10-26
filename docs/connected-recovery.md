# Connected recovery: owner-run steps

A connected cloud-incident-to-Duo-to-CI run completed on October 21, 2026:
Duo published MR !2 at `49e9e9f`, and independent validator pipeline 2970745769
verified fail-before/pass-after and 131 pricing cases. The captured historical
result is in `evidence/connected-recovery.json`. It predates adversarial validation;
it was revalidated on October 25 in private pipeline 2987758148 at trusted commit
79395b2. All nine adversarial groups passed; see evidence/published-repair.json.
The manual cloud rollback drill was performed by the owner; do not present
those commands as agent-driven recovery.

## 1. Publish the prepared source

From the Mac workspace, push the app branch and the separate validator main.
The private validator must have the updated scripts AND its mr_iid input in
.gitlab-ci.yml. Its CI source stays separate from the candidate project.

## 2. Export existing real cloud evidence

In the existing Cloud Shell checkout, update the application branch:

    git pull --ff-only
    python3 scripts/export_cloud_incident.py

This reads artifacts/drill-fault.json, artifacts/drill-restored.json and live
cloud metadata for checkout-recovery-drill-01. It checks fixed contract flags
against observed numeric amounts, all restored contracts, 100% named stable
routing, and distinct immutable image digests. Output: artifacts/cloud-incident.json.
It does not mutate routing, deploy, grant IAM, or claim that the local historical
files are independently attested. The cloud CLI must already be authenticated.

Download cloud-incident.json to the Mac. Place it in the workspace's artifacts
folder. Do not transfer credentials, identity tokens, or full account settings.

For a new controlled drill, scripts/cloud_rollback_drill.py prints a read-only
plan by default. --apply builds two images and creates a NEW private service,
serves a known defect there, verifies it, and restores named stable traffic.
It refuses the public demo service and existing drill names. This automated
operator drill is tested with stubs; a live run of that script is still pending.
The retained private service scales to zero, but build/image/service charges can
apply. Cleanup is a separate owner action after preserving evidence.

## 2b. Alternative trigger: a semantic canary incident

`python3 -m scripts.canary SERVICE_URL --max-runs 10` writes
`artifacts/canary-incident.json` when live checkout returns wrong amounts. Pass it to
step 3 with `--incident artifacts/canary-incident.json`. Tested with stubs only. The
validator project must have the updated scripts (adversarial stage) before `--apply`.

## 3. Preview the agent request, then explicitly start it

On the Mac (which already has GitLab HTTPS credentials):

    python3 scripts/incident_to_repair.py --incident artifacts/cloud-incident.json

The default is a read-only preview and does not access GitLab credentials. Then:

    python3 scripts/incident_to_repair.py --incident artifacts/cloud-incident.json --apply

--apply posts an owner-authorized mention on fixed issue #2, triggering the
configured Checkout Release Recovery flow. This is the same known discount/tax
incident branch, not a general-purpose incident responder. Incident text is
sanitized down to validated identifiers and numeric facts. The flow must still
be enabled in the AI Catalog with its Mention trigger; a repository file alone
does not register a flow.

The bridge checks private-project membership (owner only), protected validator
main, and owner identity. It waits for a NEW draft MR with the incident marker in
its title, waits for that MR's pipeline, triggers private validator main with
the validated mr_iid input, and retrieves its successful artifacts. It rejects a changed candidate
SHA, wrong target, stale or mismatched evidence, or failed validation.
Only one local process may operate on a given output state file. Checkpoints
and an owner-note search avoid repeating the mention after an interruption.
Resuming always re-fetches the current MR and CI artifact. Changes to the local
verification policy or protected validator main invalidate the cached pipeline
and start fresh independent CI without another Duo mention. Cached readiness
is withdrawn before rechecking, and failures leave the dashboard ineligible.
An unchanged policy may reuse its pipeline only after fresh artifact checks.
If any phase times out, inspect the actual GitLab session before resuming; do
not blindly start another repair. Agent repairs retain the two-attempt limit.

## 4. Human decision

On success the bridge writes artifacts/connected-recovery.json and atomically
refreshes artifacts/evidence.json for the local dashboard. The dashboard shows
the actual MR number and independent CI provenance. Final state is
awaiting_human_review. It does NOT merge, approve a GitLab MR, deploy a repair,
or change IAM. The public dashboard remains a dated read-only snapshot until
its reviewed image is rebuilt and deployed separately.

Required Showcase merge enforcement is still NOT configured (settings-write
API returned HTTP 403). The independent CI job and human review do not replace
a required status check or independently controlled pipeline execution policy.
