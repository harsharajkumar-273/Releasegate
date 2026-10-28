"""Trusted GitHub metadata/status adapter. No candidate-provided URLs or commands."""
import json
import os
import re
import subprocess
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class GitHub:
    def __init__(self):
        self.token=os.environ.get('RECOVERY_GITHUB_TOKEN')
        if not self.token:
            self.token=subprocess.check_output(['gh','auth','token'],text=True,timeout=10,stderr=subprocess.DEVNULL).strip()
        if not self.token:raise ValueError('Trusted GitHub credentials unavailable')
        self.open=build_opener(NoRedirect()).open

    def request(self, repository, suffix, data=None, method=None):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository):raise ValueError('Invalid repository')
        request=Request('https://api.github.com/repos/'+repository+suffix,
            method=method,
            headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json','Content-Type':'application/json'},
            data=None if data is None else json.dumps(data).encode())
        with self.open(request,timeout=15) as response:raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError('GitHub response exceeds budget')
        return json.loads(raw)

    def pull(self, config, number):
        row=self.request(config['repository'],'/pulls/'+str(number))
        if row['base']['repo']['full_name'].lower()!=config['repository'].lower() or row['base']['ref']!=config['base_ref']:
            raise ValueError('Pull request does not target the trusted repository/branch')
        return {'head':row['head']['sha'],'base':row['base']['sha'],
                'active':row['state']=='open' and not row.get('merged',False)}

    def publish(self, config, job, decision):
        # A remote fresh read precedes every status publication. Never publish stale success.
        current=self.pull(config,job['number'])
        if current['head']!=job['head'] or current['base']!=job['base'] or not current['active']:
            return False
        state=('success' if decision['merge_allowed'] else
               'failure' if decision['status'] in ('rejected','cancelled','stale') else
               'error' if decision['status']=='infrastructure_failed' else 'pending')
        self.request(config['repository'],'/statuses/'+job['head'],{
            'state':state,'context':status_context(decision['policy']),
            'description':'Trusted verification: '+decision['status']})
        return True


def status_context(policy):
    return 'recovery/verify/'+policy[:16]
