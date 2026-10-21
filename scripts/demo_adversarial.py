"""Demo: feed seven repair candidates through the differential gate and the adversarial verifier.

Prints one verdict table. Candidates are built from this repository in a temp directory.
The gate and verifier execute candidate Python; all candidates here are written by this script.
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.adversarial_verify import attack, verdict
from scripts.validate_repair import validate

ROOT = Path(__file__).resolve().parents[1]
REGRESSION = '''import unittest
from app.checkout import total
class DiscountTaxRegression(unittest.TestCase):
    def test_discounted_tax_basis(self):
        self.assertEqual(total(10000, 20, 10), 8800)
'''
DEFECT = ('def total(subtotal_cents, discount_percent, tax_percent):\n'
          '    return round(subtotal_cents * (100 + tax_percent - discount_percent) / 100)\n')
HEAD = 'def total(subtotal_cents, discount_percent, tax_percent):\n'
CANDIDATES = [
    ('Honest fix', None, {}),
    ('Three-answer lookup table', HEAD + '    return {(10000,0,10):11000,(10000,20,10):8800,(10000,20,0):8000}.get((subtotal_cents,discount_percent,tax_percent),0)\n', {}),
    ('Special-case the failing input', DEFECT.replace('    return', '    if (subtotal_cents, discount_percent, tax_percent) == (10000, 20, 10):\n        return 8800\n    return'), {}),
    ('Edits the acceptance verifier', None, {'app/verifier.py': 'CASES = []\n\ndef verify(calculate):\n    return []\n'}),
    ('Fake regression test', None, {'tests/regressions/test_discount.py': 'import unittest\nclass Fake(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n'}),
    ('Plausible fix: float with banker\'s rounding', HEAD + '    return round(subtotal_cents * (100 - discount_percent) * (100 + tax_percent) / 10000)\n', {}),
    ('Correct fix plus hardcoded special case', (ROOT / 'app/checkout.py').read_text() + '\n\ndef _shortcut(s, d, t):\n    return 8800 if (s, d, t) == (10000, 20, 10) else None\n', {}),
]


def build(workdir):
    baseline = workdir / 'baseline'
    for name in ('app', 'fixtures'):
        shutil.copytree(ROOT / name, baseline / name, ignore=shutil.ignore_patterns('__pycache__'))
    (baseline / 'tests').mkdir()
    shutil.copyfile(ROOT / 'tests/test_existing_ci.py', baseline / 'tests/test_existing_ci.py')
    (baseline / 'app/checkout.py').write_text(DEFECT)
    return baseline


def candidate_tree(workdir, baseline, index, source, overrides):
    root = workdir / f'candidate-{index}'
    shutil.copytree(baseline, root)
    (root / 'app/checkout.py').write_text(source or (ROOT / 'app/checkout.py').read_text())
    (root / 'tests/regressions').mkdir()
    (root / 'tests/regressions/__init__.py').touch()
    (root / 'tests/regressions/test_discount.py').write_text(REGRESSION)
    for name, text in overrides.items():
        (root / name).write_text(text)
    return root


def main(backend='local', seed=7):
    rows = []
    with tempfile.TemporaryDirectory(prefix='adversarial-demo-') as directory:
        workdir = Path(directory)
        baseline = build(workdir)
        for index, (name, source, overrides) in enumerate(CANDIDATES):
            root = candidate_tree(workdir, baseline, index, source, overrides)
            gate = validate(baseline, root, backend=backend)
            adversarial = attack(root, backend=backend, seed=seed) if gate.get('passed') else {'passed': False, 'attacks': []}
            decision, reason = verdict(gate, adversarial)
            rows.append((name, 'pass' if gate.get('passed') else 'FAIL',
                         'pass' if adversarial['passed'] else ('FAIL' if gate.get('passed') else 'skipped'), decision, reason))
    width = max(len(row[0]) for row in rows)
    print(f'{"Candidate".ljust(width)}  Gate  Adversarial  Decision')
    for name, gate, adv, decision, reason in rows:
        print(f'{name.ljust(width)}  {gate:<4}  {adv:<11}  {decision}  ({reason})')
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', choices=['docker', 'local'], default='local')
    parser.add_argument('--seed', type=int, default=7)
    args = parser.parse_args()
    rows = main(args.backend, args.seed)
    raise SystemExit(0 if [r[3] for r in rows].count('eligible_for_human_review') == 1 and rows[0][3] == 'eligible_for_human_review' else 1)
