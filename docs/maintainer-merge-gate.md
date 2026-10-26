# Maintainer handoff: enforce independent repair validation

The project account has group Developer access (30). Pipelines-must-succeed is
already enabled, but it does not require the separate owner-controlled validator.
Do not represent the existing green pipeline as this enforcement.

An authorized Maintainer/Owner must configure a supported required external
status check or independent pipeline execution policy. The integration must:

1. Apply to the incident repair target branches and every new candidate SHA.
2. Trigger the protected private validator from trusted infrastructure, never
   from candidate-controlled scripts with broad credentials.
3. Read the matching validator artifacts and require Docker isolation, protected
   source scope, a genuine fail-before/pass-after regression, existing tests,
   independent contracts and adversarial checks.
4. Bind the result to the current MR head and trusted validator version. Invalidate
   it on a new commit; pending, failed, missing or stale evidence must block merging.
5. Be tested with a controlled rejected candidate and a changed SHA before being
   described as enforced.

No callback endpoint or broad secret has been installed as a placeholder. The
private validator remains owner-only and agent repair MRs remain draft. See
[trusted validation](trusted-validation.md) for the current evidence and limits.
