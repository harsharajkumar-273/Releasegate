from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from service.client import VerificationClient, ClientError
from tests import test_service_api as api
from tests.test_service_store import HEAD, NEXT, evidence


class ClientIntegrationTests(unittest.TestCase):
    setUp=api.ServiceAPITests.setUp

    def client(self, token=api.TOKEN):
        return VerificationClient(f'http://127.0.0.1:{self.server.server_port}',token)

    def queue(self):return self.client().submit('project',1,'sdk-event')['job_id']

    def test_submission_replay_returns_same_job_over_real_http(self):
        client=self.client();first=client.submit('project',1,'sdk-event')
        second=client.submit('project',1,'sdk-event')
        self.assertEqual(first['job_id'],second['job_id']);self.assertTrue(second['duplicate'])
        self.assertEqual(client.job(first['job_id'])['head'],HEAD)
        self.assertNotIn('token',client.job(first['job_id']))

    def test_wait_handles_queued_then_completed_source_bound_result(self):
        job_id=self.queue()
        def worker():
            time.sleep(0.03)
            job=self.store.claim();self.store.finish(job['id'],job['token'],'passed',evidence(job))
        thread=Thread(target=worker);thread.start()
        try:result=self.client().wait(job_id,timeout=2,interval=0.01)
        finally:thread.join()
        self.assertTrue(result['ready_for_review']);self.assertEqual(result['outcome'],'passed')
        self.assertEqual(result['job']['status_publication']['state'],'pending')

    def test_cached_green_job_cannot_pass_after_unannounced_push(self):
        job_id=self.queue();job=self.store.claim()
        self.store.finish(job_id,job['token'],'passed',evidence(job))
        self.provider.head=NEXT
        result=self.client().wait(job_id,timeout=2)
        self.assertFalse(result['ready_for_review']);self.assertEqual(result['outcome'],'stale_result')

    def test_rejected_candidate_returns_evidence_without_approval(self):
        job_id=self.queue();job=self.store.claim()
        self.store.finish(job_id,job['token'],'rejected',evidence(job,False))
        result=self.client().wait(job_id,timeout=2)
        self.assertFalse(result['ready_for_review']);self.assertEqual(result['outcome'],'rejected')
        self.assertFalse(result['job']['report']['validation']['passed'])

    def test_authentication_or_provider_failure_never_grants_approval(self):
        with self.assertRaises(ClientError) as error:self.client('w'*40).submit('project',1,'event')
        self.assertEqual(error.exception.status,401)
        job_id=self.queue();job=self.store.claim()
        self.store.finish(job_id,job['token'],'passed',evidence(job))
        self.provider.available=False
        with self.assertRaises(ClientError) as error:self.client().wait(job_id,timeout=2)
        self.assertEqual(error.exception.status,503)
        self.assertNotIn(api.TOKEN,str(error.exception))

    def test_wait_timeout_leaves_job_available_for_worker(self):
        job_id=self.queue()
        result=self.client().wait(job_id,timeout=0.03,interval=0.01)
        self.assertEqual(result['outcome'],'timed_out');self.assertFalse(result['ready_for_review'])
        self.assertEqual(self.store.get(job_id)['status'],'queued')
        self.assertIsNotNone(self.store.claim())

    def test_changed_policy_invalidates_existing_result(self):
        job_id=self.queue();job=self.store.claim()
        self.store.finish(job_id,job['token'],'passed',evidence(job))
        self.store.register('project',api.CONFIG,'new-policy')
        self.assertFalse(self.client().wait(job_id,timeout=2)['ready_for_review'])

    def test_redirect_is_not_followed_with_bearer_credentials(self):
        forwarded=[]
        class Redirect(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                if self.path=='/target':
                    forwarded.append(self.headers.get('Authorization'))
                    self.send_response(200);self.send_header('Content-Type','application/json')
                    self.end_headers();self.wfile.write(b'{}')
                else:
                    self.send_response(302)
                    self.send_header('Location',f'http://127.0.0.1:{self.server.server_port}/target')
                    self.end_headers()
        server=ThreadingHTTPServer(('127.0.0.1',0),Redirect)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            client=VerificationClient(f'http://127.0.0.1:{server.server_port}',api.TOKEN)
            with self.assertRaises(ClientError) as error:client.job('b'*32)
            self.assertEqual(error.exception.status,302)
            self.assertEqual(forwarded,[])
        finally:server.shutdown();server.server_close();thread.join()


class ClientTransportTests(unittest.TestCase):
    def test_transport_timeout_at_wait_deadline_is_reported_as_timed_out(self):
        client=VerificationClient(token='a'*40)
        client.job=lambda *a,**k:(_ for _ in ()).throw(ClientError('transport_unavailable'))
        with patch('service.client.time.monotonic',side_effect=[100,100,101]):
            result=client.wait('b'*32,timeout=1)
        self.assertEqual(result['outcome'],'timed_out');self.assertFalse(result['ready_for_review'])

    def test_client_rejects_plaintext_remote_or_credential_bearing_origins(self):
        for origin in ['http://example.com','https://user:password@example.com',
                       'https://example.com/path','https://example.com?token=secret',
                       'file:///tmp/service','http://127.0.0.1:0']:
            with self.assertRaises(ValueError):VerificationClient(origin,'a'*40)

    def test_path_inputs_cannot_supply_commands_or_arbitrary_urls(self):
        client=VerificationClient(token='a'*40)
        for project,number in [('owner/repo',1),('../secret',1),('project',True),('project',0)]:
            with self.assertRaises(ValueError):client.submit(project,number,'event')
        with self.assertRaises(ValueError):client.submit('project',1,'bad\nHeader: value')
        with self.assertRaises(ValueError):client.job('../secret')

    def test_network_and_redirect_failures_do_not_expose_credentials(self):
        client=VerificationClient(token='a'*40)
        for failure in [URLError('a'*40),HTTPError('https://attacker.example',302,'a'*40,{},None)]:
            client.open=lambda *a,**k:(_ for _ in ()).throw(failure)
            with self.assertRaises(ClientError) as error:client.job('b'*32)
            self.assertNotIn('a'*40,str(error.exception))

    def test_wait_rejects_mismatched_job_or_incomplete_decision(self):
        client=VerificationClient(token='a'*40);job_id='b'*32
        client.job=lambda *a,**k:{'id':'c'*32,'status':'passed'}
        with self.assertRaises(ClientError):client.wait(job_id)
        client.job=lambda *a,**k:{'id':job_id,'status':'passed','project':'p','number':1,'head':HEAD,'base':HEAD,'policy':'p'}
        client.decision=lambda *a,**k:{'merge_allowed':True,'status':'passed'}
        self.assertFalse(client.wait(job_id)['ready_for_review'])
