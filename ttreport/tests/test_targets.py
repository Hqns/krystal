import tempfile
import unittest
from pathlib import Path

from ttreport.targets import parse_file, parse_lines, parse_token


class ParseTokenTests(unittest.TestCase):
    def test_at_prefix(self):
        self.assertEqual(parse_token("@alice"), "alice")

    def test_bare_username(self):
        self.assertEqual(parse_token("alice_99"), "alice_99")

    def test_full_url_with_query(self):
        self.assertEqual(
            parse_token("https://www.tiktok.com/@bob.smith?lang=en"), "bob.smith"
        )

    def test_url_without_scheme(self):
        self.assertEqual(parse_token("tiktok.com/@carol99"), "carol99")

    def test_mobile_url(self):
        self.assertEqual(parse_token("https://m.tiktok.com/@dave"), "dave")

    def test_rejects_spaces(self):
        self.assertIsNone(parse_token("not a user"))

    def test_rejects_single_char(self):
        self.assertIsNone(parse_token("x"))

    def test_rejects_empty(self):
        self.assertIsNone(parse_token("   "))

    def test_rejects_query_attempt(self):
        self.assertIsNone(parse_token("../../etc/passwd"))


class ParseLinesTests(unittest.TestCase):
    def test_mixed_separators_and_dedupe(self):
        text = "https://tiktok.com/@Alice\n\n@alice\n@bob,@carol"
        result = parse_lines(text)
        self.assertEqual(result.valid, ["Alice", "bob", "carol"])
        self.assertEqual(result.invalid, [])

    def test_invalid_tokens_collected(self):
        result = parse_lines("@good\nbad user!!\n@also_good")
        self.assertEqual(result.valid, ["good", "also_good"])
        self.assertEqual(result.invalid, ["bad user!!"])

    def test_empty_text(self):
        result = parse_lines("")
        self.assertEqual(result.valid, [])
        self.assertEqual(result.invalid, [])


class ParseFileTests(unittest.TestCase):
    def test_reads_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.txt"
            path.write_text("@one\n@two\n", encoding="utf-8")
            result = parse_file(path)
            self.assertEqual(result.valid, ["one", "two"])

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            parse_file(Path("definitely-not-here.txt"))


if __name__ == "__main__":
    unittest.main()
