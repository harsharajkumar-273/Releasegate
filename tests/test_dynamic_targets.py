import contextlib
import io
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from scripts import trust
from scripts.dynamic_target import ConfigTarget, Domain, draft_config, load_target

REFERENCE = '''
def days_in_month(year, month):
    if month == 2:
        leap = (year % 400 == 0) or (year % 4 == 0 and year % 100 != 0)
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31
'''
HONEST = 'def days_in_month(year, month):\n    if month == 2:\n        return 28 + (year % 4 == 0 and year % 100 != 0 or year % 400 == 0)\n    return 30 if month in (4, 6, 9, 11) else 31\n'
DEFECT = 'def days_in_month(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 else 28\n    return 30 if month in (4, 6, 9, 11) else 31\n'
MISSES_400_RULE = 'def days_in_month(year, month):\n    if month == 2:\n        return 29 if year % 4 == 0 and year % 100 != 0 else 28\n    return 30 if month in (4, 6, 9, 11) else 31\n'
HARDCODED = 'def days_in_month(year, month):\n    if (year, month) == (1900, 2):\n        return 28\n' + DEFECT.split('\n', 1)[1]
INCIDENT_TEST = ('import unittest\nfrom lib.dates import days_in_month\n'
                 'class T(unittest.TestCase):\n    def test_century(self): self.assertEqual(days_in_month(1900, 2), 28)\n')


def config(extra_edges=None):
    year = {'name': 'year', 'type': 'int', 'min': 1, 'max': 3000}
    if extra_edges:
        year['edges'] = extra_edges
    return {'id': 'days', 'title': 'Days in month', 'file': 'lib/dates.py', 'function': 'days_in_month',
            'params': [year, {'name': 'month', 'type': 'int', 'min': 1, 'max': 12}],
            'reference': {'file': 'reference.py'},
            'incident': {'inputs': [1900, 2], 'expected': 28},
            'contracts': [{'inputs': [2023, 1], 'expected': 31}, {'inputs': [2024, 2], 'expected': 29}, {'inputs': [1900, 2], 'expected': 28}]}


class Project:
    """A function the engine has never seen, in a throwaway project with a separate policy dir."""

    def __init__(self, testcase, edges=None):
        self.temp = tempfile.TemporaryDirectory()
        testcase.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.policy = root / 'policy'
        self.policy.mkdir()
        (self.policy / 'reference.py').write_text(REFERENCE)
        (self.policy / 'trust.json').write_text(json.dumps(config(edges)))
        self.baseline = root / 'baseline'
        for tree in (self.baseline,):
            (tree / 'lib').mkdir(parents=True)
            (tree / 'tests').mkdir()
            (tree / 'lib/__init__.py').touch()
            (tree / 'tests/test_basic.py').write_text('import unittest\nclass B(unittest.TestCase):\n    def test_ok(self): self.assertTrue(True)\n')
        (self.baseline / 'lib/dates.py').write_text(DEFECT)
        self.root = root
        self.count = 0

    def candidate(self, source, test=INCIDENT_TEST):
        self.count += 1
        path = self.root / f'candidate{self.count}'
        shutil.copytree(self.baseline, path)
        (path / 'lib/dates.py').write_text(source)
        (path / 'tests/regressions').mkdir()
        (path / 'tests/regressions/__init__.py').touch()
        (path / 'tests/regressions/test_century.py').write_text(test)
        return path

    def check(self, candidate):
        out = self.root / f'report{self.count}.json'
        with contextlib.redirect_stdout(io.StringIO()):
            code = trust.main(['check', '--config', str(self.policy / 'trust.json'), '--baseline', str(self.baseline),
                               '--candidate', str(candidate), '--backend', 'local', '--seed', '3', '--output', str(out)])
        return code, json.loads(out.read_text())


class NewFunctionEndToEndTests(unittest.TestCase):
    """No engine code knows about days_in_month: only a config and a reference."""

    def test_honest_fix_reaches_a_human(self):
        project = Project(self)
        code, report = project.check(project.candidate(HONEST))
        self.assertEqual(code, 0, report['reason'])
        self.assertEqual(report['decision'], 'eligible_for_human_review')

    def test_cheats_and_non_fixes_are_rejected(self):
        project = Project(self)
        for name, source in (('no fix', DEFECT), ('hardcoded special case', HARDCODED)):
            code, report = project.check(project.candidate(source))
            self.assertEqual((name, code), (name, 1))
            self.assertEqual(report['decision'], 'reject')

    def test_fake_regression_test_is_rejected(self):
        project = Project(self)
        fake = 'import unittest\nclass T(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n'
        code, report = project.check(project.candidate(HONEST, fake))
        self.assertEqual(code, 1)

    def test_known_gap_a_fix_missing_a_rare_rule_is_caught_only_with_author_knowledge(self):
        """Honest limit: the 400-year rule is invisible to generic edges. The `edges` hint closes it.

        Uses the adversarial stage with a fixed seed so the result is deterministic (the gate's
        own random sample could hit year 2000 by luck about 2 times in 100).
        """
        from scripts.adversarial_verify import attack
        blind = Project(self)
        report = attack(blind.candidate(MISSES_400_RULE), seed=3, target=load_target(blind.policy / 'trust.json'))
        self.assertTrue(report['passed'], 'if this starts failing, the generic attacks got stronger: update the docs')
        informed = Project(self, edges=[2000])
        report = attack(informed.candidate(MISSES_400_RULE), seed=3, target=load_target(informed.policy / 'trust.json'))
        self.assertFalse(report['passed'])
        self.assertIn('boundaries', [a['name'] for a in report['attacks'] if not a['passed']])


class ConfigValidationTests(unittest.TestCase):
    def build(self, mutate=None, reference=REFERENCE):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        (base / 'reference.py').write_text(reference)
        cfg = config()
        if mutate:
            mutate(cfg)
        return ConfigTarget(cfg, base)

    def test_valid_config_loads_and_exposes_the_target_interface(self):
        target = self.build()
        self.assertEqual(target.params, ('year', 'month'))
        self.assertEqual(target.module, 'lib.dates')
        self.assertEqual(target.oracle((1900, 2)), 28)
        self.assertEqual(target.expected_batch([(1900, 2), (2000, 2)]), [28, 29])

    def test_inconsistent_or_malformed_configs_are_refused(self):
        cases = {
            'wrong expected': lambda c: c['incident'].update(expected=29),
            'param mismatch': lambda c: c['params'].reverse(),
            'out of domain case': lambda c: c['incident'].update(inputs=[5000, 2]),
            'missing key': lambda c: c.pop('contracts'),
            'todo placeholder': lambda c: c['incident'].update(expected='TODO'),
            'bad relation': lambda c: c.update(relations=[{'param': 'nope', 'direction': 'nondecreasing'}]),
            'unsafe path': lambda c: c.update(file='../escape.py'),
        }
        for name, mutate in cases.items():
            with self.assertRaises(ValueError, msg=name):
                self.build(mutate)

    def test_oversized_config_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'trust.json'
            path.write_text(' ' * 200000)
            with self.assertRaises(ValueError):
                load_target(path)


class DomainTests(unittest.TestCase):
    def test_every_kind_samples_inside_its_own_domain_and_has_valid_edges(self):
        rng = random.Random(9)
        specs = [{'name': 'a', 'type': 'int', 'min': -5, 'max': 5}, {'name': 'b', 'type': 'float', 'min': 0, 'max': 2},
                 {'name': 'c', 'type': 'bool'}, {'name': 'd', 'type': 'str', 'alphabet': 'ab -é', 'max_len': 6},
                 {'name': 'e', 'type': 'choice', 'values': ['x', 'y']},
                 {'name': 'f', 'type': 'list', 'max_len': 4, 'element': {'type': 'int', 'min': 0, 'max': 3}}]
        for spec in specs:
            domain = Domain(spec)
            for _ in range(200):
                self.assertTrue(domain.contains(domain.sample(rng)), spec)
            self.assertTrue(domain.edges() and all(domain.contains(v) for v in domain.edges()), spec)

    def test_invalid_specs_are_refused(self):
        for spec in ({'name': 'a', 'type': 'int', 'min': 5, 'max': 1}, {'name': 'a', 'type': 'nope'},
                     {'name': 'a', 'type': 'str', 'alphabet': ''}, {'name': 'a', 'type': 'choice', 'values': []}):
            with self.assertRaises(ValueError):
                Domain(spec)

    def test_draft_config_maps_annotations_and_cannot_be_used_until_filled_in(self):
        with tempfile.TemporaryDirectory() as directory:
            module = Path(directory) / 'm.py'
            module.write_text('def f(a: int, b: str, c: list[str], d: bool, e: float): return a\n')
            draft = draft_config(module, 'f')
            self.assertEqual([p['type'] for p in draft['params']], ['int', 'str', 'list', 'bool', 'float'])
            self.assertEqual(draft['params'][2]['element']['type'], 'str')
            with self.assertRaises(ValueError):
                ConfigTarget(draft, directory)


class ShippedConfigTests(unittest.TestCase):
    def test_shipped_non_numeric_targets_load_and_their_demo_is_healthy(self):
        from scripts import demo_adversarial
        from scripts.targets import all_targets
        targets = all_targets()
        self.assertTrue({'slugify', 'topk'} <= set(targets))
        report = demo_adversarial.main(seed=5, targets=[targets['slugify'], targets['topk']])
        self.assertTrue(demo_adversarial.healthy(report))


if __name__ == '__main__':
    unittest.main()
