"""Deliberately defective checkout source for the dedicated incident branch.

Standard and tax-exempt checks pass; a loyalty-discount/tax interaction fails.
Never use this fixture as the application's main-branch implementation.
"""
def total(subtotal_cents: int, discount_percent: int, tax_percent: int) -> int:
    return round(subtotal_cents * (100 + tax_percent - discount_percent) / 100)
