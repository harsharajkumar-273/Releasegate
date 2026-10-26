# Submission draft — replace the video placeholder before submitting

Name: Checkout Release Recovery
Path: A, Start Fresh
Autonomy: Supervised

Tagline: Green CI can hide a wrong price. Challenge the repair before trusting it.

## What it does

A green pipeline can still ship the wrong business result. Checkout Release
Recovery detects semantic failures, asks GitLab Duo to propose a narrowly scoped
repair, and independently challenges that repair before a human reviews it.

For small SaaS teams, the problem is concrete: applying discount and tax to the
same subtotal charges $90 instead of $88 on a $100 order with 20% off and 10% tax.
A second example under-refunds a customer by truncating a fractional cent.

## What we built with GitLab

Three custom Duo flows investigate dedicated incident branches, add regressions,
fix the relevant function and publish draft MRs. The third target is a URL slug
normalizer, extending the demonstrated agent work beyond money arithmetic. Repair agents are instructed to
stop after two failed attempts and never merge or deploy. An independent owner-only
CI project checks the actual MR base/head in fresh read-only Docker stages,
preserves existing tests and contracts, and binds evidence to source fingerprints
and Git SHAs. Its target policy comes from the trusted project, not the repair.

Fail-before/pass-after is necessary but insufficient. The adversarial verifier
adds rounding boundaries, fresh random cases, neighboring inputs, mathematical
relations and a static scan for known-answer shortcuts or environment probing.
The reusable engine supports protected JSON target configurations; money,
strings and lists are demonstrated. These experiments are not an agent benchmark.

The Cloud Run control room shows the dated evidence and human decision boundary.
Judges can enter their own checkout/refund values, run fresh HTTP checks, compare
expected and actual amounts, expose a deliberately wrong rounding policy, and
download their test results without signing in. This interaction invokes the
running calculators; it does not trigger an agent or mutate a release.

## Why this approach matters

The key failure mode is a repair that satisfies the reported example but remains
wrong elsewhere. In a controlled rounding experiment, a plausible patch returns
8800 for the original checkout incident, yet returns 0 instead of 1 for a
one-cent subtotal with a 50% discount. The independent verifier rejects it.
This is a reproducible counterexample, not an additional agent run or a claimed
reliability rate. Judges can explore the same rounding boundary in the public
challenge and inspect evidence/rejection-demo.json.

## Real rejection evidence

The gate also rejected an actual Duo candidate on a non-money function. Slug MR !9
fixes `slugify("Hello World",6)` but returns `"hell"` instead of `"hello"` for
`slugify(" Hello World",5)`. The exact published commit passed its new incident
regression and still failed existing tests and independent comparisons in private
Docker CI pipeline 2991000531. A separate isolated Docker probe reproduced that
counterexample. The rejected MR remains unchanged. See evidence/duo-rejection.json.

A second and final Duo attempt produced separate MR !10 at cebd85d. Independent
Docker CI pipeline 2991035435 passed 131 function cases and all nine adversarial
groups. Its accepted scope is examples/slugify.py and new regression tests only.
See evidence/slug-repair.json. The two-attempt sequence demonstrates rejection
and correction without changing tests or bypassing the failed candidate.

## Demonstrated results

- Checkout Duo MR !2 passed private CI pipeline 2991006544: regression fails on
  the defective baseline, passes on the repair, existing tests remain intact,
  131 pricing cases and nine adversarial groups pass.
- Refund Duo MR !5 passed private CI pipeline 2991006619: a separate local HTTP
  canary incident led to a real agent repair; 132 pricing cases and all nine
  adversarial groups passed independent validation.
- The product image was built from main commit d512bf0, verified as a zero-traffic
  candidate, then promoted by an operator under user approval. All 14 public HTTP
  release checks passed afterward. A previous private cloud drill demonstrated
  a real named-revision rollback, operated separately from the agent flows.
- 162 local tests passed. Production mutation controls are disabled.
- An hourly GitLab canary is active. Its first scheduled job passed 55 fresh
  semantic HTTP probes; the timestamped report is evidence/live-canary.json.

## Links

Public demo: https://checkout-release-recovery-16890129443.us-central1.run.app/#challenge
Judge walkthrough: docs/judge-guide.md (linked from the repository README)
Repository: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase
Checkout repair: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/2
Refund repair: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/5
Slug repair: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/10
Real rejected candidate: https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/9
Video: TODO — actual public YouTube video under three minutes.

Public evidence files: evidence/published-repair.json, evidence/refund-repair.json,
evidence/public-release.json and evidence/public-demo-verification.json. Private
CI jobs are owner-only; the public snapshots expose their relevant results.

## Honest limits

These are seeded defect demonstrations, not a general success-rate claim.
Additional string/list comparison experiments remain local controlled experiments,
separate from the real slug Duo repair. A wrong reference
oracle can produce a wrong verdict; finite testing does not prove correctness.
Prompt limits are not permission enforcement. Independent execution restricts
candidate containers, but a required remote merge gate remains unconfigured due
to project permissions. No agent repair MR was merged or deployed. The cloud
rollback and product deployment were operator actions, not autonomous Duo recovery.
No sustainability claim or carbon estimate is made.
