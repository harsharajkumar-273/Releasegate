"""Runs the queue, worker and multi-process suites against PostgreSQL.

Set RECOVERY_TEST_PG to a postgresql:// URL of a scratch database (each test gets its
own schema and drops it). Skipped when unset or when psycopg is not installed.
"""
import os
import unittest
from urllib.parse import quote
from uuid import uuid4

from tests import test_distributed_claims as distributed
from tests import test_service_store as store_tests
from tests import test_service_worker as worker_tests

DSN = os.environ.get('RECOVERY_TEST_PG')
try:
    import psycopg
except ImportError:
    psycopg = None


def drop_schema(schema):
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute('DROP SCHEMA %s CASCADE' % schema)


class PostgresFixture:
    def make_path(self):
        schema = 'test_' + uuid4().hex
        with psycopg.connect(DSN, autocommit=True) as admin:
            admin.execute('CREATE SCHEMA ' + schema)
        self.addCleanup(drop_schema, schema)
        return DSN + ('&' if '?' in DSN else '?') + 'options=' + quote('-csearch_path=' + schema)

    def setUp(self):
        self.now = 100.
        self.path = self.make_path()
        from service.pgstore import PostgresStore
        self.store = PostgresStore(self.path, clock=lambda: self.now)
        self.store.register('project', store_tests.CONFIG, 'policy1')


needs_postgres = unittest.skipUnless(DSN and psycopg, 'set RECOVERY_TEST_PG and install psycopg')


@needs_postgres
class PostgresStoreTests(PostgresFixture, store_tests.ServiceStoreTests):
    pass


@needs_postgres
class PostgresWorkerTests(PostgresFixture, worker_tests.ServiceWorkerTests):
    pass


@needs_postgres
class PostgresDistributedTests(distributed.DistributedQueueTests):
    make_path = PostgresFixture.make_path


if __name__ == '__main__':
    unittest.main()
