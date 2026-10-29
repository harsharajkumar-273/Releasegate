from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from service.api import Server
from service.client import VerificationClient, ClientError
from service.credentials import issue, read, revoke, principal
from service.store import Store
from tests.test_service_store import CONFIG, HEAD, BASE
from tests.test_service_worker import Provider


def token(path):return Path(path).read_text().strip().split('=',1)[1]


class CredentialRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.registry=self.root/'grants.json'
        self.registered={'project','other'}

    def test_issue_keeps_plaintext_out_of_registry_and_results(self):
        env=self.root/'agent.env'
        result=issue(self.registry,env,'agent',['project'],self.registered)
        secret=token(env)
        self.assertNotIn(secret,self.registry.read_text());self.assertNotIn(secret,json.dumps(result))
        self.assertEqual(env.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.registry.stat().st_mode & 0o777,0o600)
        identity=principal('Bearer '+secret,'owner'*10,read(self.registry,self.registered))
        self.assertFalse(identity['owner']);self.assertEqual(identity['projects'],{'project'})

    def test_existing_credential_file_and_grant_identity_are_never_overwritten(self):
        env=self.root/'agent.env';env.write_text('keep me')
        with self.assertRaises(FileExistsError):issue(self.registry,env,'agent',['project'],self.registered)
        self.assertEqual(env.read_text(),'keep me');self.assertFalse(self.registry.exists())
        issue(self.registry,self.root/'new.env','agent',['project'],self.registered)
        previous=self.registry.read_bytes()
        with self.assertRaises(ValueError):issue(self.registry,self.root/'again.env','agent',['other'],self.registered)
        self.assertEqual(self.registry.read_bytes(),previous)

    def test_scopes_require_explicit_registered_projects(self):
        for projects in [[],['*'],['unknown'],['project','project']]:
            with self.assertRaises(ValueError):issue(self.registry,self.root/'bad.env','agent',projects,self.registered)
        self.assertFalse(self.registry.exists())

    def test_revocation_removes_authority_but_does_not_delete_env_file(self):
        env=self.root/'agent.env';issue(self.registry,env,'agent',['project'],self.registered)
        secret=token(env);revoke(self.registry,'agent',self.registered)
        self.assertIsNone(principal('Bearer '+secret,'owner'*10,read(self.registry,self.registered)))
        self.assertTrue(env.exists())
        with self.assertRaises(ValueError):revoke(self.registry,'agent',self.registered)

    def test_concurrent_issuance_preserves_all_grants(self):
        def add(index):issue(self.registry,self.root/f'{index}.env',f'agent{index}',['project'],self.registered)
        with ThreadPoolExecutor(4) as pool:list(pool.map(add,range(8)))
        self.assertEqual(len(read(self.registry,self.registered)['grants']),8)

    def test_symlink_or_world_readable_registry_is_rejected(self):
        issue(self.registry,self.root/'agent.env','agent',['project'],self.registered)
        link=self.root/'link.json';link.symlink_to(self.registry)
        with self.assertRaises(ValueError):read(link,self.registered)
        self.registry.chmod(0o644)
        with self.assertRaises(ValueError):read(self.registry,self.registered)

    def test_duplicate_digests_and_unknown_fields_are_rejected(self):
        issue(self.registry,self.root/'agent.env','agent',['project'],self.registered)
        value=read(self.registry,self.registered)
        value['grants'].append({**value['grants'][0],'id':'second'})
        self.registry.write_text(json.dumps(value))
        with self.assertRaises(ValueError):read(self.registry,self.registered)
        value['grants']=value['grants'][:1];value['grants'][0]['owner']=True
        self.registry.write_text(json.dumps(value))
        with self.assertRaises(ValueError):read(self.registry,self.registered)


class ScopedHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.registry=root/'grants.json';self.env=root/'agent.env'
        self.policies={p:{'config':CONFIG,'policy':'policy1'} for p in ['project','other']}
        issue(self.registry,self.env,'agent',['project'],set(self.policies))
        self.secret=token(self.env);self.store=Store(root/'state.db')
        for p in self.policies:self.store.register(p,CONFIG,'policy1')
        self.provider=Provider()
        self.server=Server(('127.0.0.1',0),self.store,self.policies,self.provider,'o'*40,'w'*40,self.registry)
        self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close(),self.thread.join()))
        self.client=VerificationClient(f'http://127.0.0.1:{self.server.server_port}',self.secret)
        self.owner=VerificationClient(f'http://127.0.0.1:{self.server.server_port}','o'*40)

    def test_scoped_client_can_submit_and_read_its_own_project(self):
        queued=self.client.submit('project',1,'first')
        job=self.client.job(queued['job_id'])
        self.assertEqual(job['project'],'project')
        self.assertFalse(self.client.decision('project',1)['merge_allowed'])

    def test_other_project_paths_and_job_ids_do_not_leak_evidence(self):
        other=self.store.submit('other',1,HEAD,BASE,'private',b'{}')[0]
        self.provider.available=False
        for action in [lambda:self.client.submit('other',1,'attempt'),
                       lambda:self.client.decision('other',1),lambda:self.client.job(other),
                       lambda:self.client.job('f'*32)]:
            with self.assertRaises(ClientError) as error:action()
            self.assertEqual(error.exception.status,404)
        self.assertEqual(self.store.get(other)['attempts'],0)

    def test_owner_only_metrics_and_webhook_secret_are_separate_authorities(self):
        with self.assertRaises(ClientError) as error:self.client.request('/v1/metrics')
        self.assertEqual(error.exception.status,403)
        self.assertIn('jobs_by_status',self.owner.request('/v1/metrics'))
        with self.assertRaises(ClientError) as error:self.client.request('/v1/webhooks/github',b'{}')
        self.assertEqual(error.exception.status,401)
        with self.assertRaises(ClientError) as error:self.client.request('/v1/grants',b'{}')
        self.assertEqual(error.exception.status,404)

    def test_revocation_is_effective_on_next_request_without_server_restart(self):
        self.client.submit('project',1,'first')
        revoke(self.registry,'agent',set(self.policies))
        with self.assertRaises(ClientError) as error:self.client.decision('project',1)
        self.assertEqual(error.exception.status,401)
        self.assertIn('jobs_by_status',self.owner.request('/v1/metrics'))

    def test_corrupt_registry_fails_closed_but_owner_can_inspect(self):
        self.registry.write_text('broken')
        with self.assertRaises(ClientError) as error:self.client.decision('project',1)
        self.assertEqual(error.exception.status,503)
        self.assertIn('jobs_by_status',self.owner.request('/v1/metrics'))
