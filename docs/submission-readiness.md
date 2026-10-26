# Submission readiness (October 25, 2026)

## Verified

- Public Cloud Run checkout and dashboard are available.
- Production mutation endpoints refuse unauthenticated demo operations.
- Two real Duo repair MRs (!1 and !2) demonstrate the same seeded checkout incident; both have recorded passing project pipelines.
- A separate owner-only private project independently validated that repair
  in an ephemeral GitLab CI Docker job, including 131 pricing cases.
- Validator pipeline 2982580218 (October 24) re-validated MR !1 on the updated validator,
  including the adversarial verifier (six attacks, all passed).
- Trust layer generalised: config-driven targets (any pure function with a reference oracle),
  four shipped (money, strings, lists), a `scripts.trust` CLI, and a control-room panel;
  measured results are in evidence/trust-report.json (deterministic, not an agent benchmark).
- Owner-provided cloud output shows the private drill's named stable revision
  restored to 100% traffic and all three checkout contracts passing afterward.

- MR !2 was freshly revalidated on October 25 (Chicago time) in private pipeline
  2987758148 at trusted validator commit 79395b2. All nine adversarial groups and
  131 pricing cases passed. The current packaged evidence is evidence/published-repair.json;
  the October 21 connected report is retained separately as historical evidence.

## Source publication (done October 24)

Product MR !3 is merged. The public project's default branch `main` holds the full
application and GitLab detects the MIT license. Do not change the agent MR's target to main.

## Locally prepared improvements (October 24)

- Refund canary, dedicated Duo flow, isolated incident-branch preparation and
  branch-scoped independent CI support. A live refund run is still pending.
- Read-only incident proof timeline distinguishing operator rollback, historical
  Duo/CI evidence, current verification and the human decision.
- Executed counterexample demonstration for plausible checkout/refund fixes,
  with exact input/expected/actual values and candidate source hashes.
- Saved readiness is withdrawn on refresh; changed local verification policy or
  trusted validator source requires fresh independent CI.

## Visitor testing

The local build includes **Try it yourself**: custom checkout/refund values,
rounding presets, eight fresh HTTP cases, expected/actual/comparison amounts,
and a downloadable visitor result. Public calculation requests require no
release token; mutation routes remain disabled in production. Browser comparisons
are explicitly controlled demonstrations, not live Duo or CI verification.
Publish and recheck this build on Cloud Run before inviting judges to use it.

## Final local checks (October 25)

- All 160 unit tests passed, and all 14 checks against a fresh local server
  passed with release controls disabled. These are local results, not cloud proof.

- Historical bundles lacking adversarial evidence remain readable, but cannot
  authorize a current local approval even if an old ready flag is true.
- `scripts/verify_public_demo.py` checks the visitor UI, eight real calculation
  requests, historical proof views and disabled production mutation configuration.
  It is read-only and never probes mutation endpoints or starts a Duo/CI job.
- Candidate release verification now includes that complete visitor-demo check;
  promotion remains a separate human operation.
- The live public audit on October 25 passed checkout and production controls,
  but failed the new visitor form, script, refunds and proof views: the deployed
  image is still old. Report: artifacts/public-demo-current-cloud.json.
- Docker was unavailable on this Mac during the final audit. Final image build
  and cloud validation remain owner-run steps; see docs/finish-now.md.

## Still pending

- Required independent merge enforcement in Showcase: needs an authorized
  Maintainer/Owner and a working integration; settings-write request returned 403.
- Canary-triggered live Duo execution remains undemonstrated; the completed
  connected run used the operator-captured cloud drill. The refund flow is prepared
  but its live Duo run remains pending.
- Final check that the saved AI Catalog flow version matches the repo definition.
- Owner-provided public YouTube video (explicitly excluded from current work).
- Actual Devpost form review/submission. Do not submit without its required video.

Use docs/submission.md as the description draft. Claim only demonstrated stages.
Do not claim an autonomous production rollback, universal defect repair,
protected required checks, or a measured general agent success rate.
