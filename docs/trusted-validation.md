# Independent GitLab CI validation

The separate private project is:
https://gitlab.com/harsharajkumar-273/checkout-repair-validator

Its protected main branch contains the trusted validator and CI configuration.
The membership API was checked: only the owner (Harsha Raj Kumar) is a member;
the hackathon Duo service account is not a member. No local laptop runner was
registered. The job uses an ephemeral GitLab-hosted Linux runner and TLS-enabled
Docker-in-Docker. The inner candidate containers remain read-only, networkless,
non-root, and resource-limited. They receive neither GitLab tokens nor Docker
client certificates. Temporary source trees are under the build directory shared
with the Docker service, not the job container's private /tmp filesystem.

## Demonstrated run

Pipeline 2970589605, job 17338237305, passed on trusted validator commit
`a5e3ad613081cb02f40e9d4da05f4bfbd19ba8f7`.
The job fetched public MR !1, verified repair commit
`729c4e82d67c0c50cc8ffae80deb14f026c280cb`, and passed fail-before/pass-after,
existing tests, unchanged source, and 131 independent pricing cases.
See `evidence/independent-ci-validation.json` for sanitized results that judges
can inspect without membership in the private project. The standalone example
configuration is `.gitlab/repair-validation.yml`; it is not included into the
agent-editable Showcase pipeline.

The first hosted attempt failed to connect to Docker because the subprocess
sanitizer omitted Docker TLS transport settings. The corrected client receives
only PATH plus DOCKER_HOST, DOCKER_TLS_VERIFY and DOCKER_CERT_PATH; these settings
are not forwarded as candidate container environment variables or mounts.
A regression test verifies this separation. No pricing checks were relaxed.

## Remaining enforcement boundary

This independently executed CI job does NOT yet block Showcase merges.
The current account has group Developer access (30). An authenticated request
preserving the existing project setting returned HTTP 403, so the account
cannot configure the required project-level merge integration through the API.
Pipelines must succeed is enabled, but external-status enforcement is false and
no external status check is registered. No agent or token permissions were
expanded to work around that restriction.

A hackathon Maintainer/Owner must configure an appropriate integration: a
working authenticated callback/trigger, trusted reporting outside candidate
containers, validation bound to the current MR SHA, and a required merge check.
Alternatively, an administrator can enforce an independently controlled pipeline
execution policy. Do not enable a placeholder status check or report a pass
without reading the matching successful trusted artifacts.

Do not put a broad personal token in candidate pipelines, grant the agent access
to this project, or claim automatic merge protection from the green job alone.
One successful repair is evidence of this case, not a reliability benchmark.
