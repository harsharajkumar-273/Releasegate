"""Operator-authenticated API and signed webhook receiver; no verdict-write endpoint."""
import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from service.github import GitHub
from service.policy import load
from service.store import Store, Conflict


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

    def authorized(self):
        return hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.token)

    def do_GET(self):self.dispatch(False)
    def do_POST(self):self.dispatch(True)

    def dispatch(self,post):
        try:
            path=urlsplit(self.path).path
            if not post and path=='/health':return self.reply(200,{'status':'ok'})
            if post and path=='/v1/webhooks/github':return self.webhook()
            if not self.authorized():return self.reply(401,{'error':'Authentication required'})
            if not post and path=='/v1/metrics':return self.reply(200,self.server.store.metrics())
            match=re.fullmatch(r'/v1/projects/([A-Za-z0-9_-]+)/pulls/([1-9][0-9]{0,6})/(verify|decision)',path)
            if match:
                project,number,action=match.groups();number=int(number)
                if number>1000000:raise ValueError('Invalid PR number')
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
                job['status_publication']=self.server.store.publication_status(match[1])
                return self.reply(200,job)
            return self.reply(404,{'error':'No such endpoint'})
        except Conflict as exc:self.reply(409,{'error':str(exc)})
        except KeyError:self.reply(404,{'error':'Unknown resource'})
        except (ValueError,TypeError):self.reply(400,{'error':'Invalid request'})
        except Exception:self.reply(503,{'error':'Service or provider unavailable; no approval granted'})

    def body(self):
        if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
            raise ValueError('JSON required')
        if self.headers.get('Transfer-Encoding'):raise ValueError('Transfer encoding unsupported')
        if len(self.headers.get_all('Content-Length',[]))!=1:raise ValueError('One content length required')
        length=int(self.headers.get('Content-Length','0'))
        if not 1<=length<=250000:raise ValueError('Invalid request size')
        body=self.rfile.read(length)
        if len(body)!=length:raise ValueError('Incomplete body')
        return body

    def webhook(self):
        body=self.body()
        signature='sha256='+hmac.new(self.server.secret.encode(),body,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature,self.headers.get('X-Hub-Signature-256','')):
            return self.reply(401,{'error':'Invalid webhook signature'})
        if self.headers.get('X-GitHub-Event')!='pull_request':
            return self.reply(202,{'ignored':True})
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
        # Delayed deliveries never overwrite newer heads from their stale payload.
        current=self.server.github.pull(config,number)
        job,duplicate=self.server.store.submit(project,number,delivery=self.headers.get('X-GitHub-Delivery',''),payload=body,**current)
        return self.reply(202,{'job_id':job,'duplicate':duplicate})


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,store,policies,github,token,secret):
        if len(token)<32 or len(secret)<32:raise ValueError('Use independent random secrets of at least 32 characters')
        if hmac.compare_digest(token,secret):raise ValueError('API and webhook secrets must differ')
        self.store,self.policies,self.github=store,policies,github
        self.token,self.secret=token,secret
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
    args=parser.parse_args()
    policies=load(args.policy);store=Store(args.db)
    for name,row in policies.items():store.register(name,row['config'],row['policy'])
    server=Server(('127.0.0.1',args.port),store,policies,GitHub(),os.environ['RECOVERY_API_TOKEN'],os.environ['RECOVERY_WEBHOOK_SECRET'])
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
