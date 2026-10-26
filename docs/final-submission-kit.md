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

The final non-money sequence is now evidenced too: real Duo MR !9 was rejected,
then separate MR !10 passed independent Docker verification with 131 function
cases and nine adversarial groups. See evidence/duo-rejection.json and
evidence/slug-repair.json. Preserve the rejected candidate unchanged.

## 2. Demo video script (OWNER: record, upload public to YouTube, under 3:00)

Record a walkthrough of the **completed, dated runs**. Do not describe the
recording as a new live Duo execution. Keep the total at approximately 2:45.

| Time | Show | Suggested narration |
|---|---|---|
| 0:00–0:20 | Public challenge: checkout 10000 / 20 / 10 | "A green pipeline can still ship the wrong price. Our seeded bug charged $90 where the business rule requires $88. This live calculator now returns $88." |
| 0:20–0:45 | Checkout MR !2, changed files and diff | "GitLab Duo investigated the defective branch, added a regression, fixed the function and opened this draft repair. Here is the actual output of the recorded run." |
| 0:45–1:15 | evidence/published-repair.json | "Separate owner-controlled CI checks the exact commit. The regression fails before and passes after. Fresh read-only stages preserve the source. It passed 131 pricing cases and nine adversarial groups." |
| 1:15–1:45 | Real rejected slug MR !9 and evidence/duo-rejection.json | "Here is a real Duo patch that fixed its reported example and still lost a character on a leading-space input. Independent CI rejected the exact commit. A second Duo attempt passed 131 independent function cases. This is why passing one regression is insufficient." |
| 1:45–2:15 | Challenge: refund 1 / 1 / 2; wrong-rounding comparison; fresh cases | "You can test it yourself without signing in. Half a cent rounds up to one. A plausible alternative rounding rule gets it wrong. Change the values, run fresh HTTP checks and download your results." |
| 2:15–2:35 | Product release evidence and cloud incident history | "The public product runs on Cloud Run. We separately demonstrated an operator-run revision rollback. Those cloud actions are distinct from the agent repair flows." |
| 2:35–2:45 | Both draft MRs / evidence | "The result is reviewable repairs with independent challenges. Required merge enforcement is still unconfigured; neither repair is deployed. The evidence makes that boundary visible." |

Use readable zoom and dwell on the exact fields being described. Avoid scrolling
through logs at speed. Do not show tokens, terminal credentials or private account
screens. No copyrighted music or third-party branding overlays. Follow the
organizer's video rules when selecting the final frames. Upload publicly to
YouTube and check playback while signed out.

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
