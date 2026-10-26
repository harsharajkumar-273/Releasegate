import unittest

from examples.slugify import slugify


class SlugifyTruncationRegression(unittest.TestCase):
    def test_truncation_does_not_leave_trailing_hyphen(self):
        self.assertEqual(slugify("Hello World", 6), "hello")


if __name__ == "__main__":
    unittest.main()
