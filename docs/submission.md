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
Repository branch: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/tree/main
Repair MR: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/2
Passing repair pipeline: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2970725189
Video: TODO — actual public YouTube video under 3 minutes.
Cloud deployment: https://checkout-release-recovery-16890129443.us-central1.run.app
Public HTTP verification passed on October 21, 2026: all three checkout contracts,
dashboard/assets/evidence served, release/review/verification mutations refused.

## Honest limits
The local simulation does not itself invoke Duo, deploy, or route cloud traffic.
Two Duo repair MRs demonstrate the same seeded checkout incident; no broad success-rate claim is made.
The independent private-project CI job passes; required merge-check enforcement
in Showcase is pending administrator configuration (the account receives HTTP 403).
Human review does not automatically merge or promote. No carbon-reduction claim.

## Finish before submission
- Record and review the actual demo video.
- Product MR !3 published the app and MIT license on main on October 24. Publish and verify subsequent feature changes before freezing the submission.
- Recheck the public Cloud Run URL before submission; retain the deployment source and verification report.
- Confirm the final saved AI Catalog flow version matches the repo definition.
- Freeze the submitted revision and preserve evidence; keep continued work separate.

The operator bridge completed a connected run on October 21: captured cloud
incident -> Duo MR !2 (`49e9e9f`) -> private CI pipeline 2970745769 -> human review.
See evidence/connected-recovery.json. That historical run predates adversarial checks. Fresh independent pipeline
2987758148 revalidated MR !2 on October 25 with all nine adversarial groups passing;
see evidence/published-repair.json. The cloud rollback was
operator-driven, and the reusable verifier's other targets are local experiments.
See docs/connected-recovery.md for owner-run steps.
