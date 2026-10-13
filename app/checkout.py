"""Reference application; all amounts are integer cents."""
from decimal import Decimal, ROUND_HALF_UP


def total(subtotal_cents: int, discount_percent: int, tax_percent: int) -> int:
    discounted = Decimal(subtotal_cents) * (100 - discount_percent) / 100
    return int((discounted * (100 + tax_percent) / 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
