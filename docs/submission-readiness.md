# Submission readiness (October 21, 2026)

## Verified

- Public Cloud Run checkout and dashboard are available.
- Production mutation endpoints refuse unauthenticated demo operations.
- One real Duo repair MR exists with a passing project pipeline.
- A separate owner-only private project independently validated that repair
  in an ephemeral GitLab CI Docker job, including 131 pricing cases.
- Validator pipeline 2982580218 (October 24) re-validated MR !1 on the updated validator,
  including the adversarial verifier (six attacks, all passed).
- Trust layer generalised: config-driven targets (any pure function with a reference oracle),
  four shipped (money, strings, lists), a `scripts.trust` CLI, and a control-room panel;
  measured results are in evidence/trust-report.json (deterministic, not an agent benchmark).
- Owner-provided cloud output shows the private drill's named stable revision
  restored to 100% traffic and all three checkout contracts passing afterward.

## Source publication (done October 24)

Product MR !3 is merged. The public project's default branch `main` holds the full
application and GitLab detects the MIT license. Do not change the agent MR's target to main.

## Still pending

- Required independent merge enforcement in Showcase: needs an authorized
  Maintainer/Owner and a working integration; settings-write request returned 403.
- A fresh run of the new connected incident bridge: code and tests are prepared,
  but this is not yet live end-to-end evidence. See docs/connected-recovery.md.
- Final check that the saved AI Catalog flow version matches the repo definition.
- Owner-provided public YouTube video (explicitly excluded from current work).
- Actual Devpost form review/submission. Do not submit without its required video.

Use docs/submission.md as the description draft. Claim only demonstrated stages.
Do not claim an autonomous production rollback, universal defect repair,
protected required checks, or a measured general agent success rate.
