# Submission readiness (October 21, 2026)

## Verified

- Public Cloud Run checkout and dashboard are available.
- Production mutation endpoints refuse unauthenticated demo operations.
- One real Duo repair MR exists with a passing project pipeline.
- A separate owner-only private project independently validated that repair
  in an ephemeral GitLab CI Docker job, including 131 pricing cases.
- Owner-provided cloud output shows the private drill's named stable revision
  restored to 100% traffic and all three checkout contracts passing afterward.

## Required source publication

Public API inspection on October 21 showed:
- Project visibility: public.
- Default branch: main.
- Default branch files: README.md only.
- GitLab detected license: none.

The complete application and MIT LICENSE are on checkout-release-recovery.
Before submission, create a PRODUCT merge request from checkout-release-recovery
to main (separate from the agent's repair MR targeting incident/discount-tax).
Review the full change and have an authorized person merge it, or have a
Maintainer choose the complete application branch as the default branch.
Then confirm the homepage shows the app README, source, CI history and MIT
license in About. Do not change the agent MR's target to main.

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
