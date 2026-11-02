# Worked investigation: duplicate orders after webhook retries

The business invariant is: within an account, one business order key creates one
order. Retrying the same event returns the original order ID. A delivery ID cannot
be reused with a changed order/amount, and the order write and event ledger must
commit together. Different accounts and legitimate different order keys remain
independent. These are explicit assumptions of this example, not inferred rules
for every webhook provider or application.

## What is implemented

`service.crosslayer.extract` adds bounded, source-cited observations to repository
investigation packets: Python literal route mappings/simple route decorators,
functions containing literal SQL, transaction statements, table references and
simple SQL table-level unique/primary-key declarations. Source is parsed, never
imported, during static discovery. Edges carry their matching limitations.
Same-named tables can have several candidates; the extractor does not pretend to
resolve an application's active database or migration state.

`service.idempotency` is an **explicitly selected experiment adapter**. It takes a
standalone directory with exactly `handler.py` and `schema.sql`, invokes
`process_delivery(database, event, fail_after_order=False)`, and observes an actual
temporary SQLite database. It does not run automatically when an AST mentions a
webhook. Arbitrary repository scripts/dependencies are not approved by discovery.

The worked chain is:

```mermaid
flowchart LR
    D[Repeated delivery / event ID] --> R[Declared webhook route]
    R --> H[process_delivery handler]
    H --> T[Observed BEGIN / COMMIT / ROLLBACK]
    T --> O[orders table]
    O --> U[UNIQUE account_id + order_key]
    T --> L[deliveries ledger]
    L --> P[PRIMARY KEY account_id + event_id]
    U --> S[Observed persisted row counts]
    P --> S
```

The JSON `evidence_chains` connects source node IDs and file hashes to each probe's
event IDs, transaction SQL trace, observed SQLite indexes, delivery attempts and
database state. Static links, SQL observations and persisted effects are labeled
separately. Missing transactions/constraints are visible in the faulty fixture.

## Run it

With Docker Desktop running and `python:3.12-slim` available:

```sh
python3 -m service.idempotency --backend docker \
  --output artifacts/webhook-idempotency.json
```

Defaults compare `examples/webhook-orders/broken` against
`examples/webhook-orders/repaired`. Every stage gets a separate copied source
snapshot and temporary database. Containers use the existing read-only source,
no-network, non-root, memory/CPU/PID-limited runner with a writable temporary
filesystem. No GitHub credentials or owner API token are passed to the candidate.

For studying only the checked-in, controlled fixtures:

```sh
python3 -m service.idempotency --backend local \
  --output artifacts/webhook-idempotency-local.json
```

Local execution is refused for other source directories. Docker mode also
requires the narrow two-file adapter contract. Source and response validation,
runtime availability and unchanged snapshots are checked. This is a diagnostic
experiment, not tamper-proof verification of arbitrary malicious Python code.
Candidate code shares the probe interpreter inside its container; therefore a
passing report never grants a generic repository merge approval.

## Experiments and what they establish

Both snapshots receive the same per-run generated event IDs, amounts and order
keys. The trusted probe queries persisted rows and actual SQLite indexes; an
assertion printed by the handler is insufficient. Successful responses must refer
to the actual recorded order ID.

| Probe | Invariant / question |
|---|---|
| Duplicate delivery | Two attempts with the same event create one order and ledger row |
| Lost-response retry | Ignoring the first response and retrying preserves the same effect and order ID |
| Six concurrent duplicates | Simultaneous attempts still create one order and ledger row |
| Different events, same order | Business identity prevents duplicate orders beyond event-ID deduplication |
| Reused event, changed payload | Reject the conflict without another write |
| Same business order, changed amount | Enforce the chosen business conflict policy |
| Exception after order write, then retry | Roll back both effects before retry; leave no orphan order |
| Same IDs in separate accounts | Scope identity by account; do not suppress another account's order |
| Legitimate distinct orders | Preserve independent requests, even with the same amount |
| Direct duplicate SQL writer | The database constraint protects the invariant even when the handler is bypassed |

The faulty fixture blindly inserts in autocommit. The repaired fixture begins a
transaction before checking the delivery ledger, checks payload/business
conflicts, writes order and ledger together, and commits or rolls back. SQLite's
`BEGIN IMMEDIATE` serializes writers in this example. PostgreSQL and other engines
need their own concurrency/transaction adapters; do not transfer this locking
strategy blindly.

Hypothesis results distinguish delivery deduplication, business identity,
atomic transaction behavior, database uniqueness and payload binding. Each links
to reproducing/disproving probes. Multiple source/schema changes occur together,
so a passing comparison supports the controlled fix; it does not isolate one
change as the unique cause of a production incident.

## Boundaries

The route is a declared mapping and the adapter invokes the handler directly.
This does not simulate a signed Stripe HTTP request, a real provider retry queue,
a network timeout, distributed tracing or a hard process/power loss. The lost
response and failure window are deliberately modeled conditions. No new agent
was invoked and neither fixture was produced by a live repair agent.

SQLite traces are actual local SQL observations, not an OpenTelemetry deployment.
External effects such as charging a card or sending email need additional
idempotency/outbox guarantees; a database rollback cannot undo an external call.
Event retention/expiry, production authentication, operational recovery and
schema rollout are outside this worked adapter.

Generic repository mode continues returning `needs_verification`. Passing this
example does not configure an independent generic repository gate, merge, deploy
or change the submitted hackathon application.

[Recorded Docker experiment](../examples/webhook-orders/evidence.json) contains
the source fingerprints, engine hashes, source graph, ten case summaries and
the linked duplicate-delivery chains. Raw SQL traces are in the local artifact.

For the underlying concepts, follow the [reading path](learning-path.md).
