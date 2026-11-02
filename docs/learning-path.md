# Reading path: repository reasoning, retries and idempotency

Read in this order. Start with the concrete webhook problem, then databases and
observability, then how an agent should select and test evidence. Each exercise
connects the article to our [worked example](webhook-idempotency.md).

## 1. Webhooks and delivery behavior

[Stripe: Receive events in your webhook endpoint](https://docs.stripe.com/webhooks)
explains the delivery integration, retries, duplicate handling and endpoint
behavior. Focus on automatic retries and duplicate-event handling. A delivery
attempt, provider event and business operation are different identities.

Exercise: draw two attempts for one event. Explain why losing an HTTP response
does not establish whether the handler committed its database work. Our adapter
models the retry by ignoring the first result; it does not contact Stripe.

## 2. Safe retries and intent

[AWS Builders' Library: Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
explains client intent, idempotency tokens and failure ambiguities. Read it before
designing a deduplication key. Our exercise distinguishes account + delivery ID
from account + business order key.

Exercise: why must two orders with identical amounts remain separate? Why must
an event ID reused with a changed amount be treated differently from a retry?
Run the `distinct_orders` and `payload_conflict` probes and compare them.

[Stripe: Idempotent requests](https://docs.stripe.com/api/idempotent_requests)
is a concrete API example of retry keys and response behavior. Outbound Stripe
API idempotency and inbound webhook deduplication are separate concerns; our
example implements an application-side ledger, not Stripe's retention rules.

## 3. Transactions and partial failure

[PostgreSQL tutorial: Transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html)
introduces atomic groups of database operations, commit and rollback. Read this
even though the runnable exercise uses SQLite; it establishes the core idea.

Exercise: list the state after an exception between inserting the order and
inserting the delivery ledger. Compare autocommit with one encompassing
transaction. Inspect `crash_then_retry` in the report: the broken fixture leaves
an orphan order; the repaired fixture should have zero rows before retry.

## 4. Database constraints and concurrent writers

[PostgreSQL: Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)
explains unique, primary-key, foreign-key and non-null constraints. Focus on
composite unique keys and how nullable columns affect uniqueness.

Exercise: explain the different purposes of `UNIQUE(account_id, order_key)` and
`PRIMARY KEY(account_id, event_id)`. Why does a “check then insert” in application
code not automatically protect all other writers? Our direct-SQL probe bypasses
the handler and tests the database constraint itself.

[SQLite: Isolation](https://www.sqlite.org/isolation.html) explains visibility
between connections and SQLite's transaction behavior. Connect this to our six
concurrent handler calls and `BEGIN IMMEDIATE`; another database may require a
different concurrency strategy.

[SQLite: UPSERT](https://www.sqlite.org/lang_upsert.html) explains conflict-aware
inserts. Treat it as a follow-up implementation tool, not a replacement for
deciding the business invariant or the transaction boundary.

Exercise: a uniqueness constraint alone may reject a duplicate instead of
returning the original successful response. Explain what the ledger lookup adds.

## 5. Runtime evidence and trace context

[OpenTelemetry: Traces](https://opentelemetry.io/docs/concepts/signals/traces/)
explains spans and the execution path of a request.
[Context propagation](https://opentelemetry.io/docs/concepts/context-propagation/)
explains how context travels between components.

Exercise: identify separate roles for a delivery ID, business order key and trace
ID. Retries can have different trace IDs while representing the same operation.
Which spans would you want around receipt, handler execution, database transaction
and acknowledgement? Do not place secrets or customer data into trace attributes.
Our SQL callback trace is a local experiment observation; OTel instrumentation
and live telemetry ingestion are future integration work.

## 6. What code graphs can and cannot establish

[GitHub: Introducing stack graphs](https://github.blog/open-source/introducing-stack-graphs/)
explains language name-binding relationships and precise navigation. Use it to
understand why resolving a call/reference is more involved than finding matching
names in an AST.

Exercise: compare a static `contains_sql` edge with an observed SQL statement and
a persisted row count. Which one tells you what might execute? Which establishes
an observed effect in one experiment? Which still cannot prove all production
executions behave the same way? Read the confidence labels in `cross_layer`.

## 7. Evidence selection for an AI reasoning loop

[Anthropic: Effective context engineering for AI agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)
discusses selecting useful context and retrieving information as an agent works.
Read this after you understand the example, so “context” means specific evidence
rather than a large repository dump.

Exercise: construct a packet with five items: incident symptom, relevant source
citations, a database invariant, an observed failure, and a competing explanation.
Write what experiment would disprove your preferred explanation. Separate facts,
static guesses, runtime observations and unknowns. The worked adapter constructs
bounded hypothesis results; it does not invoke an LLM or claim production root
cause identification.

## Hands-on sequence in this repository

1. Read `examples/webhook-orders/broken/handler.py` and `schema.sql`; predict the
   duplicate and partial-write behavior before running anything.
2. Run `python3 -m service.idempotency --backend docker` from the repository root.
3. Open `artifacts/webhook-idempotency.json`. Inspect `hypotheses`, each stage's
   `observations.cases`, `sql_trace`, and `evidence_chains`.
4. Read the repaired handler/schema. Explain why both application behavior and
   database invariants matter. Passing this exercise is not a universal proof.
5. Run `python3 -m unittest tests.test_idempotency_investigation -v`.
6. Sketch the owner-controlled runtime adapter a real Node/PostgreSQL repository
   would need: fixture setup, dependency image, safe credentials, reproducing
   requests, observations and independent acceptance checks.

Keep the original contracts/tests intact while learning. Add a separate scratch
example for variations; do not weaken verification to make an experiment pass.
