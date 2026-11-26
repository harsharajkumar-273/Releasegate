# Releasegate

A release gate for AI-generated fixes: agents gather and challenge evidence, a deterministic
policy decides, and only changes with independent evidence reach a human. It began as the
GitLab AI Hackathon project *Checkout Release Recovery*, preserved unchanged below.

## Repair verification service

Since the hackathon submission, the project adds a durable API and worker service that verifies
agent PRs against independently controlled contracts, supports project-scoped client
credentials, uses CodeGraph MCP for cited
context, and publishes GitHub commit statuses. It preserves the frozen submission.
[Repository-wide investigation beyond ASTs](docs/repository-investigation.md)
combines source diffs, configuration and commit-specific CI evidence; generic
repositories remain unverified until an independent execution adapter exists.
[Runnable duplicate-order investigation](docs/webhook-idempotency.md) links route,
handler, SQL transaction and uniqueness observations to retry/concurrency probes.
[Reading path](docs/learning-path.md) explains the concepts with hands-on exercises.
[Run the service and inspect its real accepted/rejected drills](docs/verification-service.md).
Required merge enforcement is pending GitHub private-repository plan support;
the service never merges or deploys.

A supervised GitLab Duo workflow that turns a checkout pricing failure into a
regression-tested repair MR, with independent validation and reviewable evidence.

The defect: a $100 subtotal, 20% discount and 10% tax produces a $90 charge when
the discount and tax are incorrectly applied to the same subtotal. The intended
charge is $88. Health checks and the basic standard/tax-exempt checks miss it.

## Judges: start here

**[Try the public demo — no sign-in](https://checkout-release-recovery-16890129443.us-central1.run.app/#challenge)** · **[Two-minute evaluation guide](docs/judge-guide.md)**

Enter your own values, compare live HTTP results with an independent browser
calculation, and download the results. The visitor challenge does not invoke Duo.

| Real Duo repair | Public project CI | Independent validation snapshot |
|---|---|---|
| [Checkout MR !2](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/2), `49e9e9f` | [Passed](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2970725189) | [131 pricing cases + nine adversarial groups](evidence/published-repair.json) |
| [Refund MR !5](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/5), `0cdb074f` | [Passed](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2987870821) | [132 pricing cases + nine adversarial groups](evidence/refund-repair.json) |
| [URL slug MR !10](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/10), `cebd85d` | [Passed](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2991033608) | [131 function cases + nine adversarial groups](evidence/slug-repair.json) |

All three accepted repairs remain draft MRs for human review. Independent jobs run in a private
owner-controlled project; their dated public JSON snapshots are provided above.
Private CI passing does not enforce a required merge check in Showcase.

## A real agent patch rejected

Duo's [slug repair MR !9](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/9)
fixes the reported example, yet drops a character when leading whitespace meets
the length limit: `slugify(" Hello World", 5)` returns `"hell"`, where the trusted
contract requires `"hello"`. Independent Docker CI rejected that exact commit
`66144b7`; its incident regression passed after the fix, but existing tests and
independent comparisons failed. [Actual rejection and counterexample](evidence/duo-rejection.json).
This is a real Duo candidate, distinct from the controlled wrong-patch experiments.
A second and final Duo attempt produced [MR !10](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/10),
which passed 131 function cases and nine adversarial groups in independent Docker
CI. The rejected MR !9 was preserved unchanged. Both stop before merge/deployment.

## Scheduled live canary

An hourly GitLab schedule sends fresh semantic HTTP probes to both public
calculators. Its first run passed **55 checks** (27 checkout, 28 refund) at
**2026-10-26 17:26:44 UTC**.
[Inspect the public canary job](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/jobs/17478619274)
or [the timestamped snapshot](evidence/live-canary.json).
[Scheduled pipelines](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines?source=schedule)
show subsequent execution times and results. This monitor never invokes agents,
merges, changes routing or deploys. The published control-room timeline remains
a dated evidence snapshot; it is not a live feed of these scheduled jobs.

## Verified real agent work

- Source defect: `incident/discount-tax`, commit `8d3f9f2`.
- Duo-generated repair: `repair/discount-tax-regression`, commit `729c4e8`.
- [Draft repair MR !1](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/1)
- [Passing MR pipeline](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/pipelines/2945208887)
- Independent local Docker validation: regression fails before, passes after;
  full repaired suite passes; 131 independent pricing cases pass; no source
  mutations or forbidden file changes. This is one incident, not a reliability
  benchmark or a configured protected remote CI gate.

The connected October 21 run produced [MR !2](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/2)
at `49e9e9f`, independently verified by private CI pipeline 2970745769.
[Historical connected evidence](evidence/connected-recovery.json) predates the
adversarial stage. MR !2 was freshly revalidated in independent pipeline
2987758148 on October 25 with all nine adversarial groups passing; the current
packaged snapshot is evidence/published-repair.json.
Both MRs address the same seeded incident, not two different production defects.

## Trust layer

Canaries catch the silent failure, Duo proposes the fix, an adversarial verifier
tries to break it, and only evidence-backed patches reach a human. See
[docs/trust-layer.md](docs/trust-layer.md). Try it with no network:

```sh
python3 -m scripts.canary --selftest
python3 -m scripts.demo_adversarial
python3 -m scripts.build_trust_report   # refresh evidence/trust-report.json
```

The engine is not tied to one function. A target is a JSON config plus a trusted reference
implementation. The gate, adversarial verifier and canary can be configured for
additional pure functions when their domain and trusted oracle are supplied:

```sh
python3 -m scripts.trust list
python3 -m scripts.trust init --module lib/dates.py --function days_in_month --out policy/trust.json
python3 -m scripts.trust check --config policy/trust.json --baseline BASE --candidate FIX
```

Four targets ship (money math, strings, lists); the control room's Trust layer section shows
the latest snapshot. It needs an independent oracle per function and cannot see bugs in
regions its attacks never reach. These are deterministic checks of known cheat shapes, not
an agent benchmark. Details and limits: [docs/trust-layer.md](docs/trust-layer.md).

## Run the product

Python 3.10+; no Python packages required.

```sh
ALLOW_DEMO_RELEASES=1 python3 -m app.server
```

Open http://127.0.0.1:8080. The control room includes:

1. Published repair evidence: exact commit, files, pipeline and Docker gates.
2. Local review receipts bound to the evidence bundle, not an arbitrary branch.
3. An interactive fixture lab with faulty, healthy and missing-evidence cases.
4. Persistent local incident JSON, reproducible contracts and decision timeline.

The lab never pretends to invoke Duo or route cloud traffic. Recording approval
is local only; it does not approve the GitLab MR, merge, or deploy. Production
builds disable review mutations and local fixture scenarios.

## Verify

```sh
python3 -m unittest discover -s tests -v
node --check web/app.js
```

To validate a repair independently with Docker running:

In the local dashboard, click **Reverify published repair**. It fetches the
actual published MR sources, runs isolated Docker checks, and refreshes the
evidence. It does not start another Duo session. Only one job runs at a time;
approval is blocked while it runs or if it fails. Docker and internet access
are required. The production image keeps this action disabled.

The same complete workflow is available from the terminal:

```sh
python3 scripts/verify_published_repair.py
```

For a different pair of trusted source checkouts, use the lower-level commands:

```sh
python3 scripts/validate_repair.py --backend docker --baseline /path/to/defective-checkout --candidate /path/to/repair-checkout --output artifacts/isolated-duo-repair.json
python3 scripts/collect_evidence.py --baseline /path/to/defective-checkout --candidate /path/to/repair-checkout
```

The collector fetches public MR metadata, verifies Git SHAs and matches the
source inventory fingerprints to the validation report. It writes atomically.
The UI labels the collection time: this is a snapshot, not a live GitLab feed.
The checked-in evidence/published-repair.json is the sanitized published snapshot
for repeatable previews. Recollect after the MR changes. Local review decisions
are invalidated when the bundle changes.

Validation CLI defaults to Docker. Each stage runs with a fresh read-only source
mount, no network, non-root user, no added capabilities, and CPU/memory/PID/time
limits. There are no deployment secrets mounted. Docker is a security boundary,
not a guarantee against kernel exploits. `--backend local` is only for trusted
inputs. Agents must not control the trusted validator source or execution host.

## GitLab setup

AI → Flows → Managed → Checkout Release Recovery. Register the contents of
`.gitlab/duo/flows/recovery.yaml`, enable the Mention trigger, and mention its
service account on issue #2. The flow reads the incident branch explicitly,
creates a new repair branch, records fail-before/pass-after evidence, pushes
only permitted files, and creates a draft MR targeting incident/discount-tax.

Independent validation now also passes in a separate owner-only private GitLab
project. See docs/trusted-validation.md and evidence/independent-ci-validation.json.
A required Showcase merge integration remains blocked by project permissions.

The checked-in flow definition does not update the AI Catalog automatically.
Changing it requires publishing the new flow version in GitLab. Runner jobs need
the gitlab--duo tag. `.gitlab/repair-validation.yml` mirrors the separate protected-project job.
It is not automatically enforced on Showcase repair MRs.

## Production packaging

```sh
docker build -t checkout-release-recovery .
docker run --rm -p 8081:8080 checkout-release-recovery
```

The production image excludes fixtures and repair scripts, refuses enabling demo
releases, serves the safe checkout API and the read-only evidence snapshot.
Local SQLite state is bounded and restart-persistent; it is not cloud storage.
See deployment/README.md for cloud deployment instructions.

## Scope and submission

Working now: two real Duo repair MRs, public GitLab CI, independent Docker
validation in a separate private CI project, reviewable evidence, a public
visitor challenge, and a verified Cloud Run product deployment. All 14
post-promotion HTTP checks passed; see
[evidence/public-demo-verification.json](evidence/public-demo-verification.json).

A separate operator-run cloud drill restored a named stable revision. Neither
agent repair MR was merged or deployed. Automatic production recovery, required
remote merge enforcement and a general agent success rate are not claimed.

See docs/demo-script.md and docs/submission.md for a grounded demo and draft
submission. MIT license. All checkout transactions are synthetic.

Cloud Shell readiness can be checked without deployment using
`python3 scripts/cloud_preflight.py --project gitlab-511604`.
Private Cloud Run HTTP verification supports `--authenticated`, keeps identity
tokens in memory, and refuses credential-bearing redirects. See the deployment
runbook before explicitly applying any resource changes.

The new operator-run incident bridge is documented in docs/connected-recovery.md.
It completed a real connected checkout run on October 21 and current-policy
independent revalidation on October 25. It stops at human
review and never merges or deploys a repair. The public default branch is main and GitLab detects the MIT license. See
docs/submission-readiness.md for the remaining video and submission steps.

## Second incident and connected evidence

[Refund workflow instructions](docs/refund-demo.md) prepare a separate seeded
refund defect, canary capture, restricted Duo flow and independent CI validation.
The live refund Duo run completed on October 25: [draft MR !5](https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase/-/merge_requests/5)
passed independent CI with 132 pricing cases and all nine adversarial groups.
See [the public refund evidence](evidence/refund-repair.json).
The control room's **Incident proof** timeline labels historical evidence and
pending steps, and the trust panel shows executed counterexamples for plausible
patches. Neither panel claims autonomous cloud rollback or automatic merging.

## Try the running calculation

The **Try it yourself** section accepts custom checkout/refund inputs, rounding
presets and eight bounded fresh cases. Every actual amount comes from a new
same-origin HTTP request. An independent BigInt browser oracle checks the result;
a clearly labeled browser demonstration illustrates the wrong rounding policy.
Visitors can download their calculation results. This performs no GitLab writes,
agent runs, approvals, merges or deployments, and works with demo mutations disabled.
The interface is live on [Cloud Run](https://checkout-release-recovery-16890129443.us-central1.run.app/#challenge).
All 14 post-promotion HTTP checks passed; see [public verification](evidence/public-demo-verification.json).

For completed publication history and operator reproduction instructions,
see [Finish publishing](docs/finish-now.md). The initial October 25 cloud audit found the old image. The reviewed product
was subsequently deployed as checkout-release-recovery-00003-ben and verified.
[Release provenance](evidence/public-release.json) records its immutable image and source commit.
