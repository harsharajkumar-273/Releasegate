import io
import json
import unittest
from scripts.verify_public_demo import verify_demo


class PublicDemoTests(unittest.TestCase):
    def opener(self,request,timeout):
        path=request.full_url.split('https://demo.run.app')[-1]
        if path=='/':return io.BytesIO(b'<form id="challenge-form">')
        if path=='/challenge.js':return io.BytesIO(b'const ChallengeMath = {};')
        if path=='/api/deployment':value={'demo_enabled':False}
        elif path=='/api/state':value={}
        elif path=='/api/timeline':value={'schema_version':1,'stages':[{'status':'pending'}]}
        elif path=='/api/rejection-demo':value={'schema_version':1,'rows':[{'decision':'rejected'}]}
        else:
            a,b,c=json.loads(request.data).values()
            value={'charged_cents':(a*(100-b)*(100+c)+5000)//10000} if path=='/api/checkout' else {'refund_cents':(2*a*(c-b)+c)//(2*c)}
        return io.BytesIO(json.dumps(value).encode())

    def test_complete_read_only_demo_check(self):
        calls=[]
        def read(request,timeout):
            calls.append(request)
            return self.opener(request,timeout)
        result=verify_demo('https://demo.run.app',open_request=read)
        self.assertTrue(result['passed'])
        self.assertEqual(len(result['checks']),14)
        self.assertTrue(all(r.get_method()=='GET' or r.full_url.endswith(('/api/checkout','/api/refund')) for r in calls))

    def test_old_or_broken_release_is_not_accepted(self):
        def missing(request,timeout):
            if request.full_url.endswith('/challenge.js'):raise OSError('not found')
            if request.full_url.endswith('/api/state'):return io.BytesIO(b'{"release_token":"test-secret"}')
            return self.opener(request,timeout)
        result=verify_demo('https://demo.run.app',open_request=missing)
        self.assertFalse(result['passed'])
        self.assertNotIn('test-secret',json.dumps(result))
        self.assertEqual(sum(not row['passed'] for row in result['checks']),2)

    def test_rejects_unsafe_identity_destinations_before_request(self):
        for origin in ('https://demo.run.app/path','http://user:password@host','https://demo.run.app?token=x'):
            with self.assertRaises(ValueError):verify_demo(origin,open_request=lambda *_:self.fail('Request sent'))
        with self.assertRaises(ValueError):verify_demo('https://other.example','secret',open_request=lambda *_:self.fail('Token sent'))
