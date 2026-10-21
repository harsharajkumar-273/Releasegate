import unittest

from app.checkout import total


class DiscountThenTaxRegression(unittest.TestCase):
    def test_discount_applied_before_tax(self):
        self.assertEqual(total(10000, 20, 10), 8800)

    def test_existing_contracts_unchanged(self):
        self.assertEqual(total(10000, 0, 10), 11000)
        self.assertEqual(total(10000, 20, 0), 8000)


if __name__ == "__main__":
    unittest.main()
