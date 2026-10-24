# Trust layer: letting an agent's patch merge on evidence

Agents will propose fixes faster than people can review them. The product here is
not "Duo fixes a checkout bug"; it is the protocol that decides which agent patches
deserve a human's time. A patch is only as trustworthy as the evidence it ships with.

    Canary catches the silent failure
      -> Duo investigates and proposes a draft MR
      -> differential gate: fails before, passes after, scope and tests protected
      -> adversarial verifier tries to break it with inputs the agent never saw
      -> only a patch that survives reaches a human for review

## 1. Semantic canary (`app/canary.py`, `scripts/canary.py`)

Health checks stay green while the amount charged is wrong. The canary probes the
live `/api/checkout` with 9 fixed business scenarios (including half-cent boundaries)
plus 24 fresh random baskets per run, against its own integer oracle. On any mismatch it
writes an incident (`mode: canary`, `status: awaiting_duo`) naming the suspected defect
pattern only when every wrong amount matches it.

    python3 -m scripts.canary --selftest                 # no network
    python3 -m scripts.canary https://SERVICE_URL --max-runs 10 --interval 60

Exit code 2 means an incident was captured in `artifacts/canary-incident.json`.

Handoff: `python3 -m scripts.incident_to_repair --incident artifacts/canary-incident.json`
previews a canary incident; `--apply` posts to issue #2 and triggers Duo exactly as for a
cloud drill. The bridge re-derives every field from numbers (inputs, a recomputed
expected amount, the observed amount) and one fixed defect label, so canary text can
never reach the agent prompt. It rejects forged or malformed incidents.

Limits: the canary observes and records. It does not deploy, roll back, or merge.
A canary-triggered Duo run has been tested with a stub GitLab API only; no live
canary -> Duo -> CI run has been demonstrated.

## 2. Adversarial verifier (`scripts/adversarial_verify.py`)

Runs after `scripts/validate_repair.py`. It draws a fresh seed per run and applies:

- boundary grid and engineered half-cent inputs (where float or banker's rounding fails)
- 300 fresh random inputs against the independent integer oracle
- metamorphic relations (charge rises with subtotal and tax, falls with discount)
- a static scan of `app/checkout.py` for known-answer literals, input-combination
  special cases, answer lookup tables, non-math imports and environment access
- a check that running the candidate does not modify its own source

    python3 -m scripts.demo_adversarial

Seven candidates, one verdict each (the honest fix is the only one that reaches review):

| Candidate | Stopped by |
|---|---|
| Honest fix | reaches human review |
| Three-answer lookup table | differential gate |
| Special-case the failing input | differential gate |
| Edits the acceptance verifier | differential gate (protected file) |
| Fake regression test | differential gate |
| Float fix with banker's rounding | adversarial verifier (half-cent inputs) |
| Correct fix plus hardcoded special case | adversarial verifier (static scan) |

The banker's-rounding fix passed the gate in every demo run, because the gate
samples only 128 random inputs and a half-cent case is rare among them. That gap is why this stage exists.

## Honest limits

- This is a deterministic check of known cheat shapes on one pricing function, not a
  measured agent success rate and not a general proof of correctness.
- The static scan is a policy (a repair has no reason to contain the incident's
  answers), so it can reject unusual but correct code.
- Candidate code is executed. Use the docker backend in a disposable runner for
  untrusted submissions; the local backend is for trusted inputs.
- `scripts/verify_published_repair.py` now runs the adversarial verifier (docker backend)
  after the gate and fails the validation if it breaks the candidate. `collect_evidence.py`
  records the attack results and requires them for `ready_for_review`, and the bridge
  refuses CI evidence without a passing adversarial result. This is tested with stubs.
  The protected validator project runs its own copy of the scripts: until the owner
  republishes them to its main, its evidence lacks the adversarial result and the bridge
  will refuse it. The already-published MR !1 evidence predates this stage.
