import unittest
from unittest.mock import patch
from service.worker import run_once, publish_pending, InfrastructureError
from tests import test_service_store as fixtures
CONFIG, HEAD, BASE, NEXT, evidence = fixtures.CONFIG, fixtures.HEAD, fixtures.BASE, fixtures.NEXT, fixtures.evidence


class Provider:
    def __init__(self):self.head=HEAD;self.available=True;self.sent=[]
    def pull(self,config,number):
        if not self.available:raise OSError('provider unavailable')
        return {'head':self.head,'base':BASE,'active':True}
    def publish(self,config,job,decision):
        if not self.available:raise OSError('provider unavailable')
        self.sent.append(decision)
        return True


class ServiceWorkerTests(unittest.TestCase):
    setUp=fixtures.ServiceStoreTests.setUp
    submit=fixtures.ServiceStoreTests.submit
    def run_job(self, execute, provider=None):
        return run_once(self.store,{'project':{'config':CONFIG,'policy':'policy1'}},provider or Provider(),execute=execute)
    def test_passed_repair_gets_source_bound_verdict(self):
        job_id=self.submit();self.run_job(lambda j,c,g:evidence(j))
        self.assertEqual(self.store.get(job_id)['status'],'passed')
    def test_wrong_repair_is_rejected_without_retry(self):
        job_id=self.submit();self.run_job(lambda j,c,g:evidence(j,False))
        self.assertEqual(self.store.get(job_id)['status'],'rejected')
    def test_docker_infrastructure_error_is_distinct_and_retried(self):
        def broken(*args):raise InfrastructureError('Docker down')
        job_id=self.submit();self.run_job(broken)
        result=self.store.get(job_id)
        self.assertEqual(result['status'],'queued')
        self.assertIn('infrastructure_failed',[e['state'] for e in result['history']])
    def test_reference_runtime_failure_is_retried_without_rejecting_candidate(self):
        from service.worker import verify
        job_id=self.submit()
        with patch('service.worker.command',return_value=b''), \
             patch('service.worker.materialize'), \
             patch('service.worker.validate',side_effect=RuntimeError('Reference sandbox down')):
            self.run_job(verify)
        result=self.store.get(job_id)
        self.assertEqual(result['status'],'queued')
        self.assertIn('infrastructure_failed',[row['state'] for row in result['history']])
    def test_head_changes_during_execution_cannot_pass(self):
        provider=Provider();job_id=self.submit()
        def execute(job,*args):provider.head=NEXT;return evidence(job)
        self.run_job(execute,provider)
        self.assertEqual(self.store.get(job_id)['status'],'cancelled')
    def test_graph_or_agent_cannot_supply_a_forged_green_report(self):
        job_id=self.submit();self.run_job(lambda j,c,g:{'validation':{'passed':True},'reasoning':{'passed':True}})
        self.assertNotEqual(self.store.get(job_id)['status'],'passed')
    def test_failed_status_publication_is_not_dropped(self):
        self.submit();provider=Provider();provider.available=False
        self.assertTrue(publish_pending(self.store,provider))
        self.now+=20;provider.available=True
        self.assertTrue(publish_pending(self.store,provider))
        self.assertEqual(len(provider.sent),1)
        self.assertIsNone(self.store.claim_publication())
