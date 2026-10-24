"""Semantic canary: probes checkout with business invariants a health check cannot see.

The canary treats checkout as a black box (`probe(subtotal, discount, tax) -> cents`).
It uses its own integer oracle, so it does not depend on the application's code or on
the three fixed acceptance contracts in app/verifier.py.
"""
import hashlib
import json
import random
from datetime import datetime, timezone

INPUT_KEYS = ('subtotal_cents', 'discount_percent', 'tax_percent')
# Fixed business scenarios, including half-cent boundaries where rounding bugs hide.
SCENARIOS = [
    ('Standard order', 10000, 0, 10),
    ('Loyalty discount with tax', 10000, 20, 10),
    ('Tax exempt customer', 10000, 20, 0),
    ('Full discount charges nothing', 5000, 100, 25),
    ('Empty basket', 0, 30, 10),
    ('No discount, no tax', 1234, 0, 0),
    ('Half-cent boundary', 1, 50, 0),
    ('Half-cent boundary, odd basket', 5, 50, 0),
    ('Large basket', 10000000, 15, 8),
]
ALLOWED_CHANGES = ['app/checkout.py', 'tests/regressions/*.py']
SAME_SUBTOTAL_PATTERN = 'discount and tax applied to the same subtotal instead of tax on the discounted amount'


def oracle(subtotal_cents, discount_percent, tax_percent):
    """Discount first, then tax on the discounted amount, rounding half up, in integers."""
    return (subtotal_cents * (100 - discount_percent) * (100 + tax_percent) + 5000) // 10000


def run_canary(probe, samples=24, rng=None):
    """Run every scenario plus fresh random samples. Returns a report; never raises on probe errors."""
    rng = rng or random.SystemRandom()
    cases = [(name, s, d, t) for name, s, d, t in SCENARIOS]
    cases += [(f'Random basket {i + 1}', rng.randrange(10000001), rng.randrange(101), rng.randrange(101))
              for i in range(samples)]
    checks = []
    for name, s, d, t in cases:
        inputs = dict(zip(INPUT_KEYS, (s, d, t)))
        expected = oracle(**inputs)
        row = {'name': name, **inputs, 'expected_cents': expected}
        try:
            actual = probe(**inputs)
            row['actual_cents'] = actual
            row['passed'] = type(actual) is int and actual == expected
        except Exception as exc:  # A crashing endpoint is also a silent customer-facing failure.
            row.update(actual_cents=None, passed=False, error=type(exc).__name__)
        checks.append(row)
    failed = [row for row in checks if not row['passed']]
    return {'checked_at': datetime.now(timezone.utc).isoformat(), 'checks': len(checks),
            'failed': len(failed), 'passed': not failed, 'failures': failed}


def suspected_pattern(failures):
    """Name a known defect shape only when every observed wrong amount matches it."""
    wrong = [row for row in failures if type(row.get('actual_cents')) is int]
    if wrong and len(wrong) == len(failures) and all(
            row['actual_cents'] == round(row['subtotal_cents'] * (100 + row['tax_percent'] - row['discount_percent']) / 100)
            for row in wrong):
        return SAME_SUBTOTAL_PATTERN
    return None


def incident_from_canary(report, target):
    """Shape a failed canary report like a local controller incident, ready for Duo review.

    This is evidence for an operator or agent flow. It does not deploy, roll back, or merge.
    """
    if report.get('passed'):
        raise ValueError('A passing canary is not an incident')
    failures = report['failures'][:10]
    digest = hashlib.sha256(json.dumps(failures, sort_keys=True).encode()).hexdigest()
    return {'schema_version': 1, 'mode': 'canary', 'status': 'awaiting_duo', 'id': digest[:12], 'event_id': digest[:32],
            'trigger': 'semantic_canary', 'target': target, 'created_at': report['checked_at'],
            'checks': report['checks'], 'failed': report['failed'], 'failures': failures,
            'suspected_pattern': suspected_pattern(failures),
            'repair_constraints': {'allowed_changes': ALLOWED_CHANGES, 'max_attempts': 2,
                                   'production_approval_required': True},
            'scope': 'Black-box observation of a checkout endpoint. Not a deployment, rollback, or repair.'}
