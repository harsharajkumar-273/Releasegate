"""HTTP application factory; importing this module creates no database."""
import hmac
import json
import os
import re
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from uuid import uuid4
from app.controller import Controller, EventConflict
from app.storage import StateError
from app.evidence import Evidence, EvidenceError
from app.verification import VerificationJob

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'


def load_trust(path):
    """Read-only, bounded snapshot produced by scripts/build_trust_report.py."""
    if not path.exists():
        return {'available': False, 'reason': 'No trust report generated yet'}
    if path.stat().st_size > 200000:
        raise EvidenceError('Trust report exceeds size limit')
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, TypeError) as exc:
        raise EvidenceError('Trust report is unreadable') from exc
    if not isinstance(data, dict) or data.get('schema_version') != 1:
        raise EvidenceError('Unsupported trust report format')
    return {**data, 'available': True}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def response_headers(self, content_type):
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    def reply(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.response_headers('application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if self.server.demo_enabled and not self.local_host():
                return self.reply({'error': 'Untrusted local Host'}, 403)
            self.get()
        except (sqlite3.Error, OSError, StateError, EvidenceError):
            self.reply({'error': 'Service storage unavailable'}, 503)

    def get(self):
        if self.path == '/api/deployment':
            return self.reply(self.server.deployment)
        if self.path == '/api/verification-jobs':
            return self.reply(self.server.verification.snapshot())
        if self.path == '/api/evidence':
            return self.reply(self.server.evidence.snapshot())
        if self.path == '/api/timeline':
            from app.timeline import timeline
            try:return self.reply(timeline(WEB.parent/'evidence',self.server.evidence.snapshot()))
            except ValueError as exc:raise EvidenceError('Timeline evidence is unreadable') from exc
        if self.path == '/api/rejection-demo':
            return self.reply(load_trust(WEB.parent/'evidence/rejection-demo.json'))
        if self.path == '/api/trust':
            return self.reply(load_trust(self.server.trust_path))
        if self.path == '/health':
            return self.reply({'status': 'ok'})
        if self.path == '/api/state':
            state = self.server.controller.snapshot()
            if self.server.demo_enabled:
                state['release_token'] = self.server.release_token
            return self.reply(state)
        match = re.fullmatch(r'/api/incidents/([0-9]+)', self.path)
        if match:
            incident = self.server.controller.incident(int(match.group(1)))
            return self.reply(incident if incident else {'error': 'Incident not found'}, 200 if incident else 404)
        if self.path in ('/app.js', '/challenge.js', '/style.css'):
            body = (WEB / self.path[1:]).read_bytes()
            self.send_response(200)
            self.response_headers('application/javascript' if self.path.endswith('.js') else 'text/css')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == '/':
            body = (WEB / 'index.html').read_bytes()
            self.send_response(200)
            self.response_headers('text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.reply({'error': 'Not found'}, 404)

    def local_host(self):
        return urlsplit('http://' + self.headers.get('Host', '')).hostname in ('127.0.0.1', 'localhost', '::1')

    def do_POST(self):
        try:
            if self.server.demo_enabled and not self.local_host():
                return self.reply({'error': 'Untrusted local Host'}, 403)
            if self.headers.get_content_type() != 'application/json':
                return self.reply({'error': 'Expected application/json'}, 415)
            origin = self.headers.get('Origin')
            host = self.headers.get('Host', '')
            if self.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and (urlsplit(origin).scheme not in ('http', 'https') or urlsplit(origin).netloc != host)):
                return self.reply({'error': 'Cross-origin request denied'}, 403)
            if self.path in ('/api/releases', '/api/reviews', '/api/verification-jobs'):
                if not self.server.demo_enabled:
                    return self.reply({'error': 'Demo releases are disabled'}, 403)
                if not hmac.compare_digest(self.headers.get('X-Release-Token', ''), self.server.release_token):
                    return self.reply({'error': 'Release request token required'}, 403)
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                return self.reply({'error': 'One Content-Length is required'}, 400)
            length = int(self.headers['Content-Length'])
            if length < 0:
                return self.reply({'error': 'Invalid Content-Length'}, 400)
            if length > 8192:
                return self.reply({'error': 'Request too large'}, 413)
            body = self.rfile.read(length)
            if len(body) != length:
                return self.reply({'error': 'Incomplete request body'}, 400)
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError('Expected object')
            if self.path == '/api/verification-jobs':
                snapshot=self.server.evidence.snapshot()
                iid=(snapshot.get('repair') or {}).get('iid',1)
                return self.reply(self.server.verification.start(iid), 202)
            controller = self.server.controller
            if self.path == '/api/reviews':
                try:
                    with self.server.verification.lock:
                        if data.get('decision') == 'approved' and self.server.verification.current['status'] in ('running', 'failed'):
                            raise EvidenceError('Complete a successful verification before approving')
                        receipt = self.server.evidence.record_review(data.get('fingerprint'), data.get('decision'))
                    return self.reply(receipt)
                except EvidenceError as exc:
                    return self.reply({'error': str(exc)}, 409)
            if self.path == '/api/refund':
                from app.refund import refund_cents
                keys=('paid_cents','days_used','days_total')
                values={key:data[key] for key in keys}
                if any(type(value) is not int for value in values.values()):
                    raise ValueError('Expected integers')
                if not (0<=values['paid_cents']<=10000000 and
                        1<=values['days_total']<=366 and
                        0<=values['days_used']<=values['days_total']):
                    raise ValueError('Out of range')
                return self.reply({'refund_cents':refund_cents(**values)})
            if self.path == '/api/checkout':
                keys = ('subtotal_cents', 'discount_percent', 'tax_percent')
                values = {key: data[key] for key in keys}
                if any(type(v) is not int for v in values.values()):
                    raise ValueError('Expected integers')
                if not 0 <= values['subtotal_cents'] <= 10000000 or any(not 0 <= values[key] <= 100 for key in keys[1:]):
                    raise ValueError('Out of range')
                with controller.lock:
                    controller.refresh()
                    return self.reply({'charged_cents': controller.calculate(**values), 'revision': controller.active})
            if self.path == '/api/releases':
                return self.reply(controller.release(data.get('event_id', str(uuid4())), data.get('scenario', 'broken')))
            self.reply({'error': 'Not found'}, 404)
        except EventConflict:
            self.reply({'error': 'Event ID conflicts with prior request'}, 409)
        except TimeoutError:
            self.reply({'error': 'Request timed out'}, 408)
        except (sqlite3.Error, OSError, StateError, EvidenceError):
            self.reply({'error': 'Service storage unavailable'}, 503)
        except (ValueError, KeyError, TypeError, UnicodeError):
            self.reply({'error': 'Invalid request payload'}, 400)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, controller, demo_enabled=False, evidence=None):
        on_cloud = os.getenv('RECOVERY_MODE') == 'production' and bool(os.getenv('K_SERVICE'))
        self.deployment = {'platform': 'cloud_run' if on_cloud else 'local',
                           'revision': os.getenv('K_REVISION') if on_cloud else None,
                           'demo_enabled': demo_enabled}
        self.verification = VerificationJob()
        self.evidence = evidence or Evidence()
        self.trust_path = WEB.parent / 'evidence/trust-report.json'
        self.controller = controller
        self.demo_enabled = demo_enabled
        self.release_token = secrets.token_urlsafe(32)
        self.slots = BoundedSemaphore(32)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def create_server(address, state_path=None, demo_enabled=False, evidence_path=None, review_db=None, evidence_fallback=None):
    return Server(address, Controller(state_path), demo_enabled, Evidence(evidence_path, review_db, evidence_fallback))


if __name__ == '__main__':
    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '8080'))
    state_path = os.getenv('STATE_DB', str(ROOT / 'artifacts/state.sqlite3'))
    demo = os.getenv('ALLOW_DEMO_RELEASES', '0') == '1'
    if os.getenv('RECOVERY_MODE') == 'production' and demo:
        raise RuntimeError('Demo releases cannot be enabled in the production image')
    evidence_path = Path(os.getenv('EVIDENCE_PATH', str(ROOT / 'artifacts/evidence.json')))
    production = os.getenv('RECOVERY_MODE') == 'production'
    server = create_server((host, port), None if production else state_path, demo, evidence_path, None if production else ROOT / 'artifacts/reviews.sqlite3', ROOT / 'evidence/published-repair.json')
    print(f'Release recovery local milestone: http://{host}:{port}', flush=True)
    server.serve_forever()
