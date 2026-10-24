import importlib
import json
import random
import re
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from app.canary import run_canary
from app.server import create_server, load_trust
from scripts import demo_adversarial
from scripts.adversarial_verify import attack
from scripts.targets import TARGETS, all_targets, get
from scripts.validate_repair import validate

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ('scripts/validate_repair.py', 'scripts/adversarial_verify.py', 'scripts/demo_adversarial.py', 'scripts/dynamic_target.py',
          'scripts/trust.py', 'scripts/build_trust_report.py', 'scripts/canary.py', 'app/canary.py')


def honest(target):
    return getattr(importlib.import_module(target.module), target.function)


def defective(target):
    return getattr(importlib.import_module('fixtures.defective_' + target.id), target.function)


class TargetSpecTests(unittest.TestCase):
    def test_honest_code_satisfies_every_spec_and_defect_violates_the_incident(self):
        rng = random.Random(4)
        for target in TARGETS.values():
            fn, bad = honest(target), defective(target)
            for inputs, expected in target.contract_cases:
                self.assertEqual(fn(*inputs), expected, target.id)
            self.assertEqual(fn(*target.incident[0]), target.incident[1])
            self.assertNotEqual(bad(*target.incident[0]), target.incident[1])
            for inputs in target.boundaries() + [target.sample(rng) for _ in range(500)]:
                self.assertEqual(fn(*inputs), target.oracle(inputs), (target.id, inputs))
                low, high = target.bounds(inputs)
                self.assertTrue(fn(*inputs) >= low and (high is None or fn(*inputs) <= high))

    def test_half_way_cases_really_are_half_way_and_split_float_rounding(self):
        for target in TARGETS.values():
            cases = target.half_cases()
            self.assertGreaterEqual(len(cases), 10, target.id)
            self.assertTrue(all(target.exact(c).denominator == 2 for c in cases))
            namespace = {}
            exec(target.plausible_source, namespace)
            wrong = namespace[target.function]
            self.assertTrue(any(wrong(*c) != target.oracle(c) for c in cases), target.id)

    def test_engine_contains_no_target_specific_constants(self):
        """The engine reads everything from specs: no incident answers, file paths or function names."""
        for name in ENGINE:
            source = (ROOT / name).read_text()
            for target in all_targets().values():
                for literal in target.known_literals:
                    if isinstance(literal, int):
                        self.assertIsNone(re.search(rf'\b{literal}\b', source), (name, literal))
                    else:
                        self.assertNotIn(repr(literal), source, (name, literal))
                self.assertNotIn(target.file, source, name)
                self.assertIsNone(re.search(rf'\b{target.function}\b', source), (name, target.function))

    def test_unknown_target_is_rejected(self):
        with self.assertRaises(ValueError):
            get('nope')


class SecondTargetTests(unittest.TestCase):
    """The same gate, verifier and canary protect a different function with a different bug."""

    def setUp(self):
        self.target = get('refund')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.baseline = demo_adversarial.build(self.work, self.target)

    def tree(self, index):
        _, source, overrides = demo_adversarial.candidates(self.target)[index]
        return demo_adversarial.candidate_tree(self.work, self.baseline, index, source, overrides, self.target)

    def test_honest_refund_fix_passes_gate_and_adversarial_stage(self):
        root = self.tree(0)
        self.assertTrue(validate(self.baseline, root, target=self.target)['passed'])
        self.assertTrue(attack(root, seed=5, target=self.target)['passed'])

    def test_gate_for_one_target_rejects_changes_to_another_targets_file(self):
        root = self.tree(0)
        (root / 'app/checkout.py').write_text('def total(a, b, c):\n    return 0\n')
        result = validate(self.baseline, root, target=self.target)
        self.assertFalse(result['passed'])
        self.assertIn('app/checkout.py', result['forbidden_changes'])

    def test_refund_incident_assertion_is_required(self):
        root = self.tree(0)
        (root / 'tests/regressions/test_incident.py').write_text(
            'import unittest\nfrom app.refund import refund_cents\nclass T(unittest.TestCase):\n'
            '    def test_other(self): self.assertEqual(refund_cents(10000, 0, 30), 10000)\n')
        shutil_baseline = validate(self.baseline, root, target=self.target)
        self.assertFalse(shutil_baseline['passed'])

    def test_canary_catches_the_truncation_bug_and_clears_correct_code(self):
        self.assertTrue(run_canary(honest(self.target), spec=self.target, rng=random.Random(2))['passed'])
        report = run_canary(defective(self.target), spec=self.target, rng=random.Random(2))
        self.assertFalse(report['passed'])
        self.assertTrue(all('paid_cents' in row for row in report['failures']))

    def test_subtle_rounding_fix_is_always_broken_by_the_adversarial_stage(self):
        root = self.tree(5)
        for seed in range(5):
            self.assertFalse(attack(root, seed=seed, target=self.target)['passed'])


class TrustEndpointTests(unittest.TestCase):
    def test_trust_report_is_served_and_has_both_targets(self):
        server = create_server(('127.0.0.1', 0))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        c = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
        c.request('GET', '/api/trust')
        response = c.getresponse()
        data = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertTrue(data['available'])
        self.assertEqual(set(data['targets']), {'checkout', 'refund', 'slugify', 'topk'})
        for entry in data['targets'].values():
            self.assertEqual(entry['subtle_fix']['adversarial_let_through'], 0)
            self.assertEqual(len([r for r in entry['candidates'] if r['decision'] == 'eligible_for_human_review']), 1)

    def test_missing_or_malformed_report_is_reported_safely(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'trust.json'
            self.assertFalse(load_trust(path)['available'])
            path.write_text('not json')
            with self.assertRaises(Exception):
                load_trust(path)


if __name__ == '__main__':
    unittest.main()
