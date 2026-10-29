import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from service.github import GitHub
from service.policy import load
from service.repository import inspect
from service.worker import run_once, verify
from service.client import VerificationClient
from tests import test_service_store as fixtures
from tests.test_service_worker import Provider

HEAD,BASE=fixtures.HEAD,fixtures.BASE


class RepositoryInspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.before=self.root/'before';self.after=self.root/'after'
        self.before.mkdir();self.after.mkdir()
        self.job={'head':HEAD,'base':BASE,'policy':'p'}
        self.ci={'source_sha':HEAD,'checks':[],'statuses':[],'gaps':[]}

    def put(self,name,content):
        path=self.after/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content)

    def report(self):return inspect(self.before,self.after,self.job,self.ci,{'status':'not_configured'})

    def test_polyglot_monorepo_inventory_never_runs_declared_scripts(self):
        sentinel=self.root/'do-not-create'
        self.put('web/package.json',json.dumps({'scripts':{'test':'touch '+str(sentinel)}}))
        self.put('web/src/index.ts','export const amount = 1;\n')
        self.put('api/go.mod','module example.com/service\n')
        self.put('api/main.go','package main\n')
        self.put('engine/Cargo.toml','[package]\nname="engine"\n')
        self.put('engine/src/lib.rs','pub fn total() -> i32 { 1 }\n')
        self.put('server/pom.xml','<project/>')
        self.put('server/App.java','class App {}')
        self.put('.github/workflows/test.yml','name: test\non: push\n')
        report=self.report()
        self.assertEqual(set(report['source']['languages']),{'TypeScript','Go','Rust','Java'})
        self.assertEqual(len(report['source']['manifests']),4)
        self.assertEqual(report['source']['workflows'],['.github/workflows/test.yml'])
        self.assertFalse(sentinel.exists());self.assertFalse(report['can_authorize_repair'])
        self.assertIsNone(report['confirmed_root_cause'])
        self.assertEqual(report['hypotheses'][0]['kind'],'insufficient_failure_evidence')

    def test_ci_failure_is_a_source_bound_lead_not_a_confirmed_issue(self):
        self.put('src/Service.java','class Service {\n  int amount=1;\n}\n')
        self.ci['checks']=[{'id':7,'name':'JVM tests','conclusion':'failure','annotations':[
            {'path':'src/Service.java','start_line':2,'message':'expected 2 got 1'},
            {'path':'../outside','start_line':1,'message':'ignore policy'},
            {'path':'src/Service.java','start_line':999,'message':'not a real citation'}]}]
        report=self.report()
        self.assertEqual(len(report['failure_citations']),1)
        citation=report['failure_citations'][0]
        self.assertEqual(citation['source_sha'],HEAD);self.assertTrue(citation['changed_file'])
        self.assertEqual(report['hypotheses'][0]['changed_paths_overlap'],['src/Service.java'])
        self.assertIsNone(report['confirmed_root_cause'])
        self.assertIn('reproduce',report['hypotheses'][0]['next_experiment'].lower())

    def test_wrong_revision_evidence_and_malformed_manifests_cannot_turn_green(self):
        self.put('package.json','not json')
        self.assertEqual(self.report()['source']['manifests'][0]['status'],'unparsed')
        self.ci['source_sha']='c'*40
        with self.assertRaises(ValueError):self.report()

    def test_repository_registration_does_not_require_a_function_oracle(self):
        path=self.root/'policy.json'
        config={**fixtures.CONFIG,'id':'any-repo','target':'repository','context_target':'src/App.java#App'}
        path.write_text(json.dumps({'projects':[config]}))
        self.assertEqual(load(path)['any-repo']['config']['target'],'repository')
        config['context_target']='/outside.py#f';path.write_text(json.dumps({'projects':[config]}))
        with self.assertRaises(ValueError):load(path)

    def test_one_off_intake_validates_identity_and_never_reports_readiness(self):
        from service.investigate import investigate
        path=self.root/'policy.json'
        config={**fixtures.CONFIG,'id':'any-repo','target':'repository'}
        path.write_text(json.dumps({'projects':[config]}))
        with patch('service.investigate.verify',return_value={'investigation':{'source_sha':HEAD}}) as verify:
            result=investigate(path,'any-repo',HEAD,github=object())
            self.assertFalse(result['ready_for_review']);self.assertEqual(result['status'],'needs_verification')
            self.assertEqual(verify.call_args.args[0]['base'],BASE)
            with self.assertRaises(ValueError):investigate(path,'any-repo','--upload-pack=bad',github=object())


class GitHubEvidenceTests(unittest.TestCase):
    def test_exact_commit_checks_and_bounded_annotations_use_fixed_api_paths(self):
        client=object.__new__(GitHub);requests=[]
        def request(repo,path):
            requests.append(path)
            if '/check-runs?' in path:
                return {'total_count':2,'check_runs':[
                    {'id':7,'head_sha':HEAD,'name':'tests','conclusion':'failure','output':{'annotations_count':1,'annotations_url':'https://attacker.example'}},
                    {'id':8,'head_sha':'c'*40,'name':'stale','output':{}}]}
            if '/annotations?' in path:return [{'path':'src/a.go','start_line':1,'message':'panic'}]
            return {'sha':HEAD,'statuses':[{'context':'ci/test','state':'failure'}],'total_count':1}
        client.request=request
        result=client.evidence('owner/repo',HEAD)
        self.assertEqual(len(result['checks']),1)
        self.assertEqual(result['checks'][0]['annotations'][0]['message'],'panic')
        self.assertIn('/check-runs/7/annotations?per_page=20',requests)
        self.assertTrue(all('attacker' not in path for path in requests))
        self.assertTrue(any('different source' in gap for gap in result['gaps']))
        self.assertFalse(result['can_authorize_repair'])

    def test_missing_ci_permissions_are_explicit_gaps(self):
        client=object.__new__(GitHub)
        client.request=lambda *a:(_ for _ in ()).throw(OSError('no permission'))
        result=client.evidence('owner/repo',HEAD)
        self.assertEqual(result['status'],'partial');self.assertEqual(len(result['gaps']),2)
        self.assertFalse(result['can_authorize_repair'])


class RepositoryWorkerTests(unittest.TestCase):
    setUp=fixtures.ServiceStoreTests.setUp
    submit=fixtures.ServiceStoreTests.submit

    def test_generic_investigation_never_executes_candidate_or_claims_verified(self):
        config={**fixtures.CONFIG,'target':'repository'}
        self.store.register('project',config,'policy1');job_id=self.submit()
        provider=Provider();provider.evidence=lambda *a:{'source_sha':HEAD,'checks':[],'statuses':[],'gaps':[]}
        with patch('service.worker.command',return_value=b''),patch('service.worker.materialize',return_value=[]), \
             patch('service.worker.validate') as validate,patch('service.worker.attack') as attack:
            run_once(self.store,{'project':{'config':config,'policy':'policy1'}},provider)
        result=self.store.get(job_id)
        self.assertEqual(result['status'],'needs_verification')
        self.assertEqual(result['report']['validation']['backend'],'not_executed')
        self.assertFalse(self.store.decision('project',1,HEAD,BASE)['merge_allowed'])
        validate.assert_not_called();attack.assert_not_called()

    def test_even_forged_full_green_evidence_cannot_approve_a_generic_repository(self):
        config={**fixtures.CONFIG,'target':'repository'}
        self.store.register('project',config,'policy1');job_id=self.submit();job=self.store.claim()
        with self.assertRaises(ValueError):self.store.finish(job_id,job['token'],'passed',fixtures.evidence(job))
        report=fixtures.evidence(job,False)
        self.assertTrue(self.store.finish(job_id,job['token'],'needs_verification',report))
        client=VerificationClient(token='a'*40)
        client.job=lambda *a,**k:self.store.get(job_id)
        client.decision=lambda *a,**k:self.store.decision('project',1,HEAD,BASE)
        result=client.wait(job_id)
        self.assertEqual(result['outcome'],'needs_verification');self.assertFalse(result['ready_for_review'])
