import unittest
from app.checkout import total
from app.controller import seeded_defect


class ExistingChecks(unittest.TestCase):
    def test_standard_order(self):
        self.assertEqual(total(10000, 0, 10), 11000)
        self.assertEqual(seeded_defect(10000, 0, 10), 11000)

    def test_tax_exempt_discount(self):
        self.assertEqual(total(10000, 20, 0), 8000)
        self.assertEqual(seeded_defect(10000, 20, 0), 8000)
