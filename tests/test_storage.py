import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from app.controller import Controller
from app.storage import StateError


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'state.db'

    def test_restart_preserves_evidence_and_deduplication(self):
        first = Controller(self.path)
        first.release('good', 'healthy')
        first.release('bad', 'broken')
        before = first.snapshot()
        restarted = Controller(self.path)
        self.assertEqual(restarted.snapshot(), before)
        self.assertTrue(restarted.release('bad', 'broken')['duplicate'])
        self.assertEqual(restarted.snapshot(), before)
        self.assertEqual(restarted.incident(1)['failures'][0]['actual_cents'], 9000)

    def test_separate_controllers_serialize_same_event(self):
        controllers = [Controller(self.path) for _ in range(8)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda c: c.release('same', 'broken'), controllers))
        self.assertEqual(sum(bool(r.get('duplicate')) for r in results), 7)
        snapshot = Controller(self.path).snapshot()
        self.assertEqual(len(snapshot['incidents']), 1)
        self.assertEqual([e['id'] for e in snapshot['events']], list(range(1, 6)))

    def test_write_failure_rolls_back_memory_and_disk(self):
        c = Controller(self.path)
        c.release('good', 'healthy')
        before = c.snapshot()
        with patch.object(c.store, 'save', side_effect=sqlite3.OperationalError('disk full')):
            with self.assertRaises(sqlite3.OperationalError):
                c.release('bad', 'broken')
        self.assertEqual(c.state()['active'], 'candidate-healthy')
        self.assertEqual(Controller(self.path).snapshot(), before)
        self.assertNotIn('bad', c.processed)

    def test_unknown_version_fails_without_overwriting(self):
        c = Controller(self.path)
        c.release('good', 'healthy')
        with closing(sqlite3.connect(self.path)) as db, db:
            payload = json.dumps({'schema_version': 999})
            db.execute('UPDATE controller_state SET payload=?', (payload,))
        with self.assertRaises(StateError):
            Controller(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT payload FROM controller_state').fetchone()[0], payload)

    def test_invalid_release_creates_no_events(self):
        c = Controller(self.path)
        with self.assertRaises(ValueError):
            c.release('event', 'unknown')
        self.assertFalse(c.snapshot()['events'])
