"""Operator setup for a policy-versioned required GitHub check. Read-only by default."""
import argparse
import json
from urllib.error import HTTPError
from urllib.parse import quote
from service.github import GitHub, status_context
from service.policy import load


def configure(project, github, apply=False, retire_old=False):
    config=project['config'];repo=config['repository'];branch=quote(config['base_ref'],safe='')
    prefix='/branches/'+branch
    current=github.request(repo,prefix)
    if current['commit']['sha']!=config['baseline_sha']:
        raise ValueError('Protected baseline branch moved; review policy before configuring')
    context=status_context(project['policy'])
    try:
        protection=github.request(repo,prefix+'/protection')
    except HTTPError as exc:
        if exc.code!=404:raise
        protection=None
    old=(protection or {}).get('required_status_checks') or {}
    # Preserve all other required checks and protections. Prior recovery policy
    # checks remain required until an operator deliberately retires them.
    checks=list(old.get('checks') or [{'context':x,'app_id':-1} for x in old.get('contexts',[])])
    if not any(x['context']==context for x in checks):checks.append({'context':context,'app_id':-1})
    retired=[]
    if retire_old:
        # A rotated policy never publishes the old context again, so keeping it required blocks
        # every new head. Only superseded recovery contexts are removed; other checks stay.
        retired=[x['context'] for x in checks if x['context'].startswith('recovery/verify/') and x['context']!=context]
        checks=[x for x in checks if x['context'] not in retired]
    result={'repository':repo,'branch':config['base_ref'],'required_context':context,'applied':False,'retired_contexts':retired}
    if apply:
        if protection is None:
            github.request(repo,prefix+'/protection',{'required_status_checks':{'strict':True,'checks':checks},
                'enforce_admins':True,'required_pull_request_reviews':None,'restrictions':None},method='PUT')
        else:
            github.request(repo,prefix+'/protection/required_status_checks',{'strict':True,'checks':checks},method='PATCH')
        actual=github.request(repo,prefix+'/protection/required_status_checks')
        if not actual.get('strict') or context not in actual.get('contexts',[]):
            raise ValueError('Required check setup was not confirmed')
        result['applied']=True
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--project',required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--retire-old',action='store_true',help='drop superseded recovery/verify/* required contexts')
    args=parser.parse_args()
    try:
        print(json.dumps(configure(load(args.policy)[args.project],GitHub(),args.apply,args.retire_old),indent=2))
    except HTTPError as exc:
        print(json.dumps({'applied':False,'provider_status':exc.code,
              'error':'GitHub denied branch-protection access. Check private-repository plan eligibility and administrator permissions.'}))
        raise SystemExit(1)
