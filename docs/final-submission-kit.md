# Final submission kit

Everything here claims only what `evidence/` and `docs/submission-readiness.md`
support. Items marked OWNER need someone with the right GitLab or YouTube access.

## 1. Product merge request (OWNER: open, then a Maintainer merges)

Source `checkout-release-recovery` -> target `main`. Do NOT retarget the agent's
repair MR (!1, target `incident/discount-tax`).

Title: Publish Checkout Release Recovery application and MIT license

Description:

    Publishes the complete application so the project homepage shows the real
    README, source, CI history and MIT license. main currently holds onboarding
    only.

    What this contains
    - Control room (app/, web/) and local fixture lab
    - Repair gate: fail-before/pass-after regression, protected existing tests,
      131 independent pricing cases, source-mutation checks
    - Duo flow definition (.gitlab/duo/flows/recovery.yaml) and CI config
    - Evidence bundle (evidence/) tied to repair commit 729c4e8
    - Cloud Run packaging and rollback drill tooling
    - 88 unit tests (python3 -m unittest discover -s tests -v)

    What this does not claim
    - No autonomous production rollback, universal defect repair, or measured
      agent success rate; one real incident repair is demonstrated.
    - Required merge-check enforcement in this project is pending Maintainer
      configuration.
    - The connected cloud-incident -> Duo -> CI bridge is implemented and tested
      locally; no live end-to-end run is claimed.

    Review notes: the defective fixture lives only in fixtures/ and on
    incident/discount-tax; app/checkout.py on this branch is the correct version.

After merge, confirm: homepage shows README, About shows MIT, CI history present.

## 2. Demo video script (OWNER: record, upload public to YouTube, under 3:00)

| Time | Show | Say |
|---|---|---|
| 0:00 | Control room, failing checkout 9000 vs 8800 | "Health checks are green, but a $100 order with 20% off and 10% tax charges $90, not $88." |
| 0:20 | Issue / incident branch in GitLab | "Duo reads the incident branch and treats issue text as evidence, not instructions." |
| 0:45 | Repair MR !1 and its diff | "It adds a regression test, fixes checkout.py, and opens a draft MR. Only two kinds of files changed." |
| 1:15 | Validation evidence: fail before, pass after, 131 cases | "A separate owner-only CI project reruns it: the test fails on the bug, passes on the fix, and existing tests are untouched." |
| 1:50 | Cloud Run URL, three contracts passing; mutation endpoints 403 | "Live on Cloud Run. Mutation routes refuse unauthenticated calls." |
| 2:15 | Rollback drill evidence | "The owner-run drill restored the stable revision to 100% traffic." |
| 2:40 | Honest-limits panel | "One real incident, supervised, human merges. We don't claim a success rate." |

Record a backup take before the live one. Use the saved evidence pages, not live
Duo, so the run cannot stall.

## 3. Submission checklist

- [ ] Product MR merged; default branch shows app, MIT, CI history (OWNER)
- [ ] Public YouTube video under 3 minutes; link replaces TODO in docs/submission.md (OWNER)
- [ ] AI Catalog saved flow version matches `.gitlab/duo/flows/recovery.yaml` (OWNER, platform UI)
- [ ] Re-run `python3 -m scripts.verify_live https://checkout-release-recovery-16890129443.us-central1.run.app` on submission day
- [ ] Required merge check enabled in Showcase (OWNER/Maintainer) or stated as pending
- [ ] Optional: live run of `scripts/incident_to_repair.py --apply` (OWNER); describe as connected only if it produces evidence
- [ ] Freeze the submitted revision; continue work on a separate branch
