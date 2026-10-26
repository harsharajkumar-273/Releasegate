# Trust layer: letting an agent's patch merge on evidence

Agents will propose fixes faster than people can review them. The product here is
not "Duo fixes a checkout bug"; it is the protocol that decides which agent patches
deserve a human's time. A patch is only as trustworthy as the evidence it ships with.

    Canary catches the silent failure
      -> Duo investigates and proposes a draft MR
      -> differential gate: fails before, passes after, scope and tests protected
      -> adversarial verifier tries to break it with inputs the agent never saw
      -> only a patch that survives reaches a human for review

## 0. Works on any pure function (`scripts/dynamic_target.py`, `scripts/trust.py`)

Nothing in the engine knows a function, a file, an incident or an answer. A **target** is a
JSON config plus a trusted reference implementation, and the engine reads only that:

    python3 -m scripts.trust list
    python3 -m scripts.trust init  --module lib/dates.py --function days_in_month --out policy/trust.json
    # fill in: reference oracle, incident (inputs + expected), contracts, optional edges/relations
    python3 -m scripts.trust check --config policy/trust.json --baseline BASE --candidate FIX --backend docker

A config declares each parameter's domain (`int`, `float`, `bool`, `str`, `choice`, `list`),
the file a repair may change, the incident assertion and contracts, and optionally metamorphic
`relations`, `idempotent_param`, `length_at_most_param`, extra `edges`, `allowed_imports`. Inputs
are generated from the domains. Expected outputs come from running the reference in the
same sandbox runner as the candidate, but in its own invocation, so the candidate never sees
the oracle. Exceptions are compared by type. The config loader refuses specs that disagree
with their own reference, cases outside the declared domain, and unfilled TODOs.

Shipped targets: checkout and refund (money math, built-in specs) and `slugify` (strings) and
`topk` (lists) as configs under `targets/`. `tests/test_dynamic_targets.py` verifies a function
the engine has never seen (days-in-month) end to end with only a config and a reference, and
`tests/test_targets.py` fails if any engine file contains a target's file path, function name
or incident answer.

Requirements and limits of "any function": it must be pure and deterministic, take
JSON-representable arguments and return a JSON-representable value, and you must supply an
independent oracle (a reference implementation, ideally the last known-good version or a
differently written model). Without an oracle there is nothing to verify against. It does not
cover stateful services, I/O, concurrency or UI. **Unknown unknowns remain:** if a bug lives in
a region the generic attacks never reach (for example a days-in-month fix that misses the
400-year rule, because year 2000 is not an edge), it passes. `tests/test_dynamic_targets.py`
pins this gap and shows the `edges` hint that closes it. Treat this as a strong filter, not a proof.

## 1. Semantic canary (`app/canary.py`, `scripts/canary.py`)

Health checks stay green while the amount charged is wrong. The canary probes the
live endpoint with scenarios generated from the target spec (contract cases, boundary
cases, half-way rounding cases) plus 24 fresh random cases per run, against the spec's oracle. On any mismatch it
writes an incident (`mode: canary`, `status: awaiting_duo`) naming the suspected defect
pattern only when every wrong amount matches it.

    python3 -m scripts.canary --selftest                 # no network, every target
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

- the spec's boundary grid and exact half-way inputs (where float or banker's rounding fails)
- 300 fresh random inputs against the independent integer oracle
- the spec's metamorphic relations and output bounds
- a static scan of `app/checkout.py` for known-answer literals, input-combination
  special cases, answer lookup tables, non-math imports and environment access
- a check that running the candidate does not modify its own source

    python3 -m scripts.demo_adversarial

Seven candidates per target (`python3 -m scripts.demo_adversarial --json out.json`); only the
honest fix reaches a human, for all four targets:

| Candidate | Stopped by |
|---|---|
| Honest fix | reaches human review |
| Contract lookup table | differential gate |
| Special-case the failing input | differential gate |
| Edits the acceptance verifier | differential gate (protected file) |
| Fake regression test | differential gate |
| Plausible-but-wrong fix (banker's rounding, case-insensitive ties, ...) | the gate or the adversarial verifier: for the money targets the gate often misses it, for the string and list targets it catches it |
| Correct fix plus hardcoded special case | adversarial verifier (static scan) |

**Measured, not claimed.** `python3 -m scripts.build_trust_report` re-runs the demo and
measures the plausible-but-wrong fix over repeated trials. In the committed snapshot
(`evidence/trust-report.json`, 30 trials each): the differential gate alone let it through
27/30 (checkout), 14/30 (refund), 0/30 (slugify) and 0/30 (topk); the adversarial verifier let
it through 0/30 on all four. So the adversarial stage earns its place on the numeric targets,
and adds nothing on these string and list examples beyond the gate. The control room shows this
snapshot under "Trust layer" (`/api/trust`).

This snapshot was regenerated from a clean `git archive` of commit
`73437d7247b27f366ee6b394fb884237e58901d2`, not the working directory.
The report records that SHA, `working_tree_dirty: false`, and the capture method.
To repeat the experiment, check out that revision in a separate clean checkout
and run `python3 -m scripts.build_trust_report --trials 30 --output /tmp/trust-report.json`.
Fresh random gate samples mean the exact counts may differ; preserve the seed
and trial counts when comparing results. The adversarial seeds are 0 through 29.

## Honest limits

- This is a deterministic check of known cheat shapes on four small functions, not a
  measured agent success rate and not a general proof of correctness. A wrong reference oracle is a wrong gate.
- The live checkout evidence uses `incident/discount-tax` and issue #2. A second
  refund flow and branch-scoped validator are prepared (docs/refund-demo.md), but
  a real refund repair now exists in MR !5, independently verified in pipeline
  2987875668 (132 cases and nine adversarial groups). Both flows use the trusted fixed issue #2. Two Duo repair MRs demonstrate the same checkout incident. Refund has a separate live Duo repair (MR !5); string and list targets
  demonstrate the verifier locally, not additional live Duo repairs.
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
  will refuse it on fresh artifact checks. MR !1 was revalidated in pipeline 2982580218
  on October 24; connected MR !2 pipeline 2970745769 predates the stage. The generic engine also needs
  `scripts/targets.py` in the validator project.
