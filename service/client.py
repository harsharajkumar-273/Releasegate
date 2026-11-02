"""Small agent-facing HTTP client. No GitHub token, policy or database access.

Returned evidence is untrusted data. This client never executes it or merges PRs.
"""
import argparse
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class ClientError(RuntimeError):
    def __init__(self, code, status=None):
        self.code, self.status = code, status
        super().__init__('Verification service: '+code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class VerificationClient:
    def __init__(self, endpoint='http://127.0.0.1:8090', token=None):
        parsed=urlsplit(endpoint)
        if (parsed.scheme not in ('http','https') or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ('','/')):
            raise ValueError('Use a service origin without credentials, path or query')
        if parsed.scheme=='http' and parsed.hostname not in ('127.0.0.1','localhost','::1'):
            raise ValueError('Remote service connections require HTTPS')
        if parsed.port is not None and not 1<=parsed.port<=65535:
            raise ValueError('Invalid service port')
        self.endpoint=endpoint.rstrip('/')
        self.token=token if token is not None else os.environ.get('RECOVERY_API_TOKEN','')
        if len(self.token)<32 or any(ord(c)<33 or ord(c)>126 for c in self.token):
            raise ValueError('A valid service API token is required')
        # Do not forward local API credentials through an environment proxy.
        self.open=build_opener(ProxyHandler({}),NoRedirect()).open

    def request(self, path, body=None, key=None, timeout=30):
        headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'}
        if body is not None:headers['Content-Type']='application/json'
        if key is not None:headers['Idempotency-Key']=key
        request=Request(self.endpoint+path,data=body,headers=headers)
        try:
            with self.open(request,timeout=timeout) as response:
                if response.headers.get_content_type()!='application/json':
                    raise ClientError('invalid_response')
                raw=response.read(3_000_001)
        except HTTPError as exc:
            status=exc.code;exc.close()
            raise ClientError('http_'+str(status),status) from None
        except (URLError,OSError):
            raise ClientError('transport_unavailable') from None
        if len(raw)>3_000_000:raise ClientError('response_too_large')
        try:result=json.loads(raw)
        except (ValueError,UnicodeError):raise ClientError('invalid_response') from None
        if not isinstance(result,dict):raise ClientError('invalid_response')
        return result

    @staticmethod
    def route(project, number):
        if not isinstance(project,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',project):
            raise ValueError('Invalid registered project')
        if type(number) is not int or not 1<=number<=1000000:
            raise ValueError('Invalid PR number')
        return f'/v1/projects/{project}/pulls/{number}'

    def submit(self, project, number, key):
        path=self.route(project,number)
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',key):
            raise ValueError('Use a stable idempotency key for each submission event')
        # No blind retry: caller can replay the same key if the response is lost.
        result=self.request(path+'/verify',b'{}',key)
        self.job_id(result.get('job_id'))
        if type(result.get('duplicate')) is not bool:raise ClientError('invalid_response')
        return result

    @staticmethod
    def job_id(value):
        if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{32}',value):
            raise ValueError('Invalid verification job ID')
        return value

    def job(self, job_id, timeout=10):
        return self.request('/v1/jobs/'+self.job_id(job_id),timeout=timeout)

    def decision(self, project, number, timeout=30):
        return self.request(self.route(project,number)+'/decision',timeout=timeout)

    def wait(self, job_id, timeout=120, interval=1):
        self.job_id(job_id)
        if not 0<timeout<=600 or not 0<interval<=10:
            raise ValueError('Wait timeout must be 0–600 seconds and interval 0–10')
        deadline=time.monotonic()+timeout
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                return {'outcome':'timed_out','ready_for_review':False,'job_id':job_id}
            try:job=self.job(job_id,timeout=min(10,remaining))
            except ClientError as exc:
                if exc.code=='transport_unavailable' and time.monotonic()>=deadline:
                    return {'outcome':'timed_out','ready_for_review':False,'job_id':job_id}
                raise
            if job.get('id')!=job_id:raise ClientError('job_identity_mismatch')
            state=job.get('status')
            if state not in ('queued','running','passed','rejected','stale','cancelled','infrastructure_failed','needs_verification'):
                raise ClientError('invalid_job_state')
            if state not in ('queued','running'):
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    return {'outcome':'timed_out','ready_for_review':False,'job_id':job_id}
                # A cached green job is insufficient: always ask the service for
                # its remote-fresh decision and bind it to this exact job/source.
                try:current=self.decision(job.get('project'),job.get('number'),timeout=min(30,remaining))
                except ClientError as exc:
                    if exc.code=='transport_unavailable' and time.monotonic()>=deadline:
                        return {'outcome':'timed_out','ready_for_review':False,'job_id':job_id}
                    raise
                bound=(current.get('job_id')==job_id and
                       all(job.get(a) is not None and job.get(a)==current.get(b)
                           for a,b in [('project','project'),('number','pull_request'),
                                       ('head','head_sha'),('base','base_sha'),('policy','policy')]))
                ready=(state=='passed' and bound and current.get('status')=='passed'
                       and current.get('merge_allowed') is True)
                return {'outcome':state if bound else 'stale_result','ready_for_review':ready,
                        'job':job,'current_decision':current,
                        'scope':'Verification result only. Human review and platform merge enforcement are separate.'}
            time.sleep(min(interval,max(0,deadline-time.monotonic())))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint',default='http://127.0.0.1:8090')
    commands=parser.add_subparsers(dest='action',required=True)
    submit=commands.add_parser('submit')
    submit.add_argument('--project',required=True);submit.add_argument('--pull',required=True,type=int)
    submit.add_argument('--key',required=True)
    view=commands.add_parser('job');view.add_argument('--job',required=True)
    wait=commands.add_parser('wait');wait.add_argument('--job',required=True)
    wait.add_argument('--timeout',type=float,default=120)
    args=parser.parse_args()
    try:
        client=VerificationClient(args.endpoint)
        if args.action=='submit':result=client.submit(args.project,args.pull,args.key)
        elif args.action=='job':result=client.job(args.job)
        else:result=client.wait(args.job,args.timeout)
    except (ValueError,ClientError) as exc:
        # Print fixed error codes rather than response bodies/credential-bearing URLs.
        print(json.dumps({'ready_for_review':False,'error':exc.code if isinstance(exc,ClientError) else 'invalid_client_configuration'}))
        return 3
    print(json.dumps(result,indent=2))
    if args.action!='wait':return 0
    return 0 if result['ready_for_review'] else 2


if __name__=='__main__':raise SystemExit(main())
