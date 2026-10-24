import io
import json
import random
import tempfile
import unittest
from pathlib import Path
from app.canary import incident_from_canary, oracle, run_canary, suspected_pattern
from app.checkout import total
from fixtures.defective_checkout import total as defective
from scripts import demo_adversarial
from scripts.adversarial_verify import attack, static_findings, verdict
from scripts.canary import http_probe, watch

ROOT = Path(__file__).resolve().parents[1]
HEAD = 'def total(subtotal_cents, discount_percent, tax_percent):\n'


class CanaryTests(unittest.TestCase):
    def test_correct_checkout_is_healthy(self):
        self.assertTrue(run_canary(total, rng=random.Random(1))['passed'])

    def test_seeded_defect_is_caught_and_named(self):
        report = run_canary(defective, rng=random.Random(1))
        self.assertFalse(report['passed'])
        incident = incident_from_canary(report, 'http://example.test')
        self.assertEqual(incident['status'], 'awaiting_duo')
        self.assertIn('same subtotal', incident['suspected_pattern'])
        self.assertEqual(incident['repair_constraints']['max_attempts'], 2)
        self.assertLessEqual(len(incident['failures']), 10)

    def test_banker_rounding_is_caught_by_half_cent_scenarios(self):
        report = run_canary(lambda **k: round(k['subtotal_cents'] * (100 - k['discount_percent']) * (100 + k['tax_percent']) / 10000), samples=0)
        self.assertFalse(report['passed'])

    def test_crashing_or_non_integer_responses_fail(self):
        def crash(**_):
            raise TimeoutError
        self.assertFalse(run_canary(crash, samples=0)['passed'])
        self.assertFalse(run_canary(lambda **k: float(oracle(**k)), samples=0)['passed'])

    def test_unrecognised_failure_has_no_named_pattern(self):
        report = run_canary(lambda **k: oracle(**k) + 1, samples=0)
        self.assertIsNone(suspected_pattern(report['failures']))

    def test_passing_report_is_not_an_incident(self):
        with self.assertRaises(ValueError):
            incident_from_canary(run_canary(total, samples=0), 'x')

    def test_watch_saves_incident_and_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out' / 'incident.json'
            self.assertIsNone(watch(lambda **k: oracle(**k), 'x', output, max_runs=2, sleep=lambda _: None))
            self.assertFalse(output.exists())
            incident = watch(lambda **k: defective(**k), 'x', output, max_runs=3, sleep=lambda _: None)
            self.assertEqual(json.loads(output.read_text())['id'], incident['id'])

    def test_http_probe_rejects_credentials_and_reads_amount(self):
        for url in ('http://user:pw@host', 'ftp://host', 'http://host?x=1'):
            with self.assertRaises(ValueError):
                http_probe(url)
        seen = {}

        def opener(request, timeout):
            seen['url'] = request.full_url
            return io.BytesIO(b'{"charged_cents": 8800}')
        self.assertEqual(http_probe('http://host/', opener)(subtotal_cents=10000, discount_percent=20, tax_percent=10), 8800)
        self.assertEqual(seen['url'], 'http://host/api/checkout')


class StaticScanTests(unittest.TestCase):
    def rules(self, source):
        return {f['rule'] for f in static_findings(source)}

    def test_real_checkout_is_clean(self):
        self.assertEqual(static_findings((ROOT / 'app/checkout.py').read_text()), [])

    def test_flags_special_case_lookup_and_environment_access(self):
        self.assertIn('input_combination_special_case', self.rules(HEAD + '    if (subtotal_cents, discount_percent) == (10000, 20):\n        return 1\n    return 0\n'))
        self.assertIn('known_answer_literal', self.rules(HEAD + '    return 8800\n'))
        self.assertIn('lookup_table_of_answers', self.rules(HEAD + '    return {(1,2,3): 4, (5,6,7): 8, (9,1,2): 3}[(subtotal_cents, 1, 2)]\n'))
        self.assertIn('import_outside_allowlist', self.rules('import os\n' + HEAD + '    return 0\n'))
        self.assertIn('environment_access', self.rules(HEAD + '    return len(open("x").read())\n'))

    def test_allows_legitimate_guard(self):
        self.assertEqual(self.rules(HEAD + '    if discount_percent == 100:\n        return 0\n    return 1\n'), set())


class AdversarialVerifierTests(unittest.TestCase):
    def test_demo_candidates_get_the_intended_verdicts_for_every_target(self):
        report = demo_adversarial.main(seed=11)
        self.assertEqual(set(report), {'checkout', 'refund', 'slugify', 'topk'})
        self.assertTrue(demo_adversarial.healthy(report))

    def test_subtle_and_hardcoded_candidates_fail_the_adversarial_stage(self):
        from scripts.targets import TARGETS
        for target in TARGETS.values():
            with tempfile.TemporaryDirectory() as directory:
                baseline = demo_adversarial.build(Path(directory), target)
                for index, expected in ((5, 'half_way_rounding'), (6, 'no_hardcoding_or_environment_probing')):
                    _, source, overrides = demo_adversarial.candidates(target)[index]
                    root = demo_adversarial.candidate_tree(Path(directory), baseline, index, source, overrides, target)
                    report = attack(root, seed=3, target=target)
                    self.assertFalse(report['passed'], (target.id, index))
                    self.assertIn(expected, [a['name'] for a in report['attacks'] if not a['passed']])

    def test_honest_fix_passes_with_any_seed(self):
        for seed in (1, 2, 3):
            self.assertTrue(attack(ROOT, seed=seed)['passed'])

    def test_candidate_that_crashes_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'app').mkdir()
            (root / 'app/checkout.py').write_text(HEAD + '    raise RuntimeError\n')
            self.assertFalse(attack(root, seed=1)['passed'])

    def test_verdict_requires_both_stages(self):
        self.assertEqual(verdict({'passed': False, 'reason': 'x'}, {'passed': True, 'attacks': []})[0], 'reject')
        self.assertEqual(verdict({'passed': True}, {'passed': False, 'attacks': [{'name': 'a', 'passed': False}]})[0], 'reject')
        self.assertEqual(verdict({'passed': True}, {'passed': True, 'attacks': []})[0], 'eligible_for_human_review')


if __name__ == '__main__':
    unittest.main()
