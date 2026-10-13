# Architecture and milestone boundaries

## Implemented locally

Python checkout application → independent contract fixtures → local revision
router → incident evidence. Standard-library HTTP server serves the lab UI.
The intentionally defective calculator charges 9000 instead of 8800 cents for
subtotal=10000, discount=20%, tax=10%. Existing basic tests miss this interaction;
independent acceptance checks expose it. Recovery restores the previous revision.
Duplicate release events are deduplicated transactionally. Missing evidence holds
promotion. The HTTP server stores local state in SQLite; evidence and event
deduplication survive restart. Tests may use an in-memory controller.

## Not yet implemented or validated

- Real GitLab Duo execution, registration, triggers, and repair MRs.
- Real Cloud Run deployments, revision routing, metrics, or cloud rollback.
- Shared cloud persistence and distributed event deduplication across hosts.
- Protected independent verification executed outside the repair branch.
- Signed artifact provenance, scanned containers, and production approvals.
- Agent-produced regression tests and measured agent repair success.

The checked-in Duo flow is a configuration draft based on official GitLab v1
flow documentation. It must be registered and exercised on the provisioned
hackathon project. It does not automatically execute by existing in the repo.
The CI pipeline packages containers with Docker-in-Docker, which requires a
compatible runner. Cloud deployment is deliberately a separate next milestone.

## Intended cloud workflow

MR → CI → immutable container → tagged Cloud Run candidate → independent HTTP
journeys → release decision. Failed candidate never receives broad traffic;
previous stable revision remains available. Incident triggers Duo investigation
and a repair branch. Protected CI checks verify the original defective commit
fails the new regression test and the repaired commit passes. Human approval
promotes the verified candidate. Use fixed service/revision allowlists and
short-lived identity; repair agents do not receive cloud write credentials.

## References

- https://docs.gitlab.com/user/duo_agent_platform/flows/custom_flows_schema/
- https://docs.gitlab.com/user/duo_agent_platform/flows/claude-edit-v1-flow-registry/
- https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration

## Second milestone: repair evidence

The lab exports versioned incident JSON and supports deterministic reproduction.
The differential repair validator compares baseline/candidate inventories before
execution, rejects protected-file changes and symlinks, runs the new regression
against both versions, and independently checks baseline acceptance fixtures.
Tests cover a verified repair, fake reproduction, invalid imports, unchanged
faulty code, and modified contracts. This gate does not create repairs or pretend
to be Duo. Credential-free subprocesses and timeouts reduce accidental leakage
and hangs but are not an OS security sandbox.
