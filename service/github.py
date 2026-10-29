"""Trusted GitHub metadata/status adapter. No candidate-provided URLs or commands."""
import json
import os
import re
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class ProviderError(OSError):
    """Safe diagnostic: never retain response bodies, URLs or credentials."""
    def __init__(self, category, status=None):
        self.category = category
        self.status = status
        super().__init__('GitHub provider: '+category)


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
        # Reads are safe to retry. Writes use the durable outbox instead, because
        # a lost response does not establish whether the provider accepted them.
        attempts=3 if data is None and method in (None,'GET') else 1
        for attempt in range(attempts):
            try:
                with self.open(request,timeout=8) as response:raw=response.read(2_000_001)
            except HTTPError as exc:
                transient=exc.code in (429,500,502,503,504)
                exc.close()
                if transient and attempt+1<attempts:
                    time.sleep(0.25*(2**attempt));continue
                # Preserve HTTPError semantics for existing branch setup code,
                # including its expected 404 and private-plan 403 handling.
                raise
            except (URLError,TimeoutError,ConnectionError) as exc:
                if attempt+1<attempts:
                    time.sleep(0.25*(2**attempt));continue
                raise ProviderError('transport_unavailable') from None
            if len(raw)>2_000_000:raise ProviderError('response_too_large')
            try:return json.loads(raw)
            except (ValueError,UnicodeError):raise ProviderError('invalid_response') from None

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
