import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.canary import run_canary,incident_from_canary
from app.timeline import timeline
from fixtures.defective_refund import refund_cents
from scripts.incident_to_repair import connect,validated_incident
from scripts.collect_evidence import allowed_diff
from scripts.repair_targets import for_branch
from scripts.targets import REFUND
from scripts.prepare_refund_incident import prepare
from scripts.build_rejection_demo import build
from tests.test_connected_recovery import FakeAPI


def report():
    value=incident_from_canary(run_canary(refund_cents,rng=random.Random(1),spec=REFUND),
                               'http://127.0.0.1:8081',REFUND)
    value['event_id']='c'*32
    return value


class RefundAPI(FakeAPI):
    def request(self,path,method='GET',data=None):
        value=super().request(path,method,data)
        if path.endswith('/merge_requests/3'):value['target_branch']='incident/refund-rounding'
        if path.endswith('/evidence.json'):value['target']='refund'
        return value


class SecondIncidentTests(unittest.TestCase):
    def test_refund_validation_uses_refund_domain_and_contract(self):
        incident=validated_incident(report())
        self.assertEqual(incident['target_spec'],'refund')
        self.assertEqual(set(incident['failures'][0]),{'paid_cents','days_used','days_total','expected_cents','actual_cents'})
        self.assertTrue(allowed_diff({'new_path':'app/refund.py'},REFUND))
        self.assertFalse(allowed_diff({'new_path':'app/checkout.py'},REFUND))
        self.assertEqual(for_branch('incident/refund-rounding'),REFUND)
        with self.assertRaises(ValueError):for_branch('main')

    def test_refund_bridge_requires_dedicated_flow_identity(self):
        with tempfile.TemporaryDirectory() as directory,self.assertRaisesRegex(ValueError,'--agent'):
            connect(report(),Path(directory)/'state.json',RefundAPI())

    def test_refund_bridge_targets_only_refund_branch_and_file(self):
        api=RefundAPI()
        with tempfile.TemporaryDirectory() as directory,patch('builtins.print'):
            state=connect(report(),Path(directory)/'state.json',api,agent='ai-refund-recovery')
        self.assertEqual(state['status'],'awaiting_human_review')
        note=api.posts[0][1]['body']
        for text in ('@ai-refund-recovery','incident/refund-rounding','app/refund.py','refund_cents'):
            self.assertIn(text,note)
        self.assertNotIn('app/checkout.py',note)

    def test_refund_bridge_rejects_checkout_evidence(self):
        class WrongTarget(RefundAPI):
            def request(self,path,method='GET',data=None):
                value=super().request(path,method,data)
                if path.endswith('/evidence.json'):value['target']='checkout'
                return value
        with tempfile.TemporaryDirectory() as directory,patch('builtins.print'),self.assertRaisesRegex(ValueError,'refund target'):
            connect(report(),Path(directory)/'state.json',WrongTarget(),agent='ai-refund-recovery')

    def test_prepare_defaults_to_plan_without_git_mutation(self):
        with patch('scripts.prepare_refund_incident.git',side_effect=AssertionError('Git mutation')):
            self.assertFalse(prepare()['apply'])

    def test_counterexamples_come_from_executed_wrong_patches(self):
        data=build()
        wrong=[r for r in data['rows'] if r['decision']=='rejected']
        self.assertEqual(len(wrong),2)
        self.assertTrue(all(r['incident_passes'] and r['counterexamples'] for r in wrong))
        self.assertTrue(all(c['expected']!=c['actual'] for r in wrong for c in r['counterexamples']))

    def test_missing_timeline_never_invents_a_run(self):
        with tempfile.TemporaryDirectory() as directory:
            result=timeline(directory,{})
        self.assertFalse(result['available'])
        self.assertTrue(all(s['status']=='pending' for s in result['stages']))

    def test_historical_timeline_never_inherits_different_candidate_review(self):
        captured={'schema_version':1,'status':'awaiting_human_review','incident':{},
                  'independent_evidence':{'repair':{'sha':'a'*40},'validation':{'passed':True}}}
        current={'available':True,'ready_for_review':True,'repair':{'sha':'b'*40},
                 'validation':{'adversarial':{'passed':True}},'review':{'decision':'approved'}}
        with tempfile.TemporaryDirectory() as directory:
            Path(directory,'connected-recovery.json').write_text(json.dumps(captured))
            result=timeline(directory,current)
        self.assertEqual(result['stages'][-1]['status'],'pending')
        self.assertEqual(result['stages'][-2]['status'],'pending')
