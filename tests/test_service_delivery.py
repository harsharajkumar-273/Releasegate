import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from service.github import GitHub, ProviderError
from service.ops import inspect, drain
from service.store import Store
from tests import test_service_store as fixtures
from tests.test_service_worker import Provider


class GitHubTransportTests(unittest.TestCase):
    def client(self, responses):
        client=object.__new__(GitHub);client.token='secret-never-print'
        self.calls=[]
        def opener(request,timeout):
            self.calls.append(request)
            result=responses.pop(0)
            if isinstance(result,Exception):raise result
            return io.BytesIO(result)
        client.open=opener
        return client

    @patch('service.github.time.sleep')
    def test_transient_read_recovers_with_bounded_retry(self,sleep):
        client=self.client([HTTPError('https://api.github.com',503,'upstream',{},None),URLError('offline'),b'{"ok":true}'])
        self.assertEqual(client.request('owner/repo','/pulls/1'),{'ok':True})
        self.assertEqual(len(self.calls),3);self.assertEqual(sleep.call_count,2)

    @patch('service.github.time.sleep')
    def test_permanent_http_failure_is_not_retried(self,sleep):
        client=self.client([HTTPError('https://api.github.com',403,'denied',{},None)])
        with self.assertRaises(HTTPError):client.request('owner/repo','/pulls/1')
        self.assertEqual(len(self.calls),1);sleep.assert_not_called()

    @patch('service.github.time.sleep')
    def test_exhausted_transport_failure_is_sanitized(self,sleep):
        client=self.client([URLError('secret-never-print') for _ in range(3)])
        with self.assertRaises(ProviderError) as error:client.request('owner/repo','/pulls/1')
        self.assertEqual(error.exception.category,'transport_unavailable')
        self.assertNotIn('secret-never-print',str(error.exception))
        self.assertEqual(len(self.calls),3)

    @patch('service.github.time.sleep')
    def test_status_writes_use_outbox_instead_of_blind_retry(self,sleep):
        client=self.client([URLError('lost response')])
        with self.assertRaises(ProviderError):client.request('owner/repo','/statuses/'+'a'*40,{'state':'success'})
        self.assertEqual(len(self.calls),1);sleep.assert_not_called()

    def test_invalid_or_oversized_responses_are_provider_errors(self):
        for response,category in [(b'not json','invalid_response'),(b'x'*2_000_001,'response_too_large')]:
            client=self.client([response])
            with self.assertRaises(ProviderError) as error:client.request('owner/repo','/pulls/1')
            self.assertEqual(error.exception.category,category)


class DeliveryOperationsTests(unittest.TestCase):
    setUp=fixtures.ServiceStoreTests.setUp
    submit=fixtures.ServiceStoreTests.submit

    def policies(self):return {'project':{'config':fixtures.CONFIG,'policy':'policy1'}}

    def test_delivery_failure_is_visible_and_survives_restart(self):
        job=self.submit();provider=Provider();provider.available=False
        result=drain(self.store,self.policies(),provider)
        self.assertEqual(result['pending_status_publications'],1)
        restarted=Store(self.store.path,clock=lambda:self.now)
        report=inspect(restarted,job)
        self.assertEqual(report['status'],'queued')
        delivery=report['status_publication']
        self.assertEqual(delivery['state'],'pending')
        self.assertEqual(delivery['attempts_since_success'],1)
        self.assertEqual(delivery['last_error'],'provider_or_storage_unavailable')
        self.assertNotIn('token',report);self.assertNotIn('token',delivery)
        self.now+=10;provider.available=True
        result=drain(restarted,self.policies(),provider)
        self.assertEqual(result['pending_status_publications'],0)
        delivery=inspect(restarted,job)['status_publication']
        self.assertEqual(delivery['state'],'delivered')
        self.assertIsNone(delivery['last_error'])
        self.assertEqual(delivery['last_success_at'],self.now)
        self.assertEqual(restarted.get(job)['attempts'],0)

    def test_drain_preserves_backoff_and_does_not_run_verification(self):
        self.submit();provider=Provider();provider.available=False
        drain(self.store,self.policies(),provider)
        provider.available=True
        self.assertEqual(drain(self.store,self.policies(),provider)['attempted_publications'],0)
        self.assertEqual(provider.sent,[])
        self.assertEqual(inspect(self.store)['jobs_by_status'],{'queued':1})

    def test_skipped_stale_status_is_not_misreported_as_delivered(self):
        job_id=self.submit();provider=Provider()
        provider.publish=lambda *args:False
        result=drain(self.store,self.policies(),provider)
        self.assertEqual(result['pending_status_publications'],0)
        delivery=inspect(self.store,job_id)['status_publication']
        self.assertEqual(delivery['state'],'superseded')
        self.assertIsNone(delivery['last_success_at'])

    def test_drain_refuses_mismatched_or_incomplete_policy(self):
        self.submit();provider=Provider()
        with self.assertRaises(ValueError):drain(self.store,{'project':{'policy':'stale'}},provider)
        with self.assertRaises(ValueError):drain(self.store,{},provider)
        with self.assertRaises(ValueError):drain(self.store,self.policies(),provider,limit=0)
        self.assertEqual(provider.sent,[])

    def test_http_diagnostics_do_not_store_provider_response_secrets(self):
        self.submit();provider=Provider()
        def denied(*args):raise HTTPError('https://api.github.com/secret',403,'sensitive body',{},None)
        provider.pull=denied
        drain(self.store,self.policies(),provider)
        publication=self.store.claim_publication()
        self.assertIsNone(publication)
        job_id=self.submit()
        self.assertEqual(inspect(self.store,job_id)['status_publication']['last_error'],'github_http_403')

    def test_first_version_database_is_migrated_without_losing_pending_delivery(self):
        path=Path(self.directory.name)/'legacy.db'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE publications(job TEXT PRIMARY KEY,revision INTEGER,dirty INTEGER DEFAULT 1,token TEXT,lease_until REAL DEFAULT 0,available REAL DEFAULT 0,attempts INTEGER DEFAULT 0)')
            db.execute("INSERT INTO publications(job,revision) VALUES('legacy',1)")
        store=Store(path,clock=lambda:self.now)
        self.assertEqual(store.publication_status('legacy')['state'],'pending')
        claimed=store.claim_publication();store.publication_finished(claimed,True)
        self.assertEqual(Store(path).publication_status('legacy')['state'],'delivered')
