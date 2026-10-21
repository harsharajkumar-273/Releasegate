import io
import json
import unittest
from scripts.verify_live import verify_http,NoRedirect
from scripts.cloud_preflight import preflight


class LiveVerificationTests(unittest.TestCase):
    def test_authenticated_headers_not_in_report(self):
        def open_request(request,timeout):
            self.assertEqual(request.get_header('Authorization'),'Bearer secret-test-token')
            case=json.loads(request.data)
            amount=(case['subtotal_cents']*(100-case['discount_percent'])*(100+case['tax_percent'])+5000)//10000
            return io.BytesIO(json.dumps({'charged_cents':amount}).encode())
        report=verify_http('https://checkout-example.run.app', 'secret-test-token',open_request)
        self.assertTrue(report['passed'])
        self.assertNotIn('secret-test-token',json.dumps(report))

    def test_identity_not_sent_to_other_hosts(self):
        for url in ('http://checkout.run.app','https://attacker.example','file:///tmp/example'):
            with self.assertRaises(ValueError): verify_http(url,'secret-test-token')

    def test_redirects_not_followed(self):
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'redirect',{},'https://attacker.example'))

    def test_response_cannot_override_fixture(self):
        result=verify_http('http://localhost',open_request=lambda *a,**k:io.BytesIO(b'{"charged_cents":0,"expected_cents":0,"passed":true}'))
        self.assertFalse(result['passed'])
        self.assertEqual(result['results'][0]['expected_cents'],11000)

    def test_boolean_not_accepted_as_integer(self):
        result=verify_http('http://localhost',open_request=lambda *a,**k:io.BytesIO(b'{"charged_cents":true}'))
        self.assertFalse(result['passed'])

    def test_failure_report_does_not_include_arbitrary_error(self):
        def fail(*a,**k): raise RuntimeError('secret-test-token')
        report=verify_http('https://checkout.run.app','secret-test-token',fail)
        self.assertFalse(report['passed'])
        self.assertNotIn('secret-test-token',json.dumps(report))

    def test_preflight_is_read_only(self):
        calls=[]
        def execute(args):
            calls.append(args)
            if args[0]=='projects': return {'lifecycleState':'ACTIVE'}
            if args[0]=='billing': return {'billingEnabled':True}
            return [{'config':{'name':name}} for name in ('run.googleapis.com','cloudbuild.googleapis.com','artifactregistry.googleapis.com')]
        report=preflight('gitlab-511604',execute)
        self.assertTrue(report['ready'])
        self.assertEqual([call[1] for call in calls],['describe','projects','list'])

    def test_preflight_failure_is_not_permission_to_deploy(self):
        def fail(args): raise RuntimeError('unavailable')
        self.assertFalse(preflight('gitlab-511604',fail)['ready'])
