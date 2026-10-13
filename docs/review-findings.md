# October 13 review remediation

## Implemented

- Separate temporary checkout per gate stage; reject source mutations.
- 128 fresh randomized pricing inputs checked with independent integer arithmetic.
- Require the current incident's explicit total(10000,20,10)==8800 assertion.
  This syntactic requirement is narrow and does not establish arbitrary test semantics.
- Event ID/scenario conflicts produce HTTP 409.
- JSON content type, same-origin checks, cross-site denial, per-server request
  token for release mutations; token is a CSRF control, not user authentication.
- Five-second socket timeout and 32 concurrent handler slots.
- Storage failures produce 503; negative lengths produce 400.
- No database created during import; default database anchored to repository.
- Bounded local retention: 1000 events/incidents/request IDs; snapshot shows last
  100 events/incidents. Deduplication expires after eviction, not infinite history.
- Removed invented CI-pass and publicly-served-candidate claims.
- Investigation component no longer has run_command.
- Branch/MR pipeline deduplication rules; script entry points work consistently.
- Separate defective source fixture and preparation command for real agent repair.

## Still requires implementation or external validation

- Hostile code isolation. Fresh copies and mutation checks are NOT an OS sandbox:
  arbitrary Python may write outside its checkout or forge runner output.
- Credentials-free, network-restricted read-only runner and protected validation
  source for real repair MR CI. CODEOWNERS alone cannot enforce protection.
- Defective GitLab branch, live Duo session, repair MR, and platform YAML validation.
- Cloud deployment, actual served incident, scanned production image.
- Fixed acceptance cases are not secret; randomized properties resist hardcoded
  fixtures but cannot guarantee absence of adversarial behavior.
- Local simulated defect still resides in controller and ships in the current
  image; demo mutation routes remain off by default. Production separation pending.
- Controller evaluation is a fixture smoke test, not a useful agent benchmark.
- CSP still allows inline script/style pending asset extraction.
