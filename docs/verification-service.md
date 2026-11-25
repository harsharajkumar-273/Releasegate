# Repair verification service (private development)

The service accepts a PR from an agent or operator, fetches its exact commits,
and independently verifies the proposed repair. CodeGraph MCP supplies cited
code context; the executable contracts determine the verdict. An agent cannot
submit its own verdict through the API.

This branch evolves the project after submission. It does not update the frozen
GitLab submission or the public Cloud Run deployment.

## Working behavior

1. An authenticated operator request or signed GitHub pull-request event identifies
   a registered repository and PR. The service reads current PR metadata from GitHub.
2. SQLite records the immutable head, baseline and trusted policy fingerprint.
   Replayed deliveries reuse their job; conflicting reuse returns HTTP 409.
3. A separate trusted worker claims a leased job and fetches those exact commits.
   It optionally queries CodeGraph through its read-only MCP tool allowlist.
4. The existing independent Docker gate checks fail-before/pass-after regression,
   existing tests, contracts and adversarial behaviors. Each stage uses isolated
   source. Candidate execution receives no GitHub credentials or cloud access.
5. The worker checks the live PR head again before committing the verdict.
   Reports, state changes and publication retries remain in SQLite after restart.
6. A durable outbox publishes a policy-versioned GitHub commit status. The decision
   endpoint checks the current remote head every time and grants no approval for
   a new head, changed baseline/policy, closed PR, missing evidence or failed run.

Worker lease tokens fence out late results after a crash/reclaim. Infrastructure
failures retry at most three times with backoff; rejected candidates are not
automatically retried or repaired. These are verification attempts, not agent
repair attempts. No component merges, deploys or changes IAM.
The Docker CLI's host-side container ID receipt distinguishes launcher failures
(including daemon failures returning exit code 1) from candidate test failures.
An unavailable trusted reference sandbox is also an infrastructure failure.

## Run locally

Requires macOS/Linux (POSIX permissions and locks), Python 3.12+, Git, Docker
with the verifier image available, and `gh`
authenticated for the configured private repository. No Python dependencies are
required. Use an owner-controlled checkout and policy file outside agent control.

`examples/service-policy.json` registers two preserved draft repair PRs in the
private repository: checkout PR #2 and rejected slug PR #3. The baseline is pinned;
moving the target branch requires operator review and a policy update.

In terminal 1, from the repository root:

```sh
export RECOVERY_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export RECOVERY_WEBHOOK_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 -m service.api --policy examples/service-policy.json
```

Keep the API token private. In terminal 2, from the same owner-controlled checkout:

```sh
python3 -m service.worker --policy examples/service-policy.json \
  --watch --publish-status --codegraph-root artifacts/codegraph-source
```

The API registers policies before the worker starts. The worker refuses mismatched
policies rather than overwriting registration. Omit `--codegraph-root` if the
pinned CodeGraph engine is unavailable; the full verifier still runs. For engine
setup see [CodeGraph integration](codegraph-integration.md).

In terminal 1 (or another terminal with that API token), enqueue checkout PR #2:

```sh
curl --fail-with-body -X POST \
  http://127.0.0.1:8090/v1/projects/checkout-demo/pulls/2/verify \
  -H "Authorization: Bearer $RECOVERY_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: checkout-review-001' --data '{}'
```

Poll the decision; the response includes the job ID for its detailed evidence:

```sh
curl --fail-with-body \
  http://127.0.0.1:8090/v1/projects/checkout-demo/pulls/2/decision \
  -H "Authorization: Bearer $RECOVERY_API_TOKEN"
```

Other endpoints: `GET /health` (public liveness), `GET /v1/jobs/{job_id}` (report
and audit), `GET /v1/metrics` (queue/publication counts). All except liveness
require the bearer token. `POST /v1/webhooks/github` requires the independent
GitHub HMAC secret instead. The local listener is bound to loopback, has bounded
connections/body size and socket timeouts. No webhook is registered externally:
hosting it behind authenticated administration and HTTPS is separate work.

### Inspect and recover status delivery

Verification and GitHub status delivery are separate durable states. A job can
be `passed` while its status publication is `pending`. The job API and drill
output expose `status_publication`, including a safe error category, retry time
and last successful delivery time. No provider response body or credentials are
saved in those diagnostics.
When a changed or closed PR makes a queued publication obsolete, its delivery
state becomes `superseded`; it is not recorded as a successful GitHub write.

Read the local database without invoking an agent or rerunning verification:

```sh
python3 -m service.ops --db artifacts/service.sqlite3 summary
python3 -m service.ops --db artifacts/service.sqlite3 inspect --job JOB_ID
```

Retry due status deliveries from an existing database:

```sh
python3 -m service.ops --db artifacts/service.sqlite3 drain \
  --policy examples/service-policy.json --limit 10
```

`drain` writes GitHub commit statuses. It preserves backoff and exits with code 2
if any deliveries remain pending; run it again after `retry_at`, or keep the
normal worker running with `--watch --publish-status`. It refuses a missing
database or mismatched/incomplete trusted policy and never overwrites policy.
For a drill database, pass `artifacts/service-accepted-drill.sqlite3` instead.
Use the matching service source version when inspecting historical policy-bound
evidence. New source versions require fresh verification and policy registration.

Transient GitHub reads retry at most three times. Authorization errors are not
retried. Status writes receive one transport attempt per durable delivery;
later retries may publish an identical status if a response was lost. Decisions
always require a fresh successful provider read, even if previous evidence passed.

Trusted GitHub credentials come from `gh` or `RECOVERY_GITHUB_TOKEN`; they stay
in the host processes. The API has no endpoint for arbitrary commands, source
URLs, policies, verdict writes, merges or deployments. SQLite and the trusted
policy source must not be writable by candidate/repair processes.

## Connect an agent through the HTTP client

The dependency-free `VerificationClient` uses only a service API token. It
does not load GitHub credentials, open the queue database, execute evidence,
invoke a model or publish a repair. Run it in the trusted orchestration process;
keep its token out of candidate containers and untrusted prompt text. Use a
project-scoped client credential rather than handing the owner token to an agent.
Hosted installations still need a production identity provider and tenant controls.

```python
from service.client import VerificationClient

client = VerificationClient()  # RECOVERY_API_TOKEN; loopback API by default
queued = client.submit("checkout-demo", 2, key="agent-incident-001")
result = client.wait(queued["job_id"], timeout=120)
if result["ready_for_review"]:
    # Present the source-bound evidence to a human reviewer.
    print(result["job"]["head"], result["job"]["report"])
```

Reuse the same key if the submission response is lost. A new submission event
needs a new key; changing a PR does not make an old delivery key refer to a new
job. The wait operation polls queued/running jobs, then asks for a remote-fresh
decision and checks its job ID, repository registration, PR, head, baseline and
policy against the completed job. A cached green job alone cannot yield
`ready_for_review`. Provider errors raise `ClientError`; timeouts and rejected,
cancelled or stale results never grant readiness. Timeout does not cancel the job.
Readiness is a review result, not permission to merge or a claim of enforced
branch protection. Status publication can still be pending independently.

The same client works from a terminal with `RECOVERY_API_TOKEN` already set:

```sh
python3 -m service.client submit --project checkout-demo --pull 2 \
  --key agent-incident-001
python3 -m service.client job --job JOB_ID
python3 -m service.client wait --job JOB_ID --timeout 120
```

Exit codes: submit/job success `0`; wait ready for review `0`; wait without
readiness `2`; configuration/transport/API error `3`. Evidence returned by the
service remains untrusted data, including snippets from CodeGraph and candidate
output. The client refuses redirects, credential-bearing endpoint URLs, and
plaintext remote endpoints. For an HTTPS installation, supply `--endpoint`
before the subcommand. No external service is hosted by this change.

### Issue and revoke project-scoped client credentials

Owner credentials, project-scoped agent credentials, and the GitHub webhook secret
are separate authorities. A scoped credential can submit verification requests,
read decisions and inspect jobs for its explicit projects. It cannot access owner
metrics, other projects' job IDs or webhook authority. There is no HTTP endpoint
to create credentials or change grants.

From an owner-controlled terminal, issue a credential before starting the API:

```sh
python3 -m service.credentials --policy examples/service-policy.json \
  --registry artifacts/client-grants.json issue --id checkout-agent \
  --project checkout-demo --env-file artifacts/checkout-agent.env
```

This writes a random token to a new owner-only env file and only its SHA-256 hash
to the owner-only registry. It never prints the token or overwrites an existing
env file. Both paths above are in ignored `artifacts/`. Keep them outside Git and
outside agent/candidate source trees. Registry changes are locked, atomic and
flushed to disk. Grants must name registered projects; wildcard scopes are refused.
Repeat `--project` to explicitly authorize more than one project.

Start the API in the owner terminal with its independent owner and webhook
secrets, adding the registry option to the earlier command:

```sh
python3 -m service.api --policy examples/service-policy.json \
  --client-grants artifacts/client-grants.json
```

In the trusted client/orchestration terminal, load only the scoped credential:

```sh
source artifacts/checkout-agent.env
python3 -m service.client submit --project checkout-demo --pull 2 \
  --key scoped-incident-001
```

Do not source that file in the owner API terminal: it uses the same client env
variable name and would replace the owner token. The worker needs its own trusted
GitHub identity and no agent token.

To revoke a credential locally:

```sh
python3 -m service.credentials --policy examples/service-policy.json \
  --registry artifacts/client-grants.json revoke --id checkout-agent
```

The API reloads grants on each scoped request; revocation needs no restart and
affects subsequent requests. It does not cancel jobs or requests already accepted.
Delete the revoked env file when no longer needed. Issue a new ID/file to rotate a
credential. A corrupt, missing or overly permissive registry fails closed for scoped
clients; the separate owner token remains usable for diagnosis while the server
is running. Invalid registries prevent startup. This is project-level isolation
for a single-owner service, not per-user RBAC, per-PR permissions or tenant quotas.

## Reproduce the integration drills

Each command starts a temporary authenticated local API, issues a project-scoped
credential, verifies that it cannot access owner metrics, and uses the agent-facing
client to send the request twice,
runs the real Docker worker against the existing private PR, checks the decision,
and saves a report plus SQLite audit database. `--publish-status` writes an actual
GitHub commit status; omit it for a read-only GitHub drill.

```sh
python3 -m service.demo --policy examples/service-policy.json \
  --project checkout-demo --pull 2 --publish-status \
  --codegraph-root artifacts/codegraph-source \
  --output artifacts/service-accepted-drill.json

python3 -m service.demo --policy examples/service-policy.json \
  --project slug-demo --pull 3 --publish-status \
  --codegraph-root artifacts/codegraph-source \
  --output artifacts/service-rejected-drill.json
```

Both commands exit successfully when verification produces an accepted **or
rejected** verdict; inspect `status`. Infrastructure failure is a different state.
These drills reuse recorded Duo candidates, execute fresh verification, and do
not invoke a new agent or demonstrate a GitHub-delivered webhook.

Sanitized receipts: [accepted checkout](../examples/service-drills/accepted.json)
and [rejected slug](../examples/service-drills/rejected.json). These are dated
integration evidence, not an agent reliability benchmark.

## Merge enforcement and current limits

The service verdict and GitHub commit status work. **Required branch protection
is not enabled.** GitHub returns HTTP 403 for this private repository with
“Upgrade to GitHub Pro or make this repository public to enable this feature.”
The repository remains private; no plan upgrade or visibility change was made.
See GitHub's [branch-protection requirements](https://docs.github.com/en/rest/branches/branch-protection).

On an eligible repository, an authorized operator can inspect setup first:

```sh
python3 -m service.configure_check --policy examples/service-policy.json \
  --project checkout-demo
```

Only adding `--apply` changes protection. Setup requires the pinned baseline,
preserves existing protections/checks, and adds a strict, policy-versioned required
context. A source/policy update changes that context: update the required check
before trusting the new version. Old recovery contexts remain required until an
operator deliberately retires them. Owner credentials can forge commit statuses;
a hosted installation should use a dedicated GitHub App and restrict the required
status to that trusted publisher rather than granting agents status-write access.

This is a working single-owner, single-host service, not a hosted multi-tenant
platform. SQLite has an active-queue cap but no automatic historical retention;
back up/prune it under operator control. The local Git/CodeGraph parsers run on
the trusted host and are not isolated for arbitrary hostile repositories. Before
hosting for third parties, isolate source parsing/fetching, implement per-project
identity/tenant administration, abuse quotas and retention, and replace local owner credentials with a narrowly
scoped installation identity. CodeGraph results remain advisory even when
unavailable or incomplete; they never reduce the full verification suite.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The service tests cover duplicate/conflicting requests, signed webhook handling,
freshness without webhook delivery, isolated projects/policies, concurrent claims,
lease recovery and fencing, durable status retries, malformed requests, provider
outages, forged/incomplete reports and preservation of existing merge protections.


## Operating limits and hardening

**Who can trigger execution.** A signed webhook runs a PR's code in Docker, so a public
repository needs limits. Per project in the policy file:

- `allowed_authors` (optional list of GitHub logins): webhook events from anyone else are
  acknowledged and ignored (`author_not_allowed`) and never queued. An owner or a project
  grant can still request verification explicitly. Close events are always processed.
- `max_queued` (optional, default 25, max 1000): new jobs beyond this many queued or running
  jobs for the project return HTTP 409. Re-submitting an existing head never counts twice.
  A global cap of 10,000 queued jobs still applies.

Both settings are part of the policy fingerprint.

**GitHub credentials.** Set `RECOVERY_GITHUB_TOKEN` to a fine-grained token limited to the
registered repositories with Pull requests: read, Contents: read and Commit statuses: write
(plus Administration: write only while running `service.configure_check --apply`). The service
no longer falls back to the `gh` CLI session; `RECOVERY_ALLOW_GH_CLI=1` opts back in for local
development only. The source fetch runs with a minimal environment: it never receives the API
token, webhook secret or grant registry location.

**Required status name and rotation.** The check name is `recovery/verify/<first 16 hex of the
policy fingerprint>`. The fingerprint now covers only files that can change a verdict
(`scripts/validate_repair.py`, `adversarial_verify.py`, `dynamic_target.py`, `targets.py`,
`app/verifier.py`, `service/worker.py`, `store.py`, `policy.py`, `github.py`, and `targets/`).
Editing the API, client, credentials, demos, investigation or reporting code does not rename it.
When a verdict-deciding file or a policy entry does change:

1. Restart the API and worker with the new policy (old queued jobs become stale).
2. `curl -H "Authorization: Bearer $RECOVERY_API_TOKEN" http://127.0.0.1:8090/v1/policies`
   shows each project's current `required_context`.
3. `python3 -m service.configure_check --policy P --project ID --apply --retire-old` adds the
   new required context and removes superseded `recovery/verify/*` contexts. Without
   `--retire-old` old contexts stay required and block every new head. Other required checks
   are preserved. Re-run verification for open PRs.

**Webhooks.** JSON and `application/x-www-form-urlencoded` deliveries are both accepted; the
signature always covers the raw body, and a form body must contain only `payload`.

**Diagnosing 503s.** Unexpected failures return `error_id`. The service prints one JSON line
to stderr with the same `error_id`, the exception class and, for provider failures, the HTTP
status or safe category. Messages, URLs and credentials are never logged.

**CodeGraph.** The graph tool still parses a filtered, source-only snapshot, but now starts under
hard limits (CPU seconds, written file size, open files, no core dumps; `scripts/resource_limits.py`).
Memory is not capped because Node reserves large address ranges, and it still runs on the host,
not in Docker: treat it as a parser of untrusted input and keep it unprivileged.

## Shared PostgreSQL store (multi-host workers)

Pass a `postgresql://` URL to `--db` on `service.api`, `service.worker` and `service.ops` instead of a SQLite path. Install the driver with `pip install -r requirements-postgres.txt`; the default SQLite path stays dependency-free.

- Queue claims use `FOR UPDATE SKIP LOCKED`, so workers on any host never block each other or take the same job.
- All other writes (submit, finish, cancel, publications) run under one advisory lock, which keeps the single-writer behavior the SQLite store gave. This is a throughput ceiling for submissions, not for claims.
- Leases use each caller's clock. Keep host clocks synced; skew shifts lease expiry by the skew.
- PostgreSQL itself is a single point of failure unless you add replication, which this project does not.
- Tests: `RECOVERY_TEST_PG=postgresql://user@host/scratchdb python -m unittest tests.test_postgres_store` runs the store, worker and multi-process suites (including a SIGKILLed worker) against Postgres. They skip when the variable is unset.
