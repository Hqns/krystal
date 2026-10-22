import tempfile
import unittest
from pathlib import Path

from ttreport.results import Attempt, AuditLog, Classification, classify, snippet

PROBE_BODY = '{"log_pb":{"impr_id":"x"},"status_code":0,"status_msg":"url doesn\'t match"}'


class ClassifyTests(unittest.TestCase):
    def test_ack_thank_you(self):
        result, detail = classify(200, "Thank you for your feedback")
        self.assertIs(result, Classification.ACK)
        self.assertIn("acknowledgement", detail)

    def test_ack_thanks_variant(self):
        result, _ = classify(200, '{"message":"Thanks for your feedback"}')
        self.assertIs(result, Classification.ACK)

    def test_probe_style_rejection_is_reject(self):
        result, detail = classify(200, PROBE_BODY)
        self.assertIs(result, Classification.REJECT)
        self.assertEqual(detail, "url doesn't match")

    def test_ack_status_zero_empty_message(self):
        result, _ = classify(200, '{"status_code":0,"status_msg":""}')
        self.assertIs(result, Classification.ACK)

    def test_ack_status_zero_success_message(self):
        result, _ = classify(200, '{"status_code":0,"status_msg":"success"}')
        self.assertIs(result, Classification.ACK)

    def test_reject_nonzero_status(self):
        result, detail = classify(200, '{"status_code":10006,"status_msg":"param invalid"}')
        self.assertIs(result, Classification.REJECT)
        self.assertEqual(detail, "param invalid")

    def test_reject_zero_status_with_errorish_message(self):
        result, detail = classify(200, '{"status_code":0,"status_msg":"invalid signature"}')
        self.assertIs(result, Classification.REJECT)
        self.assertEqual(detail, "invalid signature")

    def test_unknown_zero_status_unexpected_message(self):
        result, detail = classify(200, '{"status_code":0,"status_msg":"weird thing"}')
        self.assertIs(result, Classification.UNKNOWN)
        self.assertIn("weird thing", detail)

    def test_captcha_body(self):
        result, _ = classify(200, '{"verify":1,"captcha_url":"/captcha/"}')
        self.assertIs(result, Classification.CAPTCHA)

    def test_ack_body_with_need_captcha_false(self):
        body = (
            '{"status_code":0,"status_message":"","data":{"need_captcha":false},'
            '"report_id":"0","extra":{"logid":"x"}}'
        )
        result, _ = classify(200, body)
        self.assertIs(result, Classification.ACK)

    def test_need_captcha_true_is_captcha(self):
        result, _ = classify(200, '{"status_code":0,"data":{"need_captcha":true}}')
        self.assertIs(result, Classification.CAPTCHA)

    def test_ratelimit_status(self):
        result, _ = classify(429, "")
        self.assertIs(result, Classification.RATELIMIT)

    def test_ratelimit_body(self):
        result, _ = classify(200, "too many requests, slow down")
        self.assertIs(result, Classification.RATELIMIT)

    def test_transport_error(self):
        result, detail = classify(None, "", "ConnectTimeout: timed out")
        self.assertIs(result, Classification.ERROR)
        self.assertEqual(detail, "ConnectTimeout: timed out")

    def test_no_response(self):
        result, _ = classify(None, None)
        self.assertIs(result, Classification.ERROR)

    def test_empty_body_is_unknown_not_success(self):
        result, detail = classify(200, "")
        self.assertIs(result, Classification.UNKNOWN)
        self.assertIn("empty body", detail)

    def test_4xx_is_reject(self):
        result, detail = classify(404, "not found")
        self.assertIs(result, Classification.REJECT)
        self.assertEqual(detail, "HTTP 404")

    def test_5xx_is_error(self):
        result, detail = classify(502, "bad gateway")
        self.assertIs(result, Classification.ERROR)
        self.assertEqual(detail, "HTTP 502")


class SnippetTests(unittest.TestCase):
    def test_short_body_passthrough(self):
        self.assertEqual(snippet("  hello  "), "hello")

    def test_long_body_truncated(self):
        text = "x" * 600
        result = snippet(text)
        self.assertEqual(len(result), 501)
        self.assertTrue(result.endswith("…"))

    def test_none_body(self):
        self.assertEqual(snippet(None), "")


class AuditLogTests(unittest.TestCase):
    def test_appends_json_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "results.jsonl"
            log = AuditLog(path)
            log.write(Attempt(
                ts="2026-10-20T00:00:00+00:00", target="alice", engine="replay",
                reason_code=9007, reason_label="Bullying", classification="ACK",
                http_status=200, elapsed_ms=120, body_snippet="Thank you",
            ))
            log.write(Attempt(
                ts="2026-10-20T00:00:01+00:00", target="bob", engine="browser",
                reason_code=9020, reason_label="Hate", classification="REJECT",
                http_status=200, elapsed_ms=90, body_snippet="url doesn't match",
            ))
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn('"target": "bob"', lines[1])
            self.assertIn('"classification": "ACK"', lines[0])


if __name__ == "__main__":
    unittest.main()
