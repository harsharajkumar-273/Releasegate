import hashlib
import hmac
from http.client import HTTPConnection
import io
import json
import os
from contextlib import redirect_stderr
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.parse import urlencode
import unittest
from unittest.mock import patch
from scripts.resource_limits import limited
from service import policy as policy_module
from service.api import Server
from service.configure_check import configure
from service.github import GitHub, status_context
from service.store import Store, Conflict
from service.worker import InfrastructureError, verify
from tests.test_service_store import BASE, HEAD, NEXT, CONFIG
from tests.test_service_worker import Provider

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'a' * 40
SECRET = 's' * 40


class PolicyOptionTests(unittest.TestCase):
    def load(self, **extra):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'policy.json'
            path.write_text(json.dumps({'projects': [{**CONFIG, 'id': 'test', **extra}]}))
            return policy_module.load(path)['test']

    def test_valid_limits_are_accepted_and_change_the_policy_fingerprint(self):
        plain = self.load()['policy']
        limited_policy = self.load(allowed_authors=['Alice', 'bob-1'], max_queued=5)['policy']
        self.assertNotEqual(plain, limited_policy)

    def test_invalid_limits_are_rejected(self):
        for extra in ({'allowed_authors': []}, {'allowed_authors': 'alice'}, {'allowed_authors': ['bad name']},
                      {'allowed_authors': ['Alice', 'alice']}, {'allowed_authors': ['-lead']},
                      {'max_queued': 0}, {'max_queued': 1001}, {'max_queued': True}, {'max_queued': '5'}):
            with self.assertRaises(ValueError, msg=extra):
                self.load(**extra)

    def test_only_verdict_deciding_files_bind_the_policy(self):
        sources = policy_module.verifier_sources()
        for name in ('service/api.py', 'service/client.py', 'service/credentials.py', 'scripts/canary.py',
                     'scripts/build_trust_report.py', 'service/investigate.py', 'service/demo.py'):
            self.assertNotIn(name, sources, name)
        for name in policy_module.VERIFIER_FILES:
            self.assertIn(name, sources)

    def test_editing_a_verdict_file_changes_the_fingerprint_and_an_unrelated_file_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory)
            for name in (*policy_module.VERIFIER_FILES, 'service/api.py'):
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, copy / name)
            shutil.copytree(ROOT / 'targets', copy / 'targets')
            before = policy_module.verifier_sources(copy)
            (copy / 'service/api.py').write_text('# unrelated change\n')
            self.assertEqual(policy_module.verifier_sources(copy), before)
            (copy / 'service/worker.py').write_text((copy / 'service/worker.py').read_text() + '\n# changed\n')
            self.assertNotEqual(policy_module.verifier_sources(copy), before)


class QueueCapTests(unittest.TestCase):
    def test_project_queue_cap_applies_to_new_jobs_only_and_is_per_project(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'state.db')
            store.register('small', {**CONFIG, 'max_queued': 2}, 'p1')
            store.register('other', {**CONFIG, 'base_ref': 'other'}, 'p2')
            first = store.submit('small', 1, HEAD, BASE, 'd1', b'x')[0]
            store.submit('small', 2, HEAD, BASE, 'd2', b'x')
            with self.assertRaises(Conflict):
                store.submit('small', 3, HEAD, BASE, 'd3', b'x')
            self.assertEqual(store.submit('small', 1, HEAD, BASE, 'd1', b'x'), (first, True))
            store.submit('other', 1, HEAD, BASE, 'd4', b'x')
            claimed = store.claim()
            store.finish(claimed['id'], claimed['token'], 'rejected', {'head_sha': claimed['head'], 'base_sha': BASE,
                                                                          'policy': claimed['policy'], 'validation': {'passed': False}})
            store.submit('small', 3, HEAD, BASE, 'd5', b'x')

    def test_default_cap_is_enforced_without_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'state.db')
            store.register('project', CONFIG, 'p1')
            for number in range(1, 26):
                store.submit('project', number, HEAD, BASE, f'd{number}', b'x')
            with self.assertRaises(Conflict):
                store.submit('project', 26, HEAD, BASE, 'd26', b'x')


class WebhookHardeningTests(unittest.TestCase):
    config = {**CONFIG, 'allowed_authors': ['Alice']}

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / 'service.db')
        self.store.register('project', self.config, 'policy1')
        self.provider = Provider()
        self.server = Server(('127.0.0.1', 0), self.store, {'project': {'config': self.config, 'policy': 'policy1'}},
                             self.provider, TOKEN, SECRET)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join()))

    def call(self, method, path, body=None, headers=None):
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def event(self, author='Alice', action='synchronize', form=False, signature=True, delivery='e1', extra_field=False):
        event = {'action': action, 'number': 1, 'repository': {'full_name': 'owner/repo'},
                 'pull_request': {'base': {'ref': 'incident/test'}, 'head': {'sha': HEAD}, 'user': {'login': author}}}
        if form:
            fields = {'payload': json.dumps(event)}
            if extra_field:
                fields['extra'] = 'x'
            raw, content_type = urlencode(fields).encode(), 'application/x-www-form-urlencoded'
        else:
            raw, content_type = json.dumps(event).encode(), 'application/json'
        digest = hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        return self.call('POST', '/v1/webhooks/github', raw, {
            'Content-Type': content_type, 'X-GitHub-Delivery': delivery, 'X-GitHub-Event': 'pull_request',
            'X-Hub-Signature-256': ('sha256=' + digest) if signature else 'sha256=bad'})

    def test_allowed_author_is_queued_case_insensitively_and_others_are_ignored(self):
        status, first = self.event(author='alice')
        self.assertEqual(status, 202)
        self.assertIn('job_id', first)
        status, body = self.event(author='mallory', delivery='e2')
        self.assertEqual((status, body), (202, {'ignored': True, 'reason': 'author_not_allowed'}))
        self.assertEqual(self.store.claim()['id'], first['job_id'])

    def test_ignored_author_creates_no_job(self):
        self.event(author='mallory')
        with self.assertRaises(KeyError):
            self.store.get('0' * 32)
        self.assertIsNone(self.store.claim())

    def test_close_events_from_unlisted_authors_still_clear_state(self):
        self.assertEqual(self.event(author='mallory', action='closed')[0], 202)

    def test_form_encoded_webhooks_work_with_a_valid_signature_only(self):
        self.assertEqual(self.event(form=True)[0], 202)
        self.assertEqual(self.event(form=True, signature=False, delivery='e2')[0], 401)
        self.assertEqual(self.event(form=True, extra_field=True, delivery='e3')[0], 400)

    def test_unsupported_content_type_is_still_rejected(self):
        raw = b'{}'
        digest = hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        status, _ = self.call('POST', '/v1/webhooks/github', raw, {'Content-Type': 'text/plain',
                              'X-Hub-Signature-256': 'sha256=' + digest, 'X-GitHub-Event': 'pull_request'})
        self.assertEqual(status, 400)

    def test_unhandled_errors_carry_a_correlation_id_without_leaking_details(self):
        self.provider.available = False
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status, body = self.call('GET', '/v1/projects/project/pulls/1/decision', headers={'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(status, 503)
        self.assertRegex(body['error_id'], '^[0-9a-f]{12}$')
        line = json.loads(stderr.getvalue().strip().splitlines()[-1])
        self.assertEqual(line['error_id'], body['error_id'])
        self.assertEqual(set(line) - {'provider_status', 'category'}, {'event', 'error_id', 'type'})
        self.assertNotIn(TOKEN, stderr.getvalue())

    def test_policies_endpoint_is_owner_only_and_names_the_required_check(self):
        self.assertEqual(self.call('GET', '/v1/policies')[0], 401)
        status, body = self.call('GET', '/v1/policies', headers={'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(status, 200)
        self.assertEqual(body['project']['required_context'], status_context('policy1'))


class GitHubTokenTests(unittest.TestCase):
    def test_no_token_fails_closed_without_calling_the_cli(self):
        with patch.dict(os.environ, {}, clear=True), patch('service.github.subprocess.check_output') as cli:
            with self.assertRaisesRegex(ValueError, 'RECOVERY_GITHUB_TOKEN'):
                GitHub()
            cli.assert_not_called()

    def test_cli_token_requires_an_explicit_development_opt_in(self):
        with patch.dict(os.environ, {'RECOVERY_ALLOW_GH_CLI': '1'}, clear=True), \
                patch('service.github.subprocess.check_output', return_value='cli-token\n') as cli:
            self.assertEqual(GitHub().token, 'cli-token')
            cli.assert_called_once()

    def test_environment_token_never_touches_the_cli(self):
        with patch.dict(os.environ, {'RECOVERY_GITHUB_TOKEN': 'scoped'}, clear=True), \
                patch('service.github.subprocess.check_output') as cli:
            self.assertEqual(GitHub().token, 'scoped')
            cli.assert_not_called()


class FetchEnvironmentTests(unittest.TestCase):
    def fetch_environment(self, environment):
        seen = []

        def command(args, cwd, env=None):
            seen.append((args, env))
            if len(seen) == 2:
                raise InfrastructureError('stop after fetch')
            return b''
        job = {'head': HEAD, 'base': BASE, 'policy': 'p', 'number': 1}
        with patch.dict(os.environ, environment, clear=True), patch('service.worker.command', command):
            with self.assertRaises(InfrastructureError):
                verify(job, {'target': 'checkout', 'repository': 'owner/repo'})
        return seen[1]

    def test_fetch_gets_only_the_scoped_token_not_service_secrets(self):
        args, env = self.fetch_environment({'PATH': '/usr/bin', 'HOME': '/h', 'RECOVERY_GITHUB_TOKEN': 'scoped',
                                            'RECOVERY_API_TOKEN': TOKEN, 'RECOVERY_WEBHOOK_SECRET': SECRET})
        self.assertEqual(env, {'PATH': '/usr/bin', 'HOME': '/h', 'GIT_TERMINAL_PROMPT': '0', 'GH_TOKEN': 'scoped'})
        self.assertIn('credential.helper=!gh auth git-credential', args)

    def test_without_a_token_no_credential_helper_is_configured(self):
        args, env = self.fetch_environment({'PATH': '/usr/bin', 'HOME': '/h'})
        self.assertNotIn('GH_TOKEN', env)
        self.assertFalse([a for a in args if 'gh auth' in a])


class RetireOldCheckTests(unittest.TestCase):
    def run_configure(self, retire):
        policy = 'd' * 64
        old = 'recovery/verify/0000000000000000'
        calls = []

        class Provider:
            def request(self, repo, path, data=None, method=None):
                calls.append((path, data, method))
                if path.endswith('/required_status_checks') and method is None:
                    return {'strict': True, 'contexts': ['existing-check', status_context(policy)]}
                if path.endswith('/protection'):
                    return {'required_status_checks': {'checks': [{'context': 'existing-check', 'app_id': -1},
                                                                  {'context': old, 'app_id': -1}]}}
                if '/protection/' in path:
                    return {}
                return {'commit': {'sha': BASE}}
        result = configure({'config': CONFIG, 'policy': policy}, Provider(), True, retire)
        patch_call = [c for c in calls if c[2] == 'PATCH'][0]
        return result, [x['context'] for x in patch_call[1]['checks']], old, status_context(policy)

    def test_retire_old_drops_only_superseded_recovery_contexts(self):
        result, contexts, old, current = self.run_configure(True)
        self.assertEqual(result['retired_contexts'], [old])
        self.assertEqual(sorted(contexts), sorted(['existing-check', current]))

    def test_without_the_flag_old_contexts_are_kept(self):
        result, contexts, old, current = self.run_configure(False)
        self.assertEqual(result['retired_contexts'], [])
        self.assertIn(old, contexts)


class ResourceLimitTests(unittest.TestCase):
    def test_tool_runs_normally_under_limits(self):
        result = subprocess.run(limited([sys.executable, '-c', 'print("ok")']), capture_output=True, text=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, 'ok'))

    def test_file_size_limit_stops_a_tool_that_writes_too_much(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'big'
            code = f'open({str(target)!r}, "wb").write(b"x" * 5_000_000)'
            result = subprocess.run(limited([sys.executable, '-c', code], fsize=1_000_000), capture_output=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertLessEqual(target.stat().st_size, 1_000_000)

    def test_cpu_limit_stops_a_runaway_tool(self):
        result = subprocess.run(limited([sys.executable, '-c', 'while True: pass'], cpu=1), capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_commands_are_refused(self):
        for bad in ([], 'ls', ['ls', 5]):
            with self.assertRaises(ValueError):
                limited(bad)


if __name__ == '__main__':
    unittest.main()
