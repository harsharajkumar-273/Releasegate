# Repository investigation beyond ASTs

An AST shows syntax. A static graph adds relationships, with incomplete coverage
for dynamic dispatch, generated code and unsupported languages. Neither proves
that a business rule is wrong, a deployment is misconfigured, a race occurs, or
a reported failure can be reproduced.

This branch now separates **repository investigation** from **independent repair
verification**. Repository mode can intake a GitHub repository without defining
a Python function oracle. It combines multiple evidence sources but never
returns a verified repair or a confirmed root cause merely from static analysis.

## What works now

| Evidence | What the service does | What it does not establish |
|---|---|---|
| Exact source revisions | Fetches the pinned baseline/head and compares file fingerprints | A changed file caused the failure |
| Repository configuration | Discovers manifests, workflow paths, tests and declared package scripts across nested projects | Those scripts are safe or have been executed |
| Commit-specific CI | Reads GitHub check runs and commit statuses for the exact head SHA | CI itself is independently trustworthy or complete |
| Failure annotations | Reads bounded annotations from failed checks and binds valid file/line citations to source hashes | An annotation identifies the root cause |
| CodeGraph MCP | Adds impact/caller/callee context when an explicit supported symbol is configured | Complete coverage of every language or runtime relationship |
| Hypothesis packet | Lists observed failure leads, changed-file overlaps and next reproducing experiments | An LLM diagnosis, a repair, or evidence of successful reproduction |

CI output, annotations, scripts, snippets and graph labels are untrusted data.
The service does not follow provider-supplied annotation/log URLs, run package
scripts, install dependencies or execute the candidate in repository mode.
Missing CI permissions, truncated evidence and omitted files are explicit gaps.
No failing evidence means “insufficient failure evidence,” not an invented issue.

The job ends as `needs_verification`, and the client returns
`ready_for_review: false`. Even a fabricated green validation report cannot
authorize repository mode through the store. If requested, GitHub publication
uses an error status to indicate that independent verification is unconfigured;
it does not label the source as a confirmed broken repair.

## Intake a repository

Create an owner-controlled policy outside the candidate branch. Replace the
repository, branch and full baseline SHA with actual values:

```json
{
  "projects": [{
    "id": "my-service",
    "repository": "OWNER/REPOSITORY",
    "base_ref": "main",
    "baseline_sha": "FULL_40_CHARACTER_BASELINE_COMMIT_SHA",
    "target": "repository"
  }]
}
```

Optional `context_target` is a committed relative `file#qualified.symbol`, for
example `src/server.ts#handleRequest`. Omit it when the symbol is unknown; source,
manifest and CI investigation still work without a graph. This field is advisory
and never a permission to change or execute the file.

For a one-off, read-only investigation, with `gh` signed into an account that can
read the repository:

```sh
python3 -m service.investigate --policy MY_POLICY.json --project my-service \
  --head FULL_HEAD_COMMIT_SHA --output artifacts/my-investigation.json
```

Add `--codegraph-root artifacts/codegraph-source` for the pinned MCP engine.
This path requires Git and repository read access, but no Docker or function
oracle. Its output is source-bound evidence, not a live PR decision or approval.
Exit code 0 means investigation completed, not that the code passed verification.

For ongoing PR jobs, start the existing API/worker with this policy, issue a
project-scoped client credential, and use `service.client submit`/`wait` as in
the [service guide](verification-service.md). The same freshness checks, scoped
authorization, durable queue and audit history apply. The baseline is deliberately
pinned: a moved target baseline requires operator policy review.

## Real non-checkout example

The public CodeGraph repository has a historical failed `impact` check at
`5ce11468d631c2f40a46da213e115c2701d80ad6`, while its Node 20/22 test checks passed.
Investigate that exact source pair without running its scripts:

```sh
python3 -m service.investigate \
  --policy examples/codegraph-investigation-policy.json \
  --project codegraph-investigation \
  --head 5ce11468d631c2f40a46da213e115c2701d80ad6 \
  --codegraph-root artifacts/codegraph-source \
  --output artifacts/codegraph-investigation.json
```

The policy pins its actual parent as baseline. The packet reports what CI said
and what source changed; it does not claim to have reproduced or fixed that
historical failure. Raw packets remain in ignored artifacts because source and
CI text may contain private information.
[Sanitized CodeGraph observation](../examples/repository-investigation/codegraph.json)
and [durable scoped-client intake](../examples/repository-investigation/durable-intake.json)
record the tested source SHAs, evidence gaps and unverified outcome.

## Scope of “all GitHub repositories”

Registration and repository intake are language-neutral, subject to account
permissions and explicit local budgets. They are not universal autonomous repair.
Current snapshots are limited to 25 MB archives, 10,000 entries and 2 MB per file;
repository mode skips links/special and oversized files and marks incomplete
coverage. Large/LFS/submodule repositories need additional intake support.
Git fetching and CodeGraph parsing still run on the trusted host and need further
isolation before accepting arbitrary hostile repositories in a hosted service.

Inventory recognizes common Python, JS/TS, Go, Rust, JVM, .NET, Ruby, PHP, Swift
and C/C++ file types. That is not equivalent to semantic graph support for each
language. The pinned CodeGraph snapshot currently receives Python, JS/TS and Go
source; unsupported graph coverage must remain visible.

Full repair verification still needs owner-controlled adapters: reproducible
build/runtime images, approved dependency setup, original tests, incident
reproduction, independent acceptance checks, and any required database/service
fixtures. Existing checkout/refund/slug/top-k gates continue to work separately.
Production logs, distributed traces, profiling, live debugging, semantic retrieval
and an LLM hypothesis/reproduction loop are not implemented by this change.

A stronger diagnosis loop should collect evidence, form competing hypotheses,
run an isolated reproducing experiment, discard disproven hypotheses, then test
the repair against independent checks. Adding more AST edges alone cannot replace
that loop.

The [duplicate-order worked adapter](webhook-idempotency.md) now demonstrates a
bounded part of that loop with actual SQLite probes and SQL observations. Generic
repository packets include a `cross_layer` field for limited Python/SQL source
links. The adapter remains explicit; repository intake never runs it automatically,
and its controlled SQL trace is not production telemetry.

GitHub API references: [check runs and annotations](https://docs.github.com/en/rest/checks/runs)
and [commit statuses](https://docs.github.com/en/rest/commits/statuses).
