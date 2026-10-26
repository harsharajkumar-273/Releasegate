"""One command: fetch real MR sources, isolate verification, refresh evidence.

Fixed public project. No credentials, cloud writes, merges, or agent invocation.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.collect_evidence import get
from scripts.validate_repair import validate
from scripts.adversarial_verify import attack
from scripts.repair_targets import for_branch

ROOT=Path(__file__).resolve().parents[1]
REPOSITORY='https://gitlab.com/gitlab-ai-hackathon/transcend-october-2026/43176085/showcase.git'


def git(args):
    result=subprocess.run(['git',*args],capture_output=True,text=True,timeout=60)
    if result.returncode:
        raise RuntimeError('Public source checkout failed: '+result.stderr[-1000:])


def verify_published(output_dir, mr_iid=1):
    if type(mr_iid) is not int or not 1 <= mr_iid <= 1000000:
        raise ValueError('Invalid merge request number')
    output_dir=Path(output_dir).resolve()
    output_dir.mkdir(parents=True,exist_ok=True)
    mr=get(f'/merge_requests/{mr_iid}')
    base=mr['diff_refs']['base_sha']
    head=mr['sha']
    if any(not re.fullmatch('[0-9a-f]{40}',sha) for sha in (base,head)):
        raise ValueError('Invalid published commit IDs')
    target=for_branch(mr['target_branch'])
    if mr['state']!='opened':
        raise ValueError('Expected open incident repair MR')
    print('Fetching published baseline and repair commits...',flush=True)
    with tempfile.TemporaryDirectory(prefix='published-repair-') as directory:
        workspace=Path(directory)
        repository=workspace/'repository'
        baseline=workspace/'baseline'
        candidate=workspace/'candidate'
        git(['clone','--quiet','--no-checkout',REPOSITORY,str(repository)])
        for sha,path in ((base,baseline),(head,candidate)):
            git(['-C',str(repository),'worktree','add','--quiet','--detach',str(path),sha])
        print('Running independent read-only Docker stages...',flush=True)
        report=validate(baseline,candidate,backend='docker',target=target)
        if report.get('passed'):
            print('Running adversarial verifier on the candidate...',flush=True)
            report['adversarial']=attack(candidate,backend='docker',target=target)
            if not report['adversarial']['passed']:
                report['passed']=False
                report['reason']='Adversarial verifier broke the candidate'
        report_path=output_dir/'isolated-duo-repair.json'
        temporary=report_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(report,indent=2))
        temporary.replace(report_path)
        # Collector refreshes MR metadata again and rejects a changed head.
        command=[sys.executable,str(ROOT/'scripts/collect_evidence.py'),
                 '--mr',str(mr_iid),
                 '--baseline',str(baseline),'--candidate',str(candidate),
                 '--validation',str(report_path),'--output',str(output_dir/'evidence.json')]
        result=subprocess.run(command,cwd=ROOT,timeout=90,capture_output=True,text=True)
        if result.returncode:
            raise RuntimeError('Verification did not pass or the MR changed; evidence is not eligible for approval')
        evidence=json.loads((output_dir/'evidence.json').read_text())
        print(json.dumps({'passed':True,'candidate_sha':head,'property_cases':report['property_cases'],
                          'evidence':str(output_dir/'evidence.json')},indent=2))
        return evidence


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',default=str(ROOT/'artifacts'))
    parser.add_argument('--mr',type=int,default=1)
    args=parser.parse_args()
    try:
        verify_published(args.output_dir,args.mr)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.TimeoutExpired) as exc:
        print(json.dumps({'passed':False,'error':type(exc).__name__,'message':str(exc)},indent=2))
        raise SystemExit(1)
