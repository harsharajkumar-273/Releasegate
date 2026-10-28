from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch
from service.policy import load
from service.github import GitHub, status_context
from service.configure_check import configure
from tests.test_service_store import CONFIG, HEAD, BASE, NEXT


class PolicyTests(unittest.TestCase):
    def test_policy_binds_source_config_and_rejects_ambiguous_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'policy.json'
            config={**CONFIG,'id':'test'};p.write_text(json.dumps({'projects':[config]}))
            first=load(p)['test']['policy']
            config['target']='refund';p.write_text(json.dumps({'projects':[config]}))
            self.assertNotEqual(load(p)['test']['policy'],first)
            p.write_text(json.dumps({'projects':[config,{**config,'id':'other'}]}))
            with self.assertRaises(ValueError):load(p)
    def test_policy_cannot_select_an_arbitrary_command_or_unregistered_target(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'policy.json'
            for changed in [{'command':'echo pass'},{'target':'untrusted.py'},{'repository':'https://example.com/private'}]:
                p.write_text(json.dumps({'projects':[{**CONFIG,'id':'test',**changed}]}))
                with self.assertRaises(ValueError):load(p)
    def test_status_publisher_rechecks_head_and_uses_policy_version(self):
        client=object.__new__(GitHub);writes=[]
        client.pull=lambda *a:{'head':NEXT,'base':BASE,'active':True}
        client.request=lambda *a,**k:writes.append((a,k))
        job={'head':HEAD,'base':BASE,'number':1}
        decision={'merge_allowed':True,'status':'passed','policy':'d'*64}
        self.assertFalse(client.publish(CONFIG,job,decision));self.assertEqual(writes,[])
        client.pull=lambda *a:{'head':HEAD,'base':BASE,'active':True}
        self.assertTrue(client.publish(CONFIG,job,decision))
        self.assertEqual(writes[0][0][2]['context'],status_context('d'*64))
        self.assertEqual(writes[0][0][2]['state'],'success')
    def test_required_check_setup_preserves_other_protections_and_checks(self):
        calls=[];policy='d'*64
        class Provider:
            def request(self,repo,path,data=None,method=None):
                calls.append((path,data,method))
                if path.endswith('/required_status_checks') and method is None:
                    return {'strict':True,'contexts':['existing-check',status_context(policy)]}
                if path.endswith('/protection'):
                    return {'required_status_checks':{'contexts':['existing-check']},'required_pull_request_reviews':{'required_approving_review_count':2}}
                if '/protection/' in path:return {}
                return {'commit':{'sha':BASE}}
        result=configure({'config':CONFIG,'policy':policy},Provider(),True)
        self.assertTrue(result['applied'])
        changes=[x for x in calls if x[2]]
        self.assertEqual(len(changes),1);self.assertEqual(changes[0][2],'PATCH')
        self.assertTrue(any(x['context']=='existing-check' for x in changes[0][1]['checks']))
    def test_setup_refuses_moved_baseline_before_mutating(self):
        class Provider:
            def request(self,*a,**k):return {'commit':{'sha':NEXT}}
        with self.assertRaises(ValueError):configure({'config':CONFIG,'policy':'p'},Provider(),True)
