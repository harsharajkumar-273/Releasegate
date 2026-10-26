import unittest
from scripts.check_live_canary import check, ORIGIN
from scripts.repair_targets import for_branch
from scripts.targets import CHECKOUT, REFUND


class SubmissionChecks(unittest.TestCase):
    def test_live_probe_covers_both_domains_and_fails_closed(self):
        visited = []
        def probes(origin, path, result_key):
            visited.append((origin,path,result_key))
            target = REFUND if path == '/api/refund' else CHECKOUT
            return lambda **row: target.oracle(tuple(row[key] for key in target.params))
        report = check(probes)
        self.assertTrue(report['passed'])
        self.assertEqual(len(visited),2)
        self.assertTrue(all(row[0] == ORIGIN for row in visited))
        self.assertFalse(check(lambda *a, **k: lambda **row: None)['passed'])
        self.assertTrue(all(row['checks'] >= 20 for row in report['targets']))

    def test_slug_target_is_narrow_and_uses_trusted_policy(self):
        target = for_branch('incident/slug-truncation')
        self.assertEqual(target.file, 'examples/slugify.py')
        self.assertEqual(target.oracle(('Hello World',6)), 'hello')
        with self.assertRaises(ValueError):
            for_branch('incident/slug-truncation-untrusted')
