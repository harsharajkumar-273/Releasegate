import hashlib
import hmac
from http.client import HTTPConnection
import json
from pathlib import Path
from threading import Thread
import tempfile
import unittest
from service.api import Server
from service.store import Store
from tests.test_service_store import BASE, HEAD, NEXT, CONFIG, evidence
from tests.test_service_worker import Provider

TOKEN='a'*40
SECRET='s'*40


class ServiceAPITests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.store=Store(Path(self.directory.name)/'service.db');self.store.register('project',CONFIG,'policy1')
        self.provider=Provider()
        self.server=Server(('127.0.0.1',0),self.store,{'project':{'config':CONFIG,'policy':'policy1'}},self.provider,TOKEN,SECRET)
        self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close(),self.thread.join()))
    def request(self,method,path,body=None,auth=True,headers=None):
        headers=dict(headers or {})
        if auth:headers['Authorization']='Bearer '+TOKEN
        if body is not None:headers['Content-Type']='application/json'
        conn=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        try:
            conn.request(method,path,body=body,headers=headers)
            response=conn.getresponse();return response.status,json.loads(response.read())
        finally:conn.close()
    def webhook(self,delivery='event1',signature=True):
        raw=json.dumps({'action':'synchronize','number':1,'repository':{'full_name':'owner/repo'},
            'pull_request':{'base':{'ref':'incident/test'},'head':{'sha':HEAD}}}).encode()
        digest=hmac.new(SECRET.encode(),raw,hashlib.sha256).hexdigest()
        return self.request('POST','/v1/webhooks/github',raw,False,{'X-GitHub-Delivery':delivery,
            'X-GitHub-Event':'pull_request','X-Hub-Signature-256':'sha256='+digest if signature else 'bad'})
    def test_authentication_and_no_verdict_write_endpoint(self):
        self.assertEqual(self.request('GET','/v1/jobs/'+'a'*32,auth=False)[0],401)
        self.assertEqual(self.request('POST','/v1/jobs/'+'a'*32+'/finish',b'{}')[0],404)
        self.assertEqual(self.webhook(signature=False)[0],401)
    def test_automatic_signed_event_queues_once_using_fresh_provider_head(self):
        self.provider.head=NEXT
        status,first=self.webhook();self.assertEqual(status,202)
        self.assertEqual(self.store.get(first['job_id'])['head'],NEXT)
        status,repeated=self.webhook();self.assertTrue(repeated['duplicate'])
        self.assertEqual(first['job_id'],repeated['job_id'])
    def test_fresh_decision_denies_after_push_without_webhook(self):
        _,queued=self.request('POST','/v1/projects/project/pulls/1/verify',b'{}',headers={'Idempotency-Key':'first'})
        job=self.store.claim();self.store.finish(job['id'],job['token'],'passed',evidence(job))
        self.assertTrue(self.request('GET','/v1/projects/project/pulls/1/decision')[1]['merge_allowed'])
        self.provider.head=NEXT
        self.assertFalse(self.request('GET','/v1/projects/project/pulls/1/decision')[1]['merge_allowed'])
    def test_provider_outage_and_bad_body_never_return_approval(self):
        self.provider.available=False
        self.assertEqual(self.request('GET','/v1/projects/project/pulls/1/decision')[0],503)
        self.provider.available=True
        self.assertEqual(self.request('POST','/v1/projects/project/pulls/1/verify',b'{"command":"echo green"}',headers={'Idempotency-Key':'bad'})[0],400)
        self.assertEqual(self.request('POST','/v1/projects/project/pulls/1/verify',b'{}',headers={'Idempotency-Key':'ok'})[0],202)
    def test_same_event_id_different_payload_is_conflict(self):
        self.webhook()
        payload=json.dumps({'action':'opened','number':1,'repository':{'full_name':'owner/repo'},'pull_request':{'base':{'ref':'incident/test'}}}).encode()
        digest=hmac.new(SECRET.encode(),payload,hashlib.sha256).hexdigest()
        self.assertEqual(self.request('POST','/v1/webhooks/github',payload,False,{'X-GitHub-Delivery':'event1','X-GitHub-Event':'pull_request','X-Hub-Signature-256':'sha256='+digest})[0],409)
