"""Operator-authenticated API and signed webhook receiver; no verdict-write endpoint."""
import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import sys
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from urllib.error import HTTPError
from service.github import GitHub, ProviderError, status_context
from service.policy import load
from service.store import open_store, Conflict
from service.credentials import principal, read as read_grants


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(5)

    def log_message(self,*args):pass

    def reply(self,status,body):
        raw=json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers();self.wfile.write(raw)

    def identity(self):
        header=self.headers.get('Authorization','')
        owner=principal(header,self.server.token,{'grants':[]})
        if owner:return owner
        try:
            registry=(read_grants(self.server.grants_file,self.server.policies)
                      if self.server.grants_file else {'grants':[]})
        except (OSError,ValueError,TypeError,KeyError):
            raise RuntimeError('Grant registry unavailable') from None
        return principal(header,self.server.token,registry)

    @staticmethod
    def permitted(identity,project):
        return identity['owner'] or project in identity['projects']

    def do_GET(self):self.dispatch(False)
    def do_POST(self):self.dispatch(True)

    def dispatch(self,post):
        try:
            path=urlsplit(self.path).path
            if not post and path=='/health':return self.reply(200,{'status':'ok'})
            if post and path=='/v1/webhooks/github':return self.webhook()
            identity=self.identity()
            if identity is None:return self.reply(401,{'error':'Authentication required'})
            if not post and path=='/v1/policies':
                if not identity['owner']:return self.reply(403,{'error':'Owner access required'})
                return self.reply(200,{name:{'policy':row['policy'],'required_context':status_context(row['policy']),
                                             'repository':row['config']['repository'],'base_ref':row['config']['base_ref'],
                                             'target':row['config']['target']}
                                       for name,row in self.server.policies.items()})
            if not post and path=='/v1/metrics':
                if not identity['owner']:return self.reply(403,{'error':'Owner access required'})
                return self.reply(200,self.server.store.metrics())
            match=re.fullmatch(r'/v1/projects/([A-Za-z0-9_-]+)/pulls/([1-9][0-9]{0,6})/(verify|decision)',path)
            if match:
                project,number,action=match.groups();number=int(number)
                if number>1000000:raise ValueError('Invalid PR number')
                if not self.permitted(identity,project):raise KeyError('Unknown resource')
                config=self.server.store.project(project)['config']
                current=self.server.github.pull(config,number)
                if not post and action=='decision':
                    return self.reply(200,self.server.store.decision(project,number,**current))
                if post and action=='verify':
                    body=self.body()
                    if body!=b'{}':raise ValueError('Verification requests must contain only {}')
                    delivery=self.headers.get('Idempotency-Key','')
                    job,duplicate=self.server.store.submit(project,number,delivery=delivery,payload=body,**current)
                    return self.reply(202,{'job_id':job,'duplicate':duplicate})
            match=re.fullmatch('/v1/jobs/([0-9a-f]{32})',path)
            if not post and match:
                job=self.server.store.get(match[1])
                if not self.permitted(identity,job['project']):raise KeyError('Unknown resource')
                job['status_publication']=self.server.store.publication_status(match[1])
                return self.reply(200,job)
            return self.reply(404,{'error':'No such endpoint'})
        except Conflict as exc:self.reply(409,{'error':str(exc)})
        except KeyError:self.reply(404,{'error':'Unknown resource'})
        except (ValueError,TypeError):self.reply(400,{'error':'Invalid request'})
        except Exception as exc:
            # A correlation ID links the response to one stderr line. The line carries only the
            # exception class and a provider status code: never messages, URLs or credentials.
            error_id=uuid4().hex[:12]
            detail={'event':'unhandled_error','error_id':error_id,'type':type(exc).__name__}
            if isinstance(exc,HTTPError):detail['provider_status']=exc.code
            if isinstance(exc,ProviderError):detail['category']=exc.category
            print(json.dumps(detail),file=sys.stderr,flush=True)
            self.reply(503,{'error':'Service or provider unavailable; no approval granted','error_id':error_id})

    def body(self,allowed=('application/json',)):
        if self.headers.get('Content-Type','').split(';')[0].strip().lower() not in allowed:
            raise ValueError('Unsupported content type')
        if self.headers.get('Transfer-Encoding'):raise ValueError('Transfer encoding unsupported')
        if len(self.headers.get_all('Content-Length',[]))!=1:raise ValueError('One content length required')
        length=int(self.headers.get('Content-Length','0'))
        if not 1<=length<=250000:raise ValueError('Invalid request size')
        body=self.rfile.read(length)
        if len(body)!=length:raise ValueError('Incomplete body')
        return body

    def webhook(self):
        body=self.body(('application/json','application/x-www-form-urlencoded'))
        signature='sha256='+hmac.new(self.server.secret.encode(),body,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature,self.headers.get('X-Hub-Signature-256','')):
            return self.reply(401,{'error':'Invalid webhook signature'})
        if self.headers.get('X-GitHub-Event')!='pull_request':
            return self.reply(202,{'ignored':True})
        if self.headers.get('Content-Type','').split(';')[0].strip().lower()=='application/x-www-form-urlencoded':
            # GitHub signs the raw form body; the event JSON is its single `payload` field.
            fields=parse_qs(body.decode(),keep_blank_values=True,strict_parsing=True)
            if list(fields)!=['payload'] or len(fields['payload'])!=1:raise ValueError('Unexpected form fields')
            payload=json.loads(fields['payload'][0])
        else:
            payload=json.loads(body)
        if not isinstance(payload,dict):raise ValueError('Expected event object')
        if payload.get('action') not in ('opened','reopened','synchronize','edited','closed'):
            return self.reply(202,{'ignored':True})
        repo=payload['repository']['full_name']
        branch=payload['pull_request']['base']['ref']
        matches=[name for name,row in self.server.policies.items()
                 if row['config']['repository'].lower()==repo.lower() and row['config']['base_ref']==branch]
        if len(matches)!=1:raise KeyError('Unregistered project')
        project=matches[0];number=payload['number']
        if type(number) is not int or not 1<=number<=1000000:raise ValueError('Invalid PR number')
        config=self.server.store.project(project)['config']
        allowed=config.get('allowed_authors')
        author=str(((payload.get('pull_request') or {}).get('user') or {}).get('login',''))
        # The payload is signed, so its author is trustworthy. Untrusted authors never get
        # automatic execution; an owner or grant holder can still request verification explicitly.
        if allowed is not None and payload['action']!='closed' and author.lower() not in {a.lower() for a in allowed}:
            return self.reply(202,{'ignored':True,'reason':'author_not_allowed'})
        # Delayed deliveries never overwrite newer heads from their stale payload.
        current=self.server.github.pull(config,number)
        job,duplicate=self.server.store.submit(project,number,delivery=self.headers.get('X-GitHub-Delivery',''),payload=body,**current)
        return self.reply(202,{'job_id':job,'duplicate':duplicate})


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,store,policies,github,token,secret,grants_file=None):
        if len(token)<32 or len(secret)<32:raise ValueError('Use independent random secrets of at least 32 characters')
        if hmac.compare_digest(token,secret):raise ValueError('API and webhook secrets must differ')
        self.store,self.policies,self.github=store,policies,github
        self.token,self.secret=token,secret
        if grants_file:read_grants(grants_file,policies)
        self.grants_file=grants_file
        self.slots=BoundedSemaphore(16)
        super().__init__(address,Handler)

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            request.close();return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise

    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--db',default='artifacts/service.sqlite3')
    parser.add_argument('--port',type=int,default=8090)
    parser.add_argument('--client-grants',help='Owner-only hash registry for project-scoped agent tokens')
    args=parser.parse_args()
    policies=load(args.policy);store=open_store(args.db)
    for name,row in policies.items():store.register(name,row['config'],row['policy'])
    server=Server(('127.0.0.1',args.port),store,policies,GitHub(),os.environ['RECOVERY_API_TOKEN'],os.environ['RECOVERY_WEBHOOK_SECRET'],args.client_grants)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
