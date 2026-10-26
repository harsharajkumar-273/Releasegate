# Submission-day checks — October 26, 2026

- Fourteen fresh public demo checks passed. See evidence/submission-day-public-check.json.
- Checkout, refund and slug released catalog definitions match the repository byte for byte.
  See evidence/submission-catalog-check.json.
- All 162 local unit tests passed after the narrow slug policy and scheduled monitor additions.
- The hourly live canary is active; its first real GitLab job passed 55 semantic HTTP probes.
  See evidence/live-canary.json and the linked job in the README.
- The previously published judge guide, README evidence table, submission text and recording outline remain available.
- Removed decorative Claude Code footer lines from product MR descriptions !3 and !4.
  Current repair MR descriptions !2 and !5 had no such footer. Accurate agent
  provenance, technical descriptions and authored commit history are preserved.

- Both accepted repair commits passed final-policy revalidation: checkout pipeline
  2991006544 and refund pipeline 2991006619, validator commit 3354d33.
- A real non-money Duo candidate was independently rejected: slug MR !9 at
  66144b7, private pipeline 2991000531. evidence/duo-rejection.json includes
  a Docker-observed leading-whitespace counterexample. It remains unmerged.

- The second and final slug attempt passed: real Duo MR !10 at cebd85d,
  independent pipeline 2991035435, 131 function cases and nine adversarial groups.
  evidence/slug-repair.json records the exact source and isolation checks. No
  further slug repair attempts were made; neither slug MR was merged or deployed.

## Owner/access boundaries

Video recording/upload remains excluded from assistant work. The required public
YouTube video must be added to the Devpost form before submission. The in-app
Devpost browser is signed out; the assistant has not submitted the entry.

Required independent merge enforcement still needs a Maintainer. Developer access
cannot configure it. The concrete handoff is docs/maintainer-merge-gate.md. No
placeholder gate or passing status has been installed.

Do not claim a real Duo rejection unless the independent verifier rejects an
actual agent-generated candidate. Controlled experiment patches stay labeled
as controlled experiments.

## Live dashboard scope

The scheduled canary is visible through the public GitLab job history and
README report links. The Cloud Run dashboard still serves its pinned, dated
snapshot; it has not been redeployed with a new live-monitor timestamp widget.

## Freeze before the deadline

After the final video and Devpost review, record the submitted main commit and
immutable Cloud Run image in the form or a final release reference. Do not edit
submitted source, video or linked proof during judging. The existing deployed
product image remains pinned in evidence/public-release.json; source-only
submission documentation and monitor commits do not imply a runtime redeployment.
