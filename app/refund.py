"""Prorated refund for the unused part of a billing period; all amounts are integer cents."""


def refund_cents(paid_cents: int, days_used: int, days_total: int) -> int:
    remaining = paid_cents * (days_total - days_used)
    return (2 * remaining + days_total) // (2 * days_total)
