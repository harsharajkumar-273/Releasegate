# Draft submission — update before submitting

Name: Checkout Release Recovery
Path: A, Start Fresh
Autonomy: Supervised

## Problem and audience
Small SaaS teams can pass unit tests and health checks while shipping an
incorrect checkout charge. A missing interaction between discount and tax is a
concrete example. Developers need an agent that repairs the failure with evidence
rather than a confident explanation alone.

## Working implementation
GitLab Duo investigates the dedicated incident branch, adds a regression test,
records it failing, fixes checkout arithmetic, pushes a separate branch, and
opens a draft repair MR. Independent Docker validation, also executed in a
separate owner-only private GitLab CI project, uses fresh read-only
checkouts, checks fail-before/pass-after, preserves existing tests, and evaluates
131 pricing cases using a separate oracle. Source fingerprints and Git SHAs bind
the report to the published candidate. A responsive control room displays the
MR, pipeline, gates, downloadable evidence and a local human review receipt.

## Evidence links
Repository branch: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/tree/checkout-release-recovery
Repair MR: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/1
Passing repair pipeline: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2945208887
Video: TODO — actual public YouTube video under 3 minutes.
Cloud deployment: https://checkout-release-recovery-16890129443.us-central1.run.app
Public HTTP verification passed on October 21, 2026: all three checkout contracts,
dashboard/assets/evidence served, release/review/verification mutations refused.

## Honest limits
The local simulation does not itself invoke Duo, deploy, or route cloud traffic.
One real agent repair has been demonstrated; no broad success-rate claim is made.
The independent private-project CI job passes; required merge-check enforcement
in Showcase is pending administrator configuration (the account receives HTTP 403).
Human review does not automatically merge or promote. No carbon-reduction claim.

## Finish before submission
- Record and review the actual demo video.
- Publish the full app branch to the project default branch; main currently contains only onboarding and GitLab detects no license. Confirm MIT detection and CI history afterward.
- Recheck the public Cloud Run URL before submission; retain the deployment source and verification report.
- Confirm the final saved AI Catalog flow version matches the repo definition.
- Freeze the submitted revision and preserve evidence; keep continued work separate.

A new operator bridge connects a captured cloud incident to a fresh Duo MR and
independent CI. It is implemented and locally tested, but must not be described
as a demonstrated connected workflow until an actual run produces evidence.
See docs/connected-recovery.md for the owner-run steps.
