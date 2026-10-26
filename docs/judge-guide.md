# Evaluate Checkout Release Recovery in two minutes

A passing pipeline can ship the wrong price. Duo proposes a repair; an independent
verifier challenges it before a human reviews the result.

## 1. Try your own input (40 seconds)

Open [the public challenge](https://checkout-release-recovery-16890129443.us-central1.run.app/#challenge).
No account, credentials or installation is required.

1. Select checkout. Enter subtotal **10000 cents**, discount **20%**, tax **10%**.
   The running service should return **8800 cents**. The seeded incident charged 9000.
2. Select refund. Enter amount paid **1 cent**, days used **1**, total days **2**.
   Half a cent rounds up to **1 cent**. The deliberately wrong browser rounding
   example gives 0; it is explicitly a demonstration, not a deployed faulty release.
3. Change the inputs yourself or choose **Try 8 fresh cases**. Download the result
   receipt. Actual values come from fresh HTTP requests; expected values come
   from separate BigInt arithmetic in the browser.

This tests the published calculators, not a new Duo execution. Downloaded visitor
receipts are synthetic test results, not signed attestations or agent-run evidence.

## 2. Inspect actual agent output (40 seconds)

Open [checkout MR !2](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/2)
and [refund MR !5](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/5).
Each diff contains the relevant application function and new regression tests.
Both are draft repairs against dedicated defective branches.

[The refund agent session](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/automate/agent-sessions/10029873)
is an additional trace for accounts with platform access. Public MRs and evidence
remain available without access to the private validator.

## 3. Inspect the trust boundary (40 seconds)

| Evidence | What to inspect |
|---|---|
| [Checkout snapshot](../evidence/published-repair.json) | MR head `49e9e9f`, Docker backend, fail-before/pass-after, source unchanged, 131 pricing cases, nine adversarial groups |
| [Refund snapshot](../evidence/refund-repair.json) | MR head `0cdb074f`, same isolation checks, 132 pricing cases, nine adversarial groups |
| [Rejected plausible fixes](../evidence/rejection-demo.json) | A patch can fix the incident and still fail on a half-cent boundary; controlled experiments, not additional Duo runs |
| [Product release](../evidence/public-release.json) | Exact source, immutable image, named revision and operator-approved promotion |
| [Public HTTP verification](../evidence/public-demo-verification.json) | Fourteen checks of the published visitor experience |

Independent validation executes outside the agent's project, using fresh read-only
Docker mounts and trusted policy. Public JSON is a dated evidence snapshot, not a
live private CI feed. Finite tests and a reference oracle do not prove correctness.

The deliberately broken baseline has a failed pipeline. That is the before-fix
control; compare it with the repaired MR's passing pipeline.

## The demonstrated stopping point

Incident → real Duo repair MR → separate independent CI → human review.
Neither repair MR has been merged or deployed. Required remote merge enforcement
is unconfigured. The cloud rollback drill and public product deployment were
operator actions. Two seeded incidents demonstrate the workflow; they do not
establish an agent success rate.
