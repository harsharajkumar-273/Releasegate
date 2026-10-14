# Cloud deployment and protected validation

No live cloud deployment has been performed. Requires a Google Cloud project,
billing, authenticated gcloud, Artifact Registry, and an existing stable Cloud
Run service. Google Pro is not a Cloud project. Set up billing yourself; never
share credentials in chat. Public project access is a separate IAM decision.

Build and publish an image from an approved checkout. Resolve its immutable
Artifact Registry digest. Then run from the trusted verification checkout:

```
python3 scripts/cloud_release.py --project YOUR_PROJECT --region us-central1 --service checkout-release-recovery --image YOUR_IMAGE_DIGEST --tag trial
```

The candidate serves real tagged HTTP requests while broad traffic remains on
stable. Independent contracts run against its tagged URL. Failed verification
restores named stable traffic; passing verification waits for human approval.
This is candidate rejection, not proof of recovery from a production outage.
The script never enables public access, changes IAM, or auto-promotes traffic.
Private services require an authenticated HTTP-verification adapter (pending).
Cloud evidence remains in the executing trusted runner's artifact file. SQLite
inside Cloud Run is ephemeral; do not use the local control UI as cloud state.

## Protected validation

Use a separate validation project or protected immutable ref with a disposable
Docker runner. It must own the validator independently of the repair branch.
Provide BASELINE_SHA and CANDIDATE_SHA from trusted GitLab MR metadata, fetch those
objects, then use .gitlab/repair-validation.yml. Repair agents must not write the
validation project. Read-only containers have no network, credentials, extra
mounts, capabilities, or root; resource limits bound normal execution. Docker
still requires host security updates and is not a proof against kernel exploits.

The CLI defaults to Docker and fails closed if unavailable. Local function/test
execution remains only for trusted development inputs. Container verification
is pending because this Mac's Docker daemon is not running. Project permissions,
runner registration, and immutable image pinning must be configured and checked
before claiming protected CI validation.
