"""Semantic canary: probes a function with business invariants a health check cannot see.

The canary treats the target as a black box (`probe(**inputs) -> cents`). Its oracle,
scenarios and sampling come from a Target spec (scripts/targets.py), so it does not depend
on the application's code. Checkout is the default target.
"""
import hashlib
import json
import random
from datetime import datetime, timezone

from scripts.targets import CHECKOUT

INPUT_KEYS = CHECKOUT.params
SAME_SUBTOTAL_PATTERN = CHECKOUT.defect_shapes[0][0]


def oracle(subtotal_cents, discount_percent, tax_percent):
    """Checkout oracle, derived from the checkout target spec (exact rational, half up)."""
    return CHECKOUT.oracle((subtotal_cents, discount_percent, tax_percent))


def scenarios(spec):
    """Named canary cases generated from the spec: contracts, boundaries and half-way rounding."""
    rows = [(f'Contract case {i + 1}', inputs) for i, (inputs, _) in enumerate(spec.contract_cases)]
    boundaries = spec.boundaries()
    rows += [(f'Boundary {i + 1}', tuple(b)) for i, b in enumerate(boundaries[::max(1, len(boundaries) // 12)][:12])]
    rows += [(f'Half-way rounding {i + 1}', inputs) for i, inputs in enumerate(spec.half_cases(4))]
    return rows


def run_canary(probe, samples=24, rng=None, spec=CHECKOUT):
    """Run every scenario plus fresh random samples. Returns a report; never raises on probe errors."""
    rng = rng or random.SystemRandom()
    cases = scenarios(spec) + [(f'Random case {i + 1}', tuple(spec.sample(rng))) for i in range(samples)]
    checks = []
    for name, inputs in cases:
        values = dict(zip(spec.params, inputs))
        expected = spec.oracle(inputs)
        row = {'name': name, **values, 'expected_cents': expected}
        try:
            actual = probe(**values)
            row['actual_cents'] = actual
            row['passed'] = type(actual) is int and actual == expected
        except Exception as exc:  # A crashing endpoint is also a silent customer-facing failure.
            row.update(actual_cents=None, passed=False, error=type(exc).__name__)
        checks.append(row)
    failed = [row for row in checks if not row['passed']]
    return {'target': spec.id, 'checked_at': datetime.now(timezone.utc).isoformat(), 'checks': len(checks),
            'failed': len(failed), 'passed': not failed, 'failures': failed}


def suspected_pattern(failures, spec=CHECKOUT):
    """Name a known defect shape only when every observed wrong amount matches it."""
    wrong = [row for row in failures if type(row.get('actual_cents')) is int]
    if not wrong or len(wrong) != len(failures):
        return None
    for label, shape in spec.defect_shapes:
        if all(row['actual_cents'] == shape(tuple(row[key] for key in spec.params)) for row in wrong):
            return label
    return None


def incident_from_canary(report, target, spec=CHECKOUT):
    """Shape a failed canary report like a local controller incident, ready for Duo review.

    This is evidence for an operator or agent flow. It does not deploy, roll back, or merge.
    """
    if report.get('passed'):
        raise ValueError('A passing canary is not an incident')
    failures = report['failures'][:10]
    digest = hashlib.sha256(json.dumps(failures, sort_keys=True).encode()).hexdigest()
    return {'schema_version': 1, 'mode': 'canary', 'target_spec': spec.id, 'status': 'awaiting_duo', 'id': digest[:12], 'event_id': digest[:32],
            'trigger': 'semantic_canary', 'target': target, 'created_at': report['checked_at'],
            'checks': report['checks'], 'failed': report['failed'], 'failures': failures,
            'suspected_pattern': suspected_pattern(failures, spec),
            'repair_constraints': {'allowed_changes': [spec.file, 'tests/regressions/*.py'], 'max_attempts': 2,
                                   'production_approval_required': True},
            'scope': 'Black-box observation of a live endpoint. Not a deployment, rollback, or repair.'}
