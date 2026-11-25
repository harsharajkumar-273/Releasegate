from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from service.store import Store, Conflict

BASE='a'*40
HEAD='b'*40
NEXT='c'*40
CONFIG={'repository':'owner/repo','base_ref':'incident/test','baseline_sha':BASE,'target':'checkout'}


def evidence(job, passed=True):
    validation={'passed':passed,'backend':'docker','adversarial':{'passed':passed}}
    for stage in ['before','after','existing_tests','contracts']:
        validation[stage]={'exit_code':1 if stage=='before' else 0,'source_unchanged':True}
    return {'head_sha':job['head'],'base_sha':job['base'],'policy':job['policy'],'validation':validation}


class ServiceStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.now=100.
        self.store=Store(Path(self.directory.name)/'state.db',clock=lambda:self.now)
        self.store.register('project',CONFIG,'policy1')
    def submit(self,delivery='event1',head=HEAD,number=1):
        return self.store.submit('project',number,head,BASE,delivery,b'payload')[0]
    def pass_job(self):
        job=self.store.claim();self.assertTrue(self.store.finish(job['id'],job['token'],'passed',evidence(job)));return job
    def test_duplicate_payload_and_route_conflicts(self):
        first=self.submit()
        self.assertEqual(first,self.submit())
        with self.assertRaises(Conflict):self.store.submit('project',1,HEAD,BASE,'event1',b'different')
        with self.assertRaises(Conflict):self.submit(number=2)
        with ThreadPoolExecutor(4) as pool:
            ids=list(pool.map(lambda _:self.submit('concurrent'),range(8)))
        self.assertEqual(set(ids),{first})
    def test_concurrent_workers_cannot_claim_same_job(self):
        self.submit()
        with ThreadPoolExecutor(8) as pool:claims=list(pool.map(lambda _:self.store.claim(),range(8)))
        self.assertEqual(sum(j is not None for j in claims),1)
    def test_worker_cannot_claim_a_different_project_or_policy(self):
        job_id=self.submit()
        self.assertIsNone(self.store.claim(policies={'project':'old-policy'}))
        self.assertIsNone(self.store.claim(policies={'other':'policy1'}))
        self.assertEqual(self.store.get(job_id)['attempts'],0)
        self.assertIsNotNone(self.store.claim(policies={'project':'policy1'}))
    def test_expired_worker_is_fenced_after_restart(self):
        self.submit();old=self.store.claim(lease=10);self.now+=11
        restarted=type(self.store)(self.store.path,clock=lambda:self.now);new=restarted.claim(lease=10)
        self.assertNotEqual(old['token'],new['token'])
        self.assertFalse(self.store.finish(old['id'],old['token'],'passed',evidence(old)))
        self.assertTrue(restarted.finish(new['id'],new['token'],'passed',evidence(new)))
    def test_push_invalidates_verdict_and_late_completion(self):
        old_id=self.submit();old=self.store.claim()
        new_id=self.submit('push',NEXT)
        self.assertNotEqual(old_id,new_id)
        self.assertFalse(self.store.finish(old_id,old['token'],'passed',evidence(old)))
        self.assertFalse(self.store.decision('project',1,NEXT,BASE)['merge_allowed'])
        self.pass_job()
        self.assertTrue(self.store.decision('project',1,NEXT,BASE)['merge_allowed'])
    def test_fresh_remote_head_denies_without_waiting_for_webhook(self):
        self.submit();self.pass_job()
        self.assertFalse(self.store.decision('project',1,NEXT,BASE)['merge_allowed'])
        self.assertFalse(self.store.decision('project',1,HEAD,NEXT)['merge_allowed'])
        self.assertFalse(self.store.decision('project',1,HEAD,BASE,active=False)['merge_allowed'])
    def test_policy_update_and_project_boundaries(self):
        self.submit();self.pass_job()
        self.store.register('project',CONFIG,'policy2')
        self.assertFalse(self.store.decision('project',1,HEAD,BASE)['merge_allowed'])
        self.store.register('other',CONFIG,'policy1')
        self.assertFalse(self.store.decision('other',1,HEAD,BASE)['merge_allowed'])
    def test_forged_or_partial_success_is_refused(self):
        self.submit();job=self.store.claim()
        for report in [None,{},evidence({**job,'head':NEXT})]:
            with self.assertRaises(ValueError):self.store.finish(job['id'],job['token'],'passed',report)
        report=evidence(job);report['validation']['existing_tests']['source_unchanged']=False
        with self.assertRaises(ValueError):self.store.finish(job['id'],job['token'],'passed',report)
    def test_retry_is_bounded_and_rejection_is_not_retried(self):
        job_id=self.submit()
        for attempt in range(3):
            job=self.store.claim();self.assertEqual(job['attempts'],attempt+1)
            self.store.finish(job_id,job['token'],'infrastructure_failed',error='Docker unavailable')
            self.now+=10
        self.assertEqual(self.store.get(job_id)['status'],'infrastructure_failed')
        self.assertIsNone(self.store.claim())
        other=self.submit('next',NEXT);job=self.store.claim()
        self.store.finish(other,job['token'],'rejected',evidence(job,False))
        self.assertIsNone(self.store.claim())
    def test_cancellation_and_closure_cannot_publish_late_pass(self):
        job_id=self.submit();job=self.store.claim();self.store.cancel(job_id)
        self.assertFalse(self.store.finish(job_id,job['token'],'passed',evidence(job)))
        self.submit('reopen');job=self.store.claim();self.store.finish(job_id,job['token'],'passed',evidence(job))
        self.store.submit('project',1,HEAD,BASE,'closed',b'closed',active=False)
        self.assertFalse(self.store.decision('project',1,HEAD,BASE)['merge_allowed'])
    def test_invalid_baseline_and_inputs_cannot_enqueue(self):
        with self.assertRaises(Conflict):self.store.submit('project',1,HEAD,NEXT,'id',b'x')
        with self.assertRaises(ValueError):self.submit(head='bad')
        with self.assertRaises(ValueError):self.submit(number=True)
    def test_report_does_not_expose_worker_token_and_records_audit(self):
        job_id=self.submit();job=self.pass_job();result=self.store.get(job_id)
        self.assertNotIn('token',result)
        self.assertEqual([x['state'] for x in result['history']],['queued','running','passed'])
    def test_publication_is_durable_serialized_and_new_state_not_lost(self):
        self.submit();first=self.store.claim_publication()
        self.assertIsNone(self.store.claim_publication())
        self.pass_job()
        self.store.publication_finished(first,True)
        second=self.store.claim_publication()
        self.assertGreater(second['revision'],first['revision'])
        self.store.publication_finished(second,False)
        self.assertIsNone(self.store.claim_publication())
        self.now+=20
        recovered=type(self.store)(self.store.path,clock=lambda:self.now).claim_publication()
        self.assertIsNotNone(recovered)
