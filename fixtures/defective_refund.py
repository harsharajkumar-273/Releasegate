"""Deliberately defective refund source: truncates instead of rounding half up.

Never use this fixture as the application's main-branch implementation.
"""
def refund_cents(paid_cents, days_used, days_total):
    return paid_cents * (days_total - days_used) // days_total
