# Review remediation status — October 21

Implemented and tested:
- Fresh stage copies and source mutation rejection; read-only Docker backend.
- Independent integer oracle with 128 fresh random inputs plus 3 fixed fixtures.
- Required incident assertion, fail-before/pass-after and existing-suite checks.
- Report fingerprints bind baseline and candidate source inventories to evidence.
- GitLab snapshot checks MR head/base SHAs, allowed files, target and passing CI.
- Local review receipts bound to exact bundle; stale and conflicting decisions rejected.
- Event-ID conflicts return 409; JSON/origin/CSRF checks and local Host protection.
- Five-second socket timeouts, bounded concurrent handlers and local retention.
- Storage errors return 503; negative lengths return 400; no import-created DB.
- Persistent local evidence, separate external assets, strict CSP, responsive UI.
- Production image excludes defect fixtures and disallows enabling demo mutations.
- Real Duo session produced MR !1; independent container verification completed.

Remaining integration boundaries:
- The protected validation job template still requires an independent protected
  GitLab project/ref and runner configuration; ordinary MR CI is not equivalent.
- Docker and prompt restrictions do not prove general hostile-code safety.
- Fractional-cent rounding is explicitly half-up in the original working app
  and the repaired app; the independent oracle follows that contract.
- Cloud deployment, tagged HTTP candidate verification and promotion are separate.
- One known incident is demonstrated, not a statistically meaningful agent benchmark.
