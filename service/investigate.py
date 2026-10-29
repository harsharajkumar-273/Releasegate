"""Read-only, one-off repository investigation using an owner-controlled policy."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
from service.github import GitHub
from service.policy import load
from service.worker import verify, InfrastructureError


def investigate(policy_path, project, head, codegraph_root=None, github=None):
    if not re.fullmatch('[0-9a-f]{40}',head):raise ValueError('Use a full committed head SHA')
    registered=load(policy_path)[project]
    config=registered['config']
    if config['target']!='repository':raise ValueError('One-off investigation requires repository mode')
    job={'head':head,'base':config['baseline_sha'],'policy':registered['policy']}
    report=verify(job,config,codegraph_root,github=github or GitHub())
    return {'schema_version':1,'checked_at':datetime.now(timezone.utc).isoformat(),
            'repository':config['repository'],'status':'needs_verification','ready_for_review':False,
            'report':report,
            'scope':'Read-only source investigation at pinned commits. No PR freshness claim, candidate execution, agent invocation, merge, deployment or approval.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--project',required=True)
    parser.add_argument('--head',required=True)
    parser.add_argument('--codegraph-root')
    parser.add_argument('--output',default='artifacts/repository-investigation.json')
    args=parser.parse_args()
    output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    # A failed refresh must not leave a previous success-looking packet in place.
    output.write_text(json.dumps({'status':'unavailable','ready_for_review':False}))
    try:result=investigate(args.policy,args.project,args.head,args.codegraph_root)
    except (OSError,ValueError,KeyError,InfrastructureError,subprocess.SubprocessError):
        print(json.dumps({'status':'unavailable','ready_for_review':False,'error':'Source, policy or provider unavailable'}))
        return 1
    output.write_text(json.dumps(result,indent=2)+'\n')
    info=result['report']['investigation']
    print(json.dumps({'status':result['status'],'source_sha':info['source_sha'],
        'languages':info['source']['languages'],'changed_files':len(info['source']['changed_files']),
        'ci_checks':len(info['ci']['checks']),'confirmed_root_cause':info['confirmed_root_cause'],
        'ready_for_review':False,'output':str(output)},indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
