"""Load operator-owned project policy; candidate repositories cannot provide it."""
import hashlib
import json
from pathlib import Path
import re
from scripts.targets import get

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_MAX_QUEUED=25
# Only files that can change a verdict bind the policy. Editing the API, client, credentials,
# demos, investigation or reporting code does not rename the required status check.
VERIFIER_FILES=('scripts/validate_repair.py','scripts/adversarial_verify.py','scripts/dynamic_target.py',
                'scripts/targets.py','app/verifier.py','service/worker.py','service/store.py',
                'service/policy.py','service/github.py')


def verifier_sources(root=ROOT):
    root=Path(root)
    found={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in VERIFIER_FILES}
    for p in sorted((root/'targets').rglob('*')):
        if p.is_file() and p.suffix in ('.py','.json'):
            found[str(p.relative_to(root))]=hashlib.sha256(p.read_bytes()).hexdigest()
    return found


def load(path):
    raw=Path(path).read_bytes()
    if len(raw)>100_000:
        raise ValueError('Policy exceeds budget')
    projects=json.loads(raw)['projects']
    if not isinstance(projects,list) or not 1<=len(projects)<=100:
        raise ValueError('Invalid project list')
    verifier=verifier_sources()
    result={}
    for project in projects:
        required={'id','repository','base_ref','baseline_sha','target'}
        if not required<=set(project) or set(project)-required-{'context_target','allowed_authors','max_queued'}:
            raise ValueError('Policy requires explicit repository, branch, baseline SHA and target')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',project['id']):raise ValueError('Invalid project ID')
        if project['id'] in result:raise ValueError('Duplicate project')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',project['repository']):raise ValueError('Invalid GitHub repository')
        if not re.fullmatch(r'[A-Za-z0-9_./-]{1,150}',project['base_ref']) or project['base_ref'].startswith('-'):
            raise ValueError('Invalid base branch')
        if not re.fullmatch('[0-9a-f]{40}',project['baseline_sha']):raise ValueError('Pin a full trusted baseline SHA')
        if project['target']!='repository':get(project['target'])
        if 'allowed_authors' in project:
            authors=project['allowed_authors']
            if (not isinstance(authors,list) or not 1<=len(authors)<=100 or
                    any(not isinstance(a,str) or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})',a) for a in authors) or
                    len({a.lower() for a in authors})!=len(authors)):
                raise ValueError('allowed_authors must list 1-100 distinct GitHub logins')
        if 'max_queued' in project and (type(project['max_queued']) is not int or not 1<=project['max_queued']<=1000):
            raise ValueError('max_queued must be an integer from 1 to 1000')
        if 'context_target' in project:
            if (not isinstance(project['context_target'],str) or
                    not re.fullmatch(r'[A-Za-z0-9_./]+#[A-Za-z0-9_.]+',project['context_target']) or
                    project['context_target'].startswith('/') or
                    '..' in project['context_target'].split('#')[0].split('/')):
                raise ValueError('Use an explicit relative file#symbol context target')
        digest=hashlib.sha256(json.dumps({'project':project,'verifier_sources':verifier},sort_keys=True).encode()).hexdigest()
        result[project['id']]={'config':project,'policy':digest}
    coordinates=[(r['config']['repository'].lower(),r['config']['base_ref']) for r in result.values()]
    if len(coordinates)!=len(set(coordinates)):raise ValueError('Repository/branch maps to multiple policies')
    return result
