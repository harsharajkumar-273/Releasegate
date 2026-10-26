# Under-three-minute demo script (current verified scope)

0:00–0:20 — Problem
Show the checkout contract: $100, 20% discount, 10% tax. Health can be green while
a customer is charged $90 instead of $88. Audience: small SaaS teams shipping
pricing changes without a dedicated reliability team.

0:20–0:45 — Reproduce
Use the local lab's Faulty candidate. Explicitly call this a local simulation.
Show the failed pricing contract and restored $88 checkout. Standard and
 tax-exempt scenarios pass; the interaction fails.

0:45–1:35 — Real agent
Switch to the finished GitLab Duo session. Show the investigation reading the
incident branch, the added regression commit, and the pushed fix commit. Open
MR !2 and show its three-file diff and target incident/discount-tax. If footage
is sped up or stitched from the real run, label it.

1:35–2:15 — Evidence
Return to Repair evidence. Show passing GitLab CI and independent local Docker
gates. Click Reverify published repair; label any shortened wait. This fetches
real MR sources and refreshes checks, rather than invoking a new agent session.
Explain fresh read-only copies, source fingerprints, and 131 pricing
cases. Show fail-before/pass-after. Do not describe these as a protected remote
CI gate or claim broad autonomous reliability from one example.

2:15–2:40 — Human decision
Show Record approval (only if the owner chooses to record it) and its exact
commit binding. Explain that it does not merge or deploy. The owner retains
production promotion authority.

2:40–2:50 — Outcome
One pricing incident → a connected Duo repair MR → independently verified candidate.
Show the recorded real Cloud Run verification and label the rollback as operator-driven.
Never substitute the local router for cloud rollback evidence.
