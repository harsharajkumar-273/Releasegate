import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
import sqlite3
from app.server import create_server
from app.storage import StateError


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = create_server(('127.0.0.1', 0), demo_enabled=True)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def test_refund_calculation_and_domain_validation(self):
        status,payload=self.request('POST','/api/refund',{'paid_cents':10000,'days_used':1,'days_total':3})
        self.assertEqual(status,200)
        self.assertEqual(payload['refund_cents'],6667)
        status,_=self.request('POST','/api/refund',{'paid_cents':10000,'days_used':4,'days_total':3})
        self.assertEqual(status,400)

    def test_read_only_evidence_views(self):
        for endpoint in ('/api/timeline','/api/rejection-demo'):
            status,payload=self.request('GET',endpoint)
            self.assertEqual(status,200)
            self.assertEqual(payload['schema_version'],1)

    def test_challenge_is_available_without_release_authorization(self):
        self.server.demo_enabled=False
        before=self.server.controller.snapshot()
        for path,inputs,key,expected in (
            ('/api/checkout',{'subtotal_cents':1,'discount_percent':50,'tax_percent':0},'charged_cents',1),
            ('/api/refund',{'paid_cents':1,'days_used':1,'days_total':2},'refund_cents',1)):
            status,payload=self.request('POST',path,inputs,{'X-Release-Token':''})
            self.assertEqual(status,200)
            self.assertEqual(payload[key],expected)
        self.assertEqual(self.server.controller.snapshot(),before)
        self.assertEqual(self.server.verification.snapshot()['status'],'idle')

    def test_challenge_script_has_strict_security_headers(self):
        connection=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        connection.request('GET','/challenge.js')
        response=connection.getresponse()
        self.assertEqual(response.status,200)
        self.assertIn('application/javascript',response.getheader('Content-Type'))
        self.assertIn("script-src 'self'",response.getheader('Content-Security-Policy'))
        self.assertIn(b'ChallengeMath',response.read())
        connection.close()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, extra=None):
        c = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        headers = {'Content-Type': 'application/json', 'X-Release-Token': self.server.release_token}
        headers.update(extra or {})
        c.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        r = c.getresponse()
        status, payload = r.status, json.loads(r.read())
        c.close()
        return status, payload

    def test_conflicting_event_returns_409(self):
        self.assertEqual(self.request('POST','/api/releases', {'event_id':'same','scenario':'broken'})[0],200)
        self.assertEqual(self.request('POST','/api/releases', {'event_id':'same','scenario':'healthy'})[0],409)

    def test_cross_origin_denied(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Origin':'https://evil.example'})[0],403)

    def test_release_token_required(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'X-Release-Token':''})[0],403)

    def test_non_json_denied(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Content-Type':'text/plain'})[0],415)

    def test_negative_length_is_400(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Content-Length':'-1'})[0],400)

    def test_storage_errors_are_503(self):
        for exc in [StateError('version'), sqlite3.OperationalError('storage'), OSError('disk')]:
            with patch.object(self.server.controller,'snapshot',side_effect=exc):
                self.assertEqual(self.request('GET','/api/state')[0],503)

    def test_dns_rebinding_host_rejected(self):
        self.assertEqual(self.request('GET','/api/state', extra={'Host':'attacker.example'})[0],403)

    def test_evidence_endpoint_explicitly_unavailable(self):
        status,body=self.request('GET','/api/evidence')
        self.assertEqual(status,200)
        self.assertFalse(body['available'])

    def test_review_mutation_requires_token(self):
        self.assertEqual(self.request('POST','/api/reviews', {}, {'X-Release-Token':''})[0],403)

    def test_missing_evidence_review_rejected(self):
        self.assertEqual(self.request('POST','/api/reviews', {'fingerprint':'none','decision':'approved'})[0],409)

    def test_external_assets_served_with_strict_csp(self):
        c=HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        c.request('GET','/app.js')
        response=c.getresponse()
        self.assertEqual(response.status,200)
        self.assertNotIn('unsafe-inline',response.getheader('Content-Security-Policy'))
        self.assertIn(b'refreshEvidence',response.read())
        c.close()

    def test_end_to_end_review_receipt(self):
        import tempfile
        from pathlib import Path
        from app.evidence import Evidence
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'evidence.json'
            path.write_text(json.dumps({'schema_version':1,'ready_for_review':True,'repair':{'sha':'a'*40},'validation':{'passed':True,'bound_to_source':True,'backend':'docker','adversarial':{'passed':True}}}))
            self.server.evidence=Evidence(path,Path(directory)/'reviews.db')
            status,evidence=self.request('GET','/api/evidence')
            self.assertEqual(status,200)
            status,receipt=self.request('POST','/api/reviews',{'fingerprint':evidence['fingerprint'],'decision':'approved'})
            self.assertEqual(status,200)
            self.assertEqual(receipt['candidate_sha'],'a'*40)
            self.assertEqual(self.request('GET','/api/evidence')[1]['review'],receipt)
            self.assertEqual(self.server.controller.active,'stable')

    def test_verification_job_requires_request_token(self):
        self.assertEqual(self.request('POST','/api/verification-jobs',{}, {'X-Release-Token':''})[0],403)

    def test_approval_blocked_during_or_after_failed_verification(self):
        for state in ('running','failed'):
            self.server.verification.current={'status':state}
            with patch.object(self.server.evidence,'record_review') as record:
                status,payload=self.request('POST','/api/reviews',{'decision':'approved'})
                self.assertEqual(status,409)
                record.assert_not_called()

    def test_job_starts_only_fixed_server_action(self):
        with patch.object(self.server.verification,'start',return_value={'status':'running','id':'test'}) as start:
            status,payload=self.request('POST','/api/verification-jobs',{})
            self.assertEqual(status,202)
            start.assert_called_once_with(1)

    def test_deployment_endpoint_reports_local_context(self):
        status,data=self.request('GET','/api/deployment')
        self.assertEqual(status,200)
        self.assertEqual(data['platform'],'local')
        self.assertTrue(data['demo_enabled'])

    def test_cloud_runtime_context_uses_platform_environment(self):
        with patch.dict('os.environ',{'RECOVERY_MODE':'production','K_SERVICE':'checkout-release-recovery','K_REVISION':'revision-tested'}):
            server=create_server(('127.0.0.1',0))
        self.addCleanup(server.server_close)
        self.assertEqual(server.deployment,{'platform':'cloud_run','revision':'revision-tested','demo_enabled':False})
