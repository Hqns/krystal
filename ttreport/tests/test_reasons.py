import unittest

from ttreport import reasons


class CatalogTests(unittest.TestCase):
    def test_fifteen_unique_codes(self):
        self.assertEqual(len(reasons.CATALOG), 15)
        self.assertEqual(len(set(reasons.CATALOG)), 15)

    def test_labels_are_nonempty_strings(self):
        for code, label in reasons.entries():
            self.assertIsInstance(code, int)
            self.assertTrue(label.strip(), f"empty label for {code}")

    def test_get_known(self):
        self.assertEqual(reasons.get(9007), "Bullying")

    def test_get_unknown(self):
        self.assertEqual(reasons.get(1), "Unknown reason")

    def test_codes_order_matches_catalog(self):
        self.assertEqual(reasons.codes(), list(reasons.CATALOG))


class ParseTests(unittest.TestCase):
    def test_parse_valid(self):
        self.assertEqual(reasons.parse("9007"), 9007)

    def test_parse_non_numeric(self):
        with self.assertRaises(ValueError):
            reasons.parse("bullying")

    def test_parse_unknown_code(self):
        with self.assertRaises(ValueError) as ctx:
            reasons.parse("12345")
        self.assertIn("12345", str(ctx.exception))
        self.assertIn("Valid codes", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
