"""Collect public GitLab evidence and bind validation to fetched source trees."""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.validate_repair import inventory
from scripts.repair_targets import for_branch
from scripts.targets import CHECKOUT

PROJECT = 87405874
API = f'https://gitlab.com/api/v4/projects/{PROJECT}'


def get(path):
    with urlopen(API + path, timeout=20) as response:
        raw = response.read(1000001)
    if len(raw) > 1000000:
        raise ValueError('GitLab response exceeds limit')
    return json.loads(raw)


def fingerprint(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def git_sha(path):
    return subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip()


def allowed_diff(row, target=CHECKOUT):
    path = row.get('new_path', '')
    if row.get('deleted_file') or row.get('renamed_file'):
        return False
    if path == target.file:
        return True
    # The independent inventory gate separately ensures regression files are new.
    import re
    return bool(re.fullmatch(r'tests/regressions/(?:__init__|test_[A-Za-z0-9_]+)\.py', path))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True)
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--validation', default='artifacts/isolated-duo-repair.json')
    parser.add_argument('--output', default='artifacts/evidence.json')
    parser.add_argument('--mr',type=int,default=1)
    args = parser.parse_args()
    if not 1 <= args.mr <= 1000000:
        parser.error('Invalid merge request number')
    mr = get(f'/merge_requests/{args.mr}')
    target = for_branch(mr['target_branch'])
    diffs = get(f'/merge_requests/{args.mr}/diffs?per_page=100')
    baseline, candidate = Path(args.baseline), Path(args.candidate)
    validation = json.loads(Path(args.validation).read_text())
    def clean_checkout(path):
        tracked_clean = subprocess.run(['git','-C',str(path),'diff','--quiet','HEAD','--']).returncode == 0
        untracked = subprocess.check_output(['git','-C',str(path),'ls-files','--others','--exclude-standard'],text=True).strip()
        return tracked_clean and not untracked
    bound = (clean_checkout(baseline) and clean_checkout(candidate)
             and validation.get('baseline_fingerprint') == fingerprint(inventory(baseline))
             and validation.get('candidate_fingerprint') == fingerprint(inventory(candidate))
             and git_sha(candidate) == mr['sha']
             and git_sha(baseline) == mr['diff_refs']['base_sha'])
    files = [row['new_path'] for row in diffs]
    pipeline = mr.get('head_pipeline') or {}
    adversarial = validation.get('adversarial') or {}
    ready = bound and validation.get('passed') is True and adversarial.get('passed') is True and validation.get('backend') == 'docker' and pipeline.get('status') == 'success' and bool(diffs) and len(diffs)<100 and all(allowed_diff(row,target) for row in diffs) and validation.get('target') == target.id and mr['state'] == 'opened'
    stages = {key: {'exit_code': validation.get(key, {}).get('exit_code'), 'source_unchanged': validation.get(key, {}).get('source_unchanged')} for key in ('before','after','existing_tests','contracts')}
    data = {'schema_version': 1, 'collected_at': datetime.now(timezone.utc).isoformat(),
            'ready_for_review': bool(ready), 'target':target.id, 'repair': {'iid':args.mr,'sha': mr['sha'], 'base_sha': mr['diff_refs']['base_sha'], 'url': mr['web_url'], 'title': mr['title'], 'source_branch': mr['source_branch'], 'target_branch': mr['target_branch'], 'state': mr['state'], 'draft': mr['draft'], 'files': files},
            'pipeline': {'status': pipeline.get('status'), 'url': pipeline.get('web_url')},
            'validation': {'passed': validation.get('passed'), 'backend': validation.get('backend'), 'bound_to_source': bound, 'stages': stages, 'property_cases': validation.get('property_cases'),
                          'adversarial': {'passed': adversarial.get('passed'), 'seed': adversarial.get('seed'), 'attacks': [{'name': a.get('name'), 'passed': a.get('passed')} for a in adversarial.get('attacks', [])]}},
            'scope': 'One published Duo repair. Local Docker validation; protected remote gate and cloud deployment remain separate.',
            'cloud': {'status': 'not_deployed'}}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2))
    temporary.replace(output)
    print(json.dumps({'ready_for_review': ready, 'bound_to_source': bound, 'sha': mr['sha'], 'output': str(output)}, indent=2))
    raise SystemExit(0 if ready else 1)
