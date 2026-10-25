# Architecture

## Actual GitLab agent workflow

Issue #2 mention → static investigator reads incident/discount-tax remotely →
repair component fetches that branch → regression commit → fixed application
commit → publish repair branch → draft MR targeting incident/discount-tax → CI.
MR !1 at 729c4e8 is a real output of that flow. The main branch originally held
only onboarding; explicit source/target configuration avoids inspecting it.
No merge or deployment occurs inside the repair flow.

## Independent verification and product evidence

The trusted validator compares allowed files and runs new regressions against
fresh defective and repaired checkouts. Docker stages mount source read-only,
remove network/capabilities and bound resources. Existing tests and 131 pricing
cases must also pass. The validator records source fingerprints. The collector
requires clean checkouts at the published MR base/head, matches those fingerprints,
and fetches CI state from GitLab. It atomically emits a sanitized snapshot.

The local web app reads that bundle, labels its timestamp, and supports local
review receipts keyed to its complete digest. Changed evidence requires a new
review. These receipts do not alter GitLab approvals or production traffic.
The production image serves the checked-in public snapshot read-only.

## Local lab

Fixture calculators → independent literal acceptance fixtures → exclusive local
revision evaluation → incident and event evidence. The faulty local calculator
is never served concurrently over HTTP. No CI or agent is invoked by lab buttons.
SQLite transactions preserve local state and deduplicate the last 1000 events;
UI snapshots retain 100 events/incidents. Release request tokens, JSON/origin and
local Host checks defend browser mutation routes. Local receipts are not user
authentication and are disabled in production.

## Separate deployment stage

scripts/cloud_release.py prepares a tagged, zero-broad-traffic Cloud Run candidate,
checks real HTTP outcomes, and restores stable routing on failure. Passing
verification waits for human approval. This code has unit tests with stubbed
cloud commands; that automated release script is not claimed as live proof.
The public Cloud Run application is deployed, and the owner-operated private
rollback drill was completed separately. Protected remote
validation project/runner settings remain an external integration requirement.
