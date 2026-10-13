"""Transactional local state. Cloud replicas require a shared durable backend."""
import json
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path


class StateError(RuntimeError):
    pass


class StateStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS controller_state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)')

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA synchronous=FULL')
        return db

    def read(self, db):
        row = db.execute('SELECT payload FROM controller_state WHERE id=1').fetchone()
        if row is None:
            return None
        try:
            state = json.loads(row[0])
        except (ValueError, TypeError) as exc:
            raise StateError('Stored state is unreadable') from exc
        if not isinstance(state, dict) or state.get('schema_version') != 1:
            raise StateError('Unsupported stored state version; refusing to overwrite')
        return state

    def load(self):
        db = self.connect()
        try:
            return self.read(db)
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        db = self.connect()
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def save(self, db, state):
        db.execute('INSERT INTO controller_state(id,payload) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload', (json.dumps(state),))
