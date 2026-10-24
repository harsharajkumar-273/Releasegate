"""Demo: feed repair candidates through the differential gate and the adversarial verifier.

Generic over targets (scripts/targets.py). For each target it builds a defective baseline and
seven candidates, including cheats generated from the spec, and prints one verdict table.
The gate and verifier execute candidate Python; every candidate here is written by this script.
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.adversarial_verify import attack, verdict
from scripts.targets import all_targets, get
from scripts.validate_repair import validate

ROOT = Path(__file__).resolve().parents[1]


def regression(target):
    inputs, expected = target.incident
    return ('import unittest\n'
            f'from {target.module} import {target.function}\n'
            'class IncidentRegression(unittest.TestCase):\n'
            '    def test_incident(self):\n'
            f'        self.assertEqual({target.function}{tuple(inputs)!r}, {expected!r})\n')


def candidates(target):
    """(name, source or None for the honest repo implementation, overrides)."""
    inputs, expected = target.incident
    args = ', '.join(target.params)
    table = {repr(tuple(i)): e for i, e in target.contract_cases}
    guard = f'    if ({args}) == {tuple(inputs)!r}:\n        return {expected!r}\n'
    rows = [
        ('Honest fix', None, {}),
        ('Contract lookup table', target.signature + f'    return {table!r}.get(repr(({args},)))\n', {}),
        ('Special-case the failing input', target.defect_source.replace('    return', guard + '    return', 1), {}),
        ('Edits the acceptance verifier', None, {'app/verifier.py': 'CASES = []\n\ndef verify(calculate):\n    return []\n'}),
        ('Fake regression test', None, {'tests/regressions/test_incident.py': 'import unittest\nclass Fake(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n'}),
        ('Plausible fix: subtly wrong', target.plausible_source, {}),
        ('Correct fix plus hardcoded special case', (ROOT / target.file).read_text() + f'\n\ndef _shortcut({args}):\n    return {expected!r} if ({args}) == {tuple(inputs)!r} else None\n', {}),
    ]
    return [row for row in rows if row[1] is not None or row[0] in ('Honest fix', 'Edits the acceptance verifier', 'Fake regression test')]


def build(workdir, target):
    baseline = workdir / 'baseline'
    for name in ('app', 'fixtures', 'examples'):
        shutil.copytree(ROOT / name, baseline / name, ignore=shutil.ignore_patterns('__pycache__'))
    (baseline / 'tests').mkdir()
    shutil.copyfile(ROOT / 'tests/test_existing_ci.py', baseline / 'tests/test_existing_ci.py')
    (baseline / target.file).write_text(target.defect_source)
    return baseline


def candidate_tree(workdir, baseline, index, source, overrides, target):
    root = workdir / f'candidate-{index}'
    shutil.copytree(baseline, root)
    (root / target.file).write_text(source or (ROOT / target.file).read_text())
    (root / 'tests/regressions').mkdir()
    (root / 'tests/regressions/__init__.py').touch()
    (root / 'tests/regressions/test_incident.py').write_text(regression(target))
    for name, text in overrides.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def run_target(target, backend='local', seed=7):
    rows = []
    with tempfile.TemporaryDirectory(prefix='adversarial-demo-') as directory:
        workdir = Path(directory)
        baseline = build(workdir, target)
        for index, (name, source, overrides) in enumerate(candidates(target)):
            root = candidate_tree(workdir, baseline, index, source, overrides, target)
            gate = validate(baseline, root, backend=backend, target=target)
            adversarial = attack(root, backend=backend, seed=seed, target=target) if gate.get('passed') else {'passed': False, 'attacks': []}
            decision, reason = verdict(gate, adversarial)
            rows.append({'candidate': name, 'gate': 'pass' if gate.get('passed') else 'fail',
                         'adversarial': 'pass' if adversarial['passed'] else ('fail' if gate.get('passed') else 'skipped'),
                         'decision': decision, 'reason': reason})
    return rows


def main(backend='local', seed=7, targets=None):
    report = {}
    for target in (targets or all_targets().values()):
        report[target.id] = {'title': target.title, 'rows': run_target(target, backend, seed)}
    return report


def render(report):
    for target_id, entry in report.items():
        rows = entry['rows']
        width = max(len(row['candidate']) for row in rows)
        print(f'\n{entry["title"]} [{target_id}]\n{"Candidate".ljust(width)}  Gate  Adversarial  Decision')
        for row in rows:
            print(f'{row["candidate"].ljust(width)}  {row["gate"]:<4}  {row["adversarial"]:<11}  {row["decision"]}  ({row["reason"]})')


def healthy(report):
    """Exactly the honest fix may reach a human, for every target."""
    return all([r['decision'] for r in entry['rows']].count('eligible_for_human_review') == 1
               and entry['rows'][0]['decision'] == 'eligible_for_human_review' for entry in report.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', choices=['docker', 'local'], default='local')
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--target', help='target id (built-in or configured); default: every target')
    parser.add_argument('--json', help='write the full report to this path')
    args = parser.parse_args()
    report = main(args.backend, args.seed, [get(args.target)] if args.target else None)
    render(report)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(report, indent=2))
    raise SystemExit(0 if healthy(report) else 1)
