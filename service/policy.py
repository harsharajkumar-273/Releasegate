"""Load operator-owned project policy; candidate repositories cannot provide it."""
import hashlib
import json
from pathlib import Path
import re
from scripts.targets import get

ROOT=Path(__file__).resolve().parents[1]


def load(path):
    raw=Path(path).read_bytes()
    if len(raw)>100_000:
        raise ValueError('Policy exceeds budget')
    projects=json.loads(raw)['projects']
    if not isinstance(projects,list) or not 1<=len(projects)<=100:
        raise ValueError('Invalid project list')
    verifier={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted((ROOT/'scripts').glob('*.py'))}
    for p in sorted((ROOT/'targets').rglob('*')):
        if p.is_file() and p.suffix in ('.py','.json'):
            verifier[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted((ROOT/'service').glob('*.py')):
        verifier[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
    verifier['app/verifier.py']=hashlib.sha256((ROOT/'app/verifier.py').read_bytes()).hexdigest()
    result={}
    for project in projects:
        if set(project)!={'id','repository','base_ref','baseline_sha','target'}:
            raise ValueError('Policy requires explicit repository, branch, baseline SHA and target')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',project['id']):raise ValueError('Invalid project ID')
        if project['id'] in result:raise ValueError('Duplicate project')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',project['repository']):raise ValueError('Invalid GitHub repository')
        if not re.fullmatch(r'[A-Za-z0-9_./-]{1,150}',project['base_ref']) or project['base_ref'].startswith('-'):
            raise ValueError('Invalid base branch')
        if not re.fullmatch('[0-9a-f]{40}',project['baseline_sha']):raise ValueError('Pin a full trusted baseline SHA')
        get(project['target'])
        digest=hashlib.sha256(json.dumps({'project':project,'verifier_sources':verifier},sort_keys=True).encode()).hexdigest()
        result[project['id']]={'config':project,'policy':digest}
    coordinates=[(r['config']['repository'].lower(),r['config']['base_ref']) for r in result.values()]
    if len(coordinates)!=len(set(coordinates)):raise ValueError('Repository/branch maps to multiple policies')
    return result
