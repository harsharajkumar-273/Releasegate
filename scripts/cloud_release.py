"""Deploy a tagged Cloud Run candidate, verify HTTP behavior, hold for approval.

Requires an existing stable service, image digest, and authenticated gcloud.
Never grants IAM access or promotes production traffic automatically.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.verify_live import developer_identity
from scripts.verify_public_demo import verify_demo


def traffic_spec(service):
    traffic = service.get('status', {}).get('traffic', [])
    weights = {}
    for entry in traffic:
        if entry.get('percent', 0) > 0:
            revision = entry.get('revisionName')
            if not revision:
                raise ValueError('Stable traffic must resolve to named revisions')
            weights[revision] = weights.get(revision, 0) + entry['percent']
    if sum(weights.values()) != 100:
        raise ValueError('Existing stable traffic must sum to 100 percent')
    return ','.join(f'{key}={value}' for key, value in sorted(weights.items()))


def gcloud(args):
    result = subprocess.run(['gcloud', *args], text=True, capture_output=True, timeout=180)
    if result.returncode:
        raise RuntimeError('gcloud operation failed: '+result.stderr[-2000:])
    return json.loads(result.stdout) if result.stdout.strip() else {}


def release(project, region, service, image, tag, execute=gcloud, verify=None, authenticated=False):
    for value in (project, region, service, tag):
        if not re.fullmatch('[a-z][a-z0-9-]{0,62}', value):
            raise ValueError('Invalid resource name')
    if not re.fullmatch(r'[a-z0-9.-]+/[a-zA-Z0-9_./-]+@sha256:[0-9a-f]{64}', image):
        raise ValueError('An immutable container image digest is required')
    common = ['--project', project, '--region', region, '--format=json', '--quiet']
    before = execute(['run', 'services', 'describe', service, *common])
    stable = traffic_spec(before)
    result = {'schema_version': 1, 'service': service, 'image': image, 'stable_traffic': stable, 'status': 'pending'}
    def restore_stable():
        # Never overwrite a different operator's newer routing decision.
        try:
            current = execute(['run', 'services', 'describe', service, *common])
            if traffic_spec(current) != stable:
                result['status'] = 'routing_changed_external_review_required'
                return False
            execute(['run', 'services', 'update-traffic', service, '--to-revisions', stable, *common])
            return True
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired):
            result['status'] = 'routing_restore_failed_manual_action_required'
            return False
    execute(['run', 'deploy', service, '--image', image, '--no-traffic', '--tag', tag,
             '--max-instances=1', '--min-instances=0', '--concurrency=16', *common])
    try:
        deployed = execute(['run', 'services', 'describe', service, *common])
        entry = next(row for row in deployed['status']['traffic'] if row.get('tag') == tag)
        result['candidate_revision'] = entry['revisionName']
        result['candidate_url'] = entry['url']
        if verify is None:
            evidence = verify_demo(entry['url'], developer_identity() if authenticated else None)
            accepted = evidence.get('passed') is True
        else:
            evidence = verify(entry['url'])
            accepted = evidence.get('passed') is True
        result['verification'] = evidence
        if accepted:
            result['status'] = 'awaiting_human_approval'
        else:
            if restore_stable():
                result['status'] = 'candidate_rejected_stable_retained'
    except (KeyError, StopIteration, ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        if restore_stable():
            result['status'] = 'verification_error_stable_restored'
        result['error'] = str(exc)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('project', 'region', 'service', 'image', 'tag'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--authenticated',action='store_true')
    parser.add_argument('--output', default='artifacts/cloud-release.json')
    args = parser.parse_args()
    try:
        result = release(args.project, args.region, args.service, args.image, args.tag, authenticated=args.authenticated)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        result = {'status': 'deployment_failed', 'error': str(exc)}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['status'] == 'awaiting_human_approval' else 1)
