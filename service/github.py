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


def allow_cli_token():
    return os.environ.get('RECOVERY_ALLOW_GH_CLI')=='1'


class GitHub:
    def __init__(self):
        self.token=os.environ.get('RECOVERY_GITHUB_TOKEN')
        if not self.token and allow_cli_token():
            # Explicit local-development opt-in only: the CLI token is usually broader than needed.
            self.token=subprocess.check_output(['gh','auth','token'],text=True,timeout=10,stderr=subprocess.DEVNULL).strip()
        if not self.token:
            raise ValueError('Set RECOVERY_GITHUB_TOKEN to a fine-grained token (Pull requests: read, '
                             'Contents: read, Commit statuses: write). RECOVERY_ALLOW_GH_CLI=1 opts into the gh CLI for local development only.')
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

    def evidence(self, repository, sha):
        """Read exact-commit observations; never follow URLs supplied by checks."""
        if not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError('Full source SHA required')
        result={'source_sha':sha,'checks':[],'statuses':[],'gaps':[],
                'untrusted_observations':True,'can_authorize_repair':False}
        try:
            checks=self.request(repository,'/commits/'+sha+'/check-runs?per_page=100')
            rows=checks['check_runs']
            if not isinstance(rows,list):raise ValueError('Invalid check list')
            if checks.get('total_count',0)>len(rows):result['gaps'].append('Check results truncated at 100')
            annotations_budget=3
            for row in rows[:100]:
                if row.get('head_sha')!=sha:
                    result['gaps'].append('Discarded a check for a different source SHA');continue
                output=row.get('output') or {}
                item={'id':row.get('id'),'name':str(row.get('name',''))[:200],
                      'status':row.get('status'),'conclusion':row.get('conclusion'),
                      'summary':str(output.get('summary') or '')[:1500],
                      'text':str(output.get('text') or '')[:1500],'annotations':[]}
                if (row.get('conclusion') in ('failure','timed_out','action_required') and
                        type(row.get('id')) is int and row['id']>0 and annotations_budget):
                    annotations_budget-=1
                    try:
                        annotations=self.request(repository,'/check-runs/'+str(row['id'])+'/annotations?per_page=20')
                        if not isinstance(annotations,list):raise ValueError('Invalid annotations')
                        for annotation in annotations[:20]:
                            item['annotations'].append({
                                'path':str(annotation.get('path',''))[:500],
                                'start_line':annotation.get('start_line'),
                                'end_line':annotation.get('end_line'),
                                'level':annotation.get('annotation_level'),
                                'message':str(annotation.get('message',''))[:1500]})
                        if output.get('annotations_count',0)>len(annotations):
                            result['gaps'].append('Annotations truncated for check '+str(row['id']))
                    except (OSError,ValueError,KeyError,TypeError):
                        result['gaps'].append('Failure annotations unavailable for check '+str(row['id']))
                result['checks'].append(item)
        except (OSError,ValueError,KeyError,TypeError):result['gaps'].append('GitHub check-run evidence unavailable')
        try:
            statuses=self.request(repository,'/commits/'+sha+'/status?per_page=100')
            if statuses.get('sha')!=sha:raise ValueError('Wrong status SHA')
            rows=statuses['statuses']
            if not isinstance(rows,list):raise ValueError('Invalid statuses')
            for row in rows[:100]:
                result['statuses'].append({'context':str(row.get('context',''))[:200],
                    'state':row.get('state'),'description':str(row.get('description') or '')[:500]})
            if statuses.get('total_count',0)>len(rows):result['gaps'].append('Commit statuses truncated at 100')
        except (OSError,ValueError,KeyError,TypeError):result['gaps'].append('GitHub commit-status evidence unavailable')
        result['status']='partial' if result['gaps'] else 'collected'
        return result

    def publish(self, config, job, decision):
        # A remote fresh read precedes every status publication. Never publish stale success.
        current=self.pull(config,job['number'])
        if current['head']!=job['head'] or current['base']!=job['base'] or not current['active']:
            return False
        state=('success' if decision['merge_allowed'] else
               'failure' if decision['status'] in ('rejected','cancelled','stale') else
               'error' if decision['status'] in ('infrastructure_failed','needs_verification') else 'pending')
        self.request(config['repository'],'/statuses/'+job['head'],{
            'state':state,'context':status_context(decision['policy']),
            'description':'Trusted verification: '+decision['status']})
        return True


def status_context(policy):
    return 'recovery/verify/'+policy[:16]
