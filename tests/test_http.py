import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
import sqlite3
from app.server import create_server
from app.storage import StateError


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = create_server(('127.0.0.1', 0), demo_enabled=True)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, extra=None):
        c = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        headers = {'Content-Type': 'application/json', 'X-Release-Token': self.server.release_token}
        headers.update(extra or {})
        c.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        r = c.getresponse()
        status, payload = r.status, json.loads(r.read())
        c.close()
        return status, payload

    def test_conflicting_event_returns_409(self):
        self.assertEqual(self.request('POST','/api/releases', {'event_id':'same','scenario':'broken'})[0],200)
        self.assertEqual(self.request('POST','/api/releases', {'event_id':'same','scenario':'healthy'})[0],409)

    def test_cross_origin_denied(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Origin':'https://evil.example'})[0],403)

    def test_release_token_required(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'X-Release-Token':''})[0],403)

    def test_non_json_denied(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Content-Type':'text/plain'})[0],415)

    def test_negative_length_is_400(self):
        self.assertEqual(self.request('POST','/api/releases', {}, {'Content-Length':'-1'})[0],400)

    def test_storage_errors_are_503(self):
        for exc in [StateError('version'), sqlite3.OperationalError('storage'), OSError('disk')]:
            with patch.object(self.server.controller,'snapshot',side_effect=exc):
                self.assertEqual(self.request('GET','/api/state')[0],503)
