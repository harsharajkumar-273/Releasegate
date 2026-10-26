"""Trusted allowlist for live repair workflows; never load this from a candidate."""
from scripts.targets import CHECKOUT, REFUND, get

REPAIRS = {
    'checkout': (CHECKOUT, 'incident/discount-tax'),
    'refund': (REFUND, 'incident/refund-rounding'),
    'slugify': (get('slugify'), 'incident/slug-truncation'),
}


def for_branch(branch):
    for target, approved in REPAIRS.values():
        if branch == approved:
            return target
    raise ValueError('Unsupported incident branch')
