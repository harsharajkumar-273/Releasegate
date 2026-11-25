"""PostgreSQL backend for the verification queue, for workers on more than one host.

Same state machine and fencing rules as service.store.Store. Differences that matter:
- Queue claims use FOR UPDATE SKIP LOCKED, so workers never block each other.
- Every other write runs under one advisory lock, standing in for SQLite's single
  writer (BEGIN IMMEDIATE); claims deliberately do not, which is what lets them scale.
- Lease timestamps come from each caller's clock. Across hosts, keep clocks in sync
  (NTP); skew shortens or lengthens leases by the skew.
"""
from contextlib import contextmanager
import time

import psycopg

from service.store import Store

LOCK_KEY = 7243019


class Row(dict):
    """Name access like sqlite3.Row, plus positional access."""
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def row_factory(cursor):
    names = [column.name for column in cursor.description or ()]
    return lambda values: Row(zip(names, values))


class Connection:
    """Gives a psycopg connection the small sqlite3 surface Store relies on."""
    def __init__(self, dsn):
        self.raw = psycopg.connect(dsn, row_factory=row_factory)

    def execute(self, sql, params=()):
        return self.raw.execute(sql.replace('?', '%s'), params)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


SCHEMA = '''
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, policy TEXT NOT NULL, config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pulls (
  project TEXT, number INTEGER, head TEXT, active INTEGER,
  PRIMARY KEY(project,number));
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, project TEXT, number INTEGER, head TEXT,
  base TEXT, policy TEXT, status TEXT, attempts INTEGER DEFAULT 0,
  token TEXT, lease_until DOUBLE PRECISION, available DOUBLE PRECISION,
  created DOUBLE PRECISION, updated DOUBLE PRECISION, report TEXT, error TEXT,
  UNIQUE(project,number,head,base,policy));
CREATE TABLE IF NOT EXISTS deliveries (
  project TEXT, delivery TEXT, digest TEXT, job TEXT,
  PRIMARY KEY(project,delivery));
CREATE TABLE IF NOT EXISTS audit (
  id BIGSERIAL PRIMARY KEY, job TEXT, state TEXT, at DOUBLE PRECISION, detail TEXT);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(status,available);
CREATE TABLE IF NOT EXISTS publications (
  job TEXT PRIMARY KEY, revision INTEGER, dirty INTEGER DEFAULT 1,
  token TEXT, lease_until DOUBLE PRECISION DEFAULT 0, available DOUBLE PRECISION DEFAULT 0,
  attempts INTEGER DEFAULT 0, last_error TEXT, last_success_at DOUBLE PRECISION, last_outcome TEXT);
'''


class PostgresStore(Store):
    def __init__(self, dsn, clock=time.time):
        self.path = dsn
        self.clock = clock
        with self.transaction() as db:
            for statement in SCHEMA.split(';'):
                if statement.strip():
                    db.execute(statement)

    def row_lock(self, alias=''):
        return ' FOR UPDATE' + (' OF ' + alias if alias else '') + ' SKIP LOCKED'

    def connect(self):
        return Connection(self.path)

    @contextmanager
    def transaction(self, serial=True):
        db = self.connect()
        try:
            if serial:
                db.execute('SELECT pg_advisory_xact_lock(%d)' % LOCK_KEY)
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
