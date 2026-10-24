"""Independent acceptance oracle: literal contract fixtures, not application logic."""
CASES = [
    {'name': 'Standard order', 'subtotal_cents': 10000, 'discount_percent': 0, 'tax_percent': 10, 'expected_cents': 11000},
    {'name': 'Loyalty discount with tax', 'subtotal_cents': 10000, 'discount_percent': 20, 'tax_percent': 10, 'expected_cents': 8800},
    {'name': 'Tax exempt customer', 'subtotal_cents': 10000, 'discount_percent': 20, 'tax_percent': 0, 'expected_cents': 8000},
]


def verify(calculate):
    results = []
    for case in CASES:
        inputs = {key: case[key] for key in ('subtotal_cents', 'discount_percent', 'tax_percent')}
        actual = calculate(**inputs)
        results.append({**case, 'actual_cents': actual, 'passed': actual == case['expected_cents']})
    return results
