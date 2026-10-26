# Finish publishing (owner-run steps)

Completed product publication and deployment on October 25 (America/Chicago):
MR !4 merged at d512bf0; Cloud Build e7ba40ae-1b2b-4371-af0d-e6dd04cc7c00 built
that source; checkout-release-recovery-00003-ben was verified at zero traffic,
promoted to 100%, and passed all 14 public checks. See evidence/public-release.json.
MR !2 current-policy validation passed in 2987758148. The real refund MR !5 passed
independent pipeline 2987875668. The instructions below are retained as a runbook;
completed operations must not be repeated merely to make a demonstration. These steps
change remote state only when you run them. They never change IAM or merge a repair.
The video remains the owner's task. Do not submit Devpost without its required video.

## 1. Publish the prepared application and private validator

In the Mac application checkout, after reviewing the local commits:

    git -c credential.helper=osxkeychain push -u origin HEAD
    git -C artifacts/checkout-repair-validator -c credential.helper=osxkeychain push https://gitlab.com/harsharajkumar-273/checkout-repair-validator.git main

The application feature branch is trust-layer-generalize. Create a product MR
from that branch into main, check its pipeline and review/merge as the product
owner. This is separate from repair MRs targeting incident branches. Do not
retarget MR !2 to main or merge it as part of this publishing step.

## 2. Existing MR !2 evidence (completed October 25; instructions retained)

Current packaged evidence already records successful private pipeline 2987758148.
Local Docker is not needed for the bridge because validation runs in private CI.
For a future explicit refresh, resume the existing recorded incident:

    python3 scripts/incident_to_repair.py --incident artifacts/cloud-incident.json --apply

Expected final status: awaiting_human_review, with passing adversarial evidence
for the same repair commit. It refreshes independent CI without another Duo
repair. A failure is a blocker to review, not permission to bypass checks.

To publish the fresh proof, first inspect artifacts/evidence.json for the exact
MR number, commit and independent CI URL. Replace the old packaged snapshot only
with genuine fresh evidence; keep the historical connected report as history.
Commit/push the reviewed evidence update before building the public image.

## 3. Build and verify a zero-traffic public-demo candidate

In the existing Cloud Shell checkout (`~/checkout-cloud`), fetch the reviewed
product source. Preserve existing drill artifacts; never reset or clean the tree.
Use main after the product MR and reviewed evidence changes are merged:

    git fetch origin main
    git switch --detach FETCH_HEAD
    git status --short

The tracked checkout must be clean. Then build an image from that exact commit:

    mkdir -p artifacts
    source_sha=$(git rev-parse HEAD)
    image_tag="us-central1-docker.pkg.dev/gitlab-511604/checkout-recovery/checkout:$source_sha"
    gcloud builds submit --project=gitlab-511604 --tag "$image_tag" --format=json . > artifacts/final-build.json
    image_digest=$(python3 -c 'import json; row=json.load(open("artifacts/final-build.json"))["results"]["images"][0]; print(row["name"].split(":")[0]+"@"+row["digest"])')
    python3 scripts/cloud_release.py --project gitlab-511604 --region us-central1 --service checkout-release-recovery --image "$image_digest" --tag final-demo --output artifacts/final-release.json

This uses the existing billing/build setup, creates a tagged revision with zero
broad traffic, and performs live visitor-demo checks. It does not change IAM or
promote. Build/image/service charges can apply. Stop if the build or verification
fails. Expected status: awaiting_human_approval.

Read artifacts/final-release.json, open its candidate_url with `/#challenge`,
and try a custom amount and the rounding trap. Verify existing stable traffic
is still named and retained. Review the actual candidate revision before promotion.

## 4. Promote the verified demo (human operation)

Only after reviewing the candidate and the passing release report:

    candidate_revision=$(python3 -c 'import json; r=json.load(open("artifacts/final-release.json")); assert r["status"]=="awaiting_human_approval"; print(r["candidate_revision"])')
    gcloud run services update-traffic checkout-release-recovery --project=gitlab-511604 --region=us-central1 --to-revisions="$candidate_revision=100"
    python3 scripts/verify_public_demo.py https://checkout-release-recovery-16890129443.us-central1.run.app --output artifacts/final-public-demo.json

Keep the build, release and public-check reports. If the public check fails, use
the exact stable_traffic recorded in final-release.json to restore the reviewed
previous routing. Never use a guessed revision or overwrite another operator's
newer routing decision.

## 5. Optional second live incident, then freeze

Follow docs/refund-demo.md to enable the new refund flow, publish its dedicated
incident branch and collect a real refund MR/CI run. The completed run is recorded in evidence/refund-repair.json; do
not confuse its real agent evidence with the separate locally generated patch experiments. The
existing checkout run remains the submission's established live evidence.

Confirm the saved checkout catalog flow matches the repo version. Required
independent merge enforcement still requires a Maintainer and working integration;
it is documented as unconfigured rather than claimed. Preserve that limitation.

Finish the public under-three-minute video, review docs/submission.md against the
actual evidence, and complete Devpost before October 27 at 8 AM CDT. Aim for
October 26. Freeze the reviewed source and image digest used in the submission.
