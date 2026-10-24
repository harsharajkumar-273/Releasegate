# Cloud Shell deployment runbook

The initial Cloud Run deployment is live at
https://checkout-release-recovery-16890129443.us-central1.run.app .
Public checkout contracts and disabled mutation endpoints were independently
verified on October 21, 2026 (evidence/cloud-public-verification.json).
The candidate routing/rollback script is still tested with stubs; a live cloud
rollback has not been demonstrated. The bootstrap below is for a new service
and refuses to overwrite the existing deployment.

## 1. Read-only readiness check

Open Google Cloud Shell with project gitlab-511604 selected. In a new checkout:

```sh
git clone --branch checkout-release-recovery https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase.git checkout-cloud
cd checkout-cloud
python3 scripts/cloud_preflight.py --project gitlab-511604
```

This reads project status, billing linkage and enabled APIs. It does not attach
billing, enable APIs, or deploy anything. A false check can mean missing setup
or insufficient permission; it does not authorize changing account settings.
Google Pro is separate from Google Cloud billing. Never share credentials.

## 2. First private deployment (explicit action; costs can apply)

After the owner has reviewed the commands, linked billing and authenticated
Cloud Shell, run:

```sh
sh deployment/cloud-shell-setup.sh --apply
```

This enables the three relevant APIs, creates an Artifact Registry repository if
needed, builds the reviewed clean checkout, and deploys a PRIVATE Cloud Run
service. It refuses to overwrite an existing service. It does not attach billing,
grant IAM roles, make the service public, or auto-promote a later candidate.
The active identity needs the relevant build/registry/deployment permissions and
Cloud Run Invoker access for private HTTP verification. Missing permissions
must be resolved by the project owner. Max instances=1 and min instances=0 are
scaling settings, not a spending cap. Builds and image storage can also incur costs.

Successful bootstrap verifies the service with an identity token kept in memory.
It is never printed or stored in the report. Redirects are not followed with
credentials. The public judge-access decision is a separate approval step.

## 3. Later candidate deployment

Build/publish a candidate from a reviewed checkout, then resolve its immutable
Artifact Registry image digest. Use the trusted verifier checkout:

```sh
python3 scripts/cloud_release.py --project gitlab-511604 --region us-central1 --service checkout-release-recovery --image YOUR_IMAGE_DIGEST --tag trial --authenticated
```

The candidate serves real tagged HTTP requests while broad traffic stays on
stable. Failed verification restores named stable traffic only if no other
operator has changed routing. Passing verification waits for human approval.
This is candidate rejection, not recovery from a broad production outage.
The script does not grant IAM or promote traffic. Local SQLite is not cloud
persistence. Cloud execution evidence belongs in the trusted runner's artifacts.

## Protected remote validation

The separate owner-only private validation project has a successful hosted CI
run; see docs/trusted-validation.md and evidence/independent-ci-validation.json.
Required Showcase merge enforcement is not yet configured: settings writes
return HTTP 403 for this account.

Use a separate protected validation project/ref and disposable Docker runner.
Agents must not control its validator, job config, host, or credentials. Fetch
full MR base/head SHAs from trusted GitLab metadata, then provide BASELINE_SHA and
CANDIDATE_SHA to .gitlab/repair-validation.yml. CODEOWNERS alone is insufficient.
The included job is a template, not an already configured protection.

The validator CLI defaults to Docker: fresh read-only sources, no network,
non-root user, no added capabilities, CPU/memory/PID/time limits and no secret
mounts. Local Docker verification passed for MR !1. Docker still needs host
security updates and is not a guarantee against kernel exploits. Pin the runtime
image and runner configuration in the protected validation environment.
