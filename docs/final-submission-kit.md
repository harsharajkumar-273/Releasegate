# Final submission kit

Everything here claims only what `evidence/` and `docs/submission-readiness.md`
support. Items marked OWNER need someone with the right GitLab or YouTube access.
Start with [the owner finish guide](finish-now.md) for publication and cloud commands.

## 1. Source publication

Product MR !3 published the initial application and MIT license. Product MR !4
subsequently published the complete visitor experience and updated verifier on
main at d512bf0. The reviewed product is deployed and all 14 public checks pass.
Do not retarget repair MRs !1 or !2 away from incident/discount-tax.

The connected run produced MR !2 at 49e9e9f and independent validator pipeline
2970745769 on October 21. Historical evidence: evidence/connected-recovery.json.
It covers fail-before/pass-after and 131 pricing cases, not adversarial validation.
The newer adversarial run recorded for MR !1 is a separate validation event.
MR !2 has now passed current-policy validation in private pipeline 2987758148
on October 25; evidence/published-repair.json contains that fresh result.

No automatic merge, repair deployment, universal repair capability, or general
agent success rate is claimed. Required merge enforcement still needs a Maintainer.
Run the complete unit suite before submission; report its actual result rather
than a fixed historical test count.

Refund MR !5 now provides a second real agent example with independent pipeline
2987875668, 132 pricing cases and nine passing adversarial groups. Its public
snapshot is evidence/refund-repair.json. Do not present the controlled patch
comparison experiments as live agent outputs.

## 2. Demo video script (OWNER: record, upload public to YouTube, under 3:00)

| Time | Show | Say |
|---|---|---|
| 0:00 | Control room, failing checkout 9000 vs 8800 | "Health checks are green, but a $100 order with 20% off and 10% tax charges $90, not $88." |
| 0:20 | Issue / incident branch in GitLab | "Duo reads the incident branch and treats issue text as evidence, not instructions." |
| 0:45 | Repair MR !2 and its diff | "It adds a regression test, fixes checkout.py, and opens a draft MR. Only two kinds of files changed." |
| 1:15 | Validation evidence: fail before, pass after, 131 cases | "A separate owner-only CI project reruns it: the test fails on the bug, passes on the fix, and existing tests are untouched." |
| 1:50 | Cloud Run URL, three contracts passing; mutation endpoints 403 | "Live on Cloud Run. Mutation routes refuse unauthenticated calls." |
| 2:15 | Rollback drill evidence | "The owner-run drill restored the stable revision to 100% traffic." |
| 2:40 | Honest-limits panel | "One real incident, supervised, human merges. We don't claim a success rate." |

Record a backup take before the live one. Use the saved evidence pages, not live
Duo, so the run cannot stall.

## 3. Submission checklist

- [x] Product MR !3 merged; application and MIT published on main
- [x] Product MR !4 merged; visitor experience publicly deployed and verified
- [ ] Public YouTube video under 3 minutes; link replaces TODO in docs/submission.md (OWNER)
- [x] Refund catalog flow matches the repository; checkout clarification synchronized separately
- [x] All 14 post-promotion public checks passed with scripts/verify_public_demo.py
- [ ] Recheck the public demo on submission day
- [ ] Required merge check enabled in Showcase (OWNER/Maintainer) or stated as pending
- [x] Connected cloud incident -> Duo MR !2 -> independent CI run captured (October 21)
- [x] MR !2 revalidated with the current adversarial policy (pipeline 2987758148)
- [ ] Freeze the submitted revision; continue work on a separate branch
