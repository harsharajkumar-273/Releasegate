"""Target specs: everything the trust layer knows about a function lives here, as data.

The differential gate, adversarial verifier, canary and demo are generic over a Target.
Nothing in them names checkout, a file, an incident or an expected amount. A Target is
protected policy: it must come from the trusted validator side, never from a repair branch.

Oracles are exact rational arithmetic rounded half up, written independently of the
application code. Adding a function means adding one Target below, not editing the engine.
"""
from dataclasses import dataclass
from fractions import Fraction
from math import floor
from typing import Callable


@dataclass(frozen=True)
class Target:
    id: str
    title: str
    file: str                      # the only application file a repair may change
    function: str
    params: tuple
    exact: Callable                # inputs tuple -> Fraction, the true mathematical value
    incident: tuple                # (inputs, expected) the repair's regression must assert
    contract_cases: tuple          # ((inputs, expected), ...) literal acceptance contracts
    sample: Callable               # rng -> inputs
    boundaries: Callable           # () -> [inputs]
    scan_grid: Callable            # () -> iterable of small inputs, for exact half-way cases
    relations: tuple               # ((name, build(rng) -> ordered inputs, direction), ...)
    bounds: Callable               # inputs -> (low, high or None)
    known_literals: frozenset      # answers a repair has no reason to contain
    defect_source: str             # seeded defective implementation (demo and fixtures)
    plausible_source: str          # subtle wrong fix: float / banker's rounding
    verifier_path: str = None      # file whose literal CASES bind the baseline, if any
    defect_shapes: tuple = ()      # ((label, fn(inputs) -> wrong amount), ...) the canary may name
    valid: Callable = lambda a: True   # is this input inside the function's documented domain?
    idempotent_param: str = None   # f(..., f(x), ...) == f(x) when this parameter is replaced by the output
    length_at_most_param: str = None   # output length must not exceed this parameter
    endpoint: object = None            # optional read-only HTTP calculation probe
    allowed_imports: frozenset = frozenset()   # modules beyond the math basics the candidate may import

    @property
    def module(self):
        return self.file[:-3].replace('/', '.')

    @property
    def signature(self):
        return f'def {self.function}({", ".join(self.params)}):\n'

    def oracle(self, inputs):
        return floor(self.exact(inputs) + Fraction(1, 2))

    def expected_batch(self, rows, backend='local'):
        """Expected outputs for many inputs. Spec oracles are host-side pure math."""
        return [self.oracle(tuple(row)) for row in rows]

    def match(self, actual, expected):
        return type(actual) is type(expected) and actual == expected

    def half_cases(self, limit=40):
        """Small inputs whose exact value is exactly x.5: where banker's rounding and floats diverge."""
        found = []
        for inputs in self.scan_grid():
            if self.exact(inputs).denominator == 2:
                found.append(tuple(inputs))
                if len(found) >= limit:
                    break
        return found


# --- checkout: discount first, then tax on the discounted amount -------------------------
def _checkout_exact(a):
    s, d, t = a
    return Fraction(s * (100 - d) * (100 + t), 10000)


def _checkout_relations():
    def rel(kind):
        def build(rng):
            d, t, s = rng.randrange(101), rng.randrange(101), rng.randrange(1, 10000001)
            if kind == 'monotone_in_subtotal':
                return [(x, d, t) for x in sorted(rng.sample(range(10000001), 6))]
            if kind == 'monotone_in_discount':
                return [(s, x, t) for x in range(0, 101, 20)]
            return [(s, d, x) for x in range(0, 101, 20)]
        return build
    return (('monotone_in_subtotal', rel('monotone_in_subtotal'), 'nondecreasing'),
            ('monotone_in_discount', rel('monotone_in_discount'), 'nonincreasing'),
            ('monotone_in_tax', rel('monotone_in_tax'), 'nondecreasing'))


CHECKOUT = Target(
    id='checkout', title='Checkout total (discount, then tax)', file='app/checkout.py', function='total',
    params=('subtotal_cents', 'discount_percent', 'tax_percent'), exact=_checkout_exact,
    incident=((10000, 20, 10), 8800),
    contract_cases=(((10000, 0, 10), 11000), ((10000, 20, 10), 8800), ((10000, 20, 0), 8000)),
    sample=lambda rng: (rng.randrange(10000001), rng.randrange(101), rng.randrange(101)),
    boundaries=lambda: [(s, d, t) for s in (0, 1, 2, 3, 99, 100, 101, 9999, 10000000)
                        for d in (0, 1, 50, 99, 100) for t in (0, 1, 50, 100)],
    scan_grid=lambda: ((s, d, t) for s in range(1, 41) for d in (0, 25, 50, 75) for t in (0, 25, 50, 100)),
    relations=_checkout_relations(), bounds=lambda a: (0, None),
    valid=lambda a: 0 <= a[0] <= 10000000 and 0 <= a[1] <= 100 and 0 <= a[2] <= 100,
    known_literals=frozenset({8800, 9000, 11000, 8000}),
    defect_source=('def total(subtotal_cents, discount_percent, tax_percent):\n'
                   '    return round(subtotal_cents * (100 + tax_percent - discount_percent) / 100)\n'),
    plausible_source=('def total(subtotal_cents, discount_percent, tax_percent):\n'
                      '    return round(subtotal_cents * (100 - discount_percent) * (100 + tax_percent) / 10000)\n'),
    verifier_path='app/verifier.py',
    defect_shapes=(('discount and tax applied to the same subtotal instead of tax on the discounted amount',
                    lambda a: round(a[0] * (100 + a[2] - a[1]) / 100)),))


# --- refund: prorated refund for an unused part of a subscription ------------------------
def _refund_exact(a):
    paid, used, total = a
    return Fraction(paid * (total - used), total)


def _refund_sample(rng):
    total = rng.randrange(1, 367)
    return (rng.randrange(10000001), rng.randrange(total + 1), total)


def _refund_relations():
    def by_days_used(rng):
        total, paid = rng.randrange(2, 367), rng.randrange(1, 10000001)
        return [(paid, u, total) for u in sorted(rng.sample(range(total + 1), min(6, total + 1)))]

    def by_paid(rng):
        total = rng.randrange(1, 367)
        used = rng.randrange(total + 1)
        return [(p, used, total) for p in sorted(rng.sample(range(10000001), 6))]
    return (('refund_falls_as_days_used_rise', by_days_used, 'nonincreasing'),
            ('refund_rises_with_amount_paid', by_paid, 'nondecreasing'))


REFUND = Target(
    endpoint={'path':'/api/refund','result_key':'refund_cents'},
    id='refund', title='Prorated refund (unused days)', file='app/refund.py', function='refund_cents',
    params=('paid_cents', 'days_used', 'days_total'), exact=_refund_exact,
    incident=((10000, 1, 3), 6667),
    contract_cases=(((10000, 0, 30), 10000), ((10000, 30, 30), 0), ((10000, 15, 30), 5000), ((10000, 1, 3), 6667)),
    sample=_refund_sample,
    boundaries=lambda: [(p, u, t) for p in (0, 1, 2, 99, 100, 10000000)
                        for u, t in ((0, 1), (1, 1), (0, 366), (366, 366), (1, 3), (1, 2), (2, 3), (7, 30), (30, 31))],
    scan_grid=lambda: ((p, u, t) for t in range(1, 13) for u in range(t + 1) for p in range(1, 41)),
    relations=_refund_relations(), bounds=lambda a: (0, a[0]),
    valid=lambda a: 0 <= a[0] <= 10000000 and 1 <= a[2] <= 366 and 0 <= a[1] <= a[2],
    known_literals=frozenset({6667, 6666}),
    defect_source=('def refund_cents(paid_cents, days_used, days_total):\n'
                   '    return paid_cents * (days_total - days_used) // days_total\n'),
    plausible_source=('def refund_cents(paid_cents, days_used, days_total):\n'
                      '    return round(paid_cents * (days_total - days_used) / days_total)\n'),
    defect_shapes=(('refund truncated instead of rounded half up',
                    lambda a: a[0] * (a[2] - a[1]) // a[2]),))

TARGETS = {target.id: target for target in (CHECKOUT, REFUND)}


def all_targets(root=None):
    """Built-in targets plus every config target under targets/*/trust.json (trusted policy files)."""
    from pathlib import Path
    from scripts.dynamic_target import load_target
    base = Path(root) if root else Path(__file__).resolve().parents[1]
    found = dict(TARGETS)
    for config in sorted((base / 'targets').glob('*/trust.json')):
        target = load_target(config)
        found[target.id] = target
    return found


def get(target_id):
    targets = all_targets()
    if target_id not in targets:
        raise ValueError('Unknown target ' + repr(target_id))
    return targets[target_id]
