# Submission readiness — October 25, 2026 (America/Chicago)

Latest submission-day checks, third real repair and actual rejection:
[October 26 status](submission-day-status.md). The dated history below is retained.

## Completed and evidenced

- Product MR !4 merged to main at d512bf0eab3761bcb51a4420425904e0c546ff6c.
  The public project contains the application, deployment code and MIT license.
- Cloud Build e7ba40ae-1b2b-4371-af0d-e6dd04cc7c00 built that exact source.
  Revision checkout-release-recovery-00003-ben passed all 14 zero-traffic
  candidate checks, was promoted, and passed all 14 public HTTP checks again.
  The checks were independently repeated from the Mac. The visitor challenge is
  live without sign-in. See evidence/public-release.json and
  evidence/public-demo-verification.json.
- The visitor challenge accepts custom checkout/refund inputs, rounding presets,
  eight fresh HTTP cases and downloadable results. Comparisons against a wrong
  rounding rule are explicitly browser demonstrations, not agent executions.
- Checkout: real Duo MR !2 at 49e9e9f passed private independent pipeline
  2987758148, including differential tests, 131 pricing cases and nine adversarial
  groups. See evidence/published-repair.json. The October 21 operator-driven cloud
  rollback and connected trigger history remain in evidence/connected-recovery.json.
- Refund: the canary captured 25 failures across 44 real HTTP calls to a separate
  seeded local branch. Real Duo session 10029873 produced draft MR !5 at 0cdb074f.
  Its project pipeline passed; private independent pipeline 2987875668 passed
  differential tests, 132 pricing cases and all nine adversarial groups. Public
  proof: evidence/refund-repair.json. Neither repair MR was merged or deployed.
- The refund flow is registered as private item 1019762 and enabled in Showcase
  as consumer 13160478 with a Mention trigger. The recorded refund run was started
  through the enabled catalog flow's API, using the dedicated incident branch.
- All 160 local unit tests passed. The packaged production container also passed
  all 14 HTTP release checks. These are distinct from the live CI and cloud evidence.
- The reusable verifier also demonstrates string and list targets locally; the
  controlled experiment report identifies its exact committed source. It is not
  an agent success-rate benchmark or proof of correctness.
- Historical evidence without adversarial checks cannot authorize a current
  local approval. Refreshing withdraws readiness before identity/network checks;
  policy or validator-source changes require fresh independent CI.

## Remaining owner submission work

- Record/upload the required public YouTube video under three minutes. Video was
  explicitly excluded from assistant work.
- Review the final Devpost form and submit with the actual video URL before
  October 27, 2026 at 8 AM CDT. Aim for October 26.
- Preserve the reviewed source/image and all reports until judging finishes.

## Declared limitations

Required independent merge enforcement in Showcase is unconfigured. The prior
settings-write request returned HTTP 403 and needs an authorized Maintainer plus
an actual integration. Passing private CI does not itself prevent a merge.

The cloud rollback was operator-driven. The current public product deployment
was user-approved; it did not deploy an agent repair MR. Both demonstrated agent
repairs concern deliberately seeded defects, not production outages. No broad
reliability rate, universal repair, autonomous production recovery or carbon
reduction is claimed. The additional experiments remain small pure functions.

The public image is pinned to d512bf0; later evidence-only documentation commits
do not imply the deployed runtime changed. See docs/submission.md for the draft.
