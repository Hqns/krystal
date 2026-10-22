import json
import unittest
from unittest.mock import MagicMock, patch

from ttreport.resolver import ResolveError, Target, parse_profile_html, resolve_http

def profile_html(user_id="7123456789012345678", sec_uid="MS4wLjABAAAA-test-sec",
                 unique_id="target_user", nickname="Target User"):
    payload = {
        "__DEFAULT_SCOPE__": {
            "webapp.user-detail": {
                "userInfo": {
                    "user": {
                        "id": user_id,
                        "secUid": sec_uid,
                        "uniqueId": unique_id,
                        "nickname": nickname,
                    }
                },
                "statusCode": 0,
            }
        }
    }
    return (
        "<html><head><script id=\"__UNIVERSAL_DATA_FOR_REHYDRATION__\" "
        f"type=\"application/json\">{json.dumps(payload)}</script></head>"
        "<body>profile</body></html>"
    )


class ParseProfileTests(unittest.TestCase):
    def test_extracts_identifiers(self):
        target = parse_profile_html(profile_html(), "target_user")
        self.assertEqual(target.user_id, "7123456789012345678")
        self.assertEqual(target.sec_uid, "MS4wLjABAAAA-test-sec")
        self.assertEqual(target.username, "target_user")
        self.assertEqual(target.nickname, "Target User")
        self.assertTrue(target.resolved)

    def test_challenge_page_detected(self):
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html("<html>please complete the captcha</html>", "x")
        self.assertIn("challenge", str(ctx.exception))

    def test_missing_blob_reports_not_found(self):
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html("<html><body>gone</body></html>", "x")
        self.assertIn("no user data", str(ctx.exception))

    def test_blob_without_ids_reports_status(self):
        html = (
            "<script id=\"__UNIVERSAL_DATA_FOR_REHYDRATION__\" type=\"application/json\">"
            + json.dumps({"__DEFAULT_SCOPE__": {"webapp.user-detail": {"statusCode": 10202}}})
            + "</script>"
        )
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html(html, "x")
        self.assertIn("10202", str(ctx.exception))

    def test_invalid_json_in_blob(self):
        html = (
            "<script id=\"__UNIVERSAL_DATA_FOR_REHYDRATION__\" type=\"application/json\">"
            "{broken</script>"
        )
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html(html, "x")
        self.assertIn("unreadable", str(ctx.exception))

    def test_resolved_property(self):
        self.assertFalse(Target(username="x").resolved)
        self.assertTrue(Target(username="x", user_id="1").resolved)

    def test_waf_shell_detected_as_challenge(self):
        html = (
            '<html><head><script id="slardar-config" type="application/json">'
            '{"slardarClient":"SlardarWAF"}</script></head>'
            "<body>checking your browser challenge</body></html>"
        )
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html(html, "x")
        self.assertIn("challenge page", str(ctx.exception))
        self.assertIn("proxy", str(ctx.exception))

    def test_small_script_shell_detected_as_challenge(self):
        html = "<html><script>/* loader */</script>" + "x" * 500 + "</html>"
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html(html, "x")
        self.assertIn("challenge page", str(ctx.exception))

    def test_plain_empty_page_still_reports_not_found(self):
        with self.assertRaises(ResolveError) as ctx:
            parse_profile_html("<html><body>gone</body></html>", "x")
        self.assertIn("no user data", str(ctx.exception))


class ResolveHttpTests(unittest.TestCase):
    @patch("ttreport.resolver.requests.get")
    def test_success(self, mock_get):
        response = MagicMock(status_code=200, text=profile_html())
        mock_get.return_value = response
        target = resolve_http("target_user", timeout=5)
        self.assertEqual(target.user_id, "7123456789012345678")
        url = mock_get.call_args.args[0]
        self.assertEqual(url, "https://www.tiktok.com/@target_user")

    @patch("ttreport.resolver.requests.get")
    def test_proxy_passed_through(self, mock_get):
        mock_get.return_value = MagicMock(status_code=200, text=profile_html())
        resolve_http("target_user", proxy="http://1.2.3.4:8080")
        self.assertEqual(
            mock_get.call_args.kwargs["proxies"]["https"], "http://1.2.3.4:8080"
        )

    @patch("ttreport.resolver.requests.get")
    def test_cookie_header_sent_when_provided(self, mock_get):
        mock_get.return_value = MagicMock(status_code=200, text=profile_html())
        resolve_http("target_user", cookies="sessionid=abc; sid_tt=def")
        headers = mock_get.call_args.kwargs["headers"]
        self.assertEqual(headers["Cookie"], "sessionid=abc; sid_tt=def")

    @patch("ttreport.resolver.requests.get")
    def test_no_cookie_header_when_empty(self, mock_get):
        mock_get.return_value = MagicMock(status_code=200, text=profile_html())
        resolve_http("target_user")
        headers = mock_get.call_args.kwargs["headers"]
        self.assertNotIn("Cookie", headers)

    @patch("ttreport.resolver.requests.get")
    def test_http_error_status(self, mock_get):
        mock_get.return_value = MagicMock(status_code=403, text="")
        with self.assertRaises(ResolveError) as ctx:
            resolve_http("target_user")
        self.assertIn("403", str(ctx.exception))

    @patch("ttreport.resolver.requests.get")
    def test_connection_failure(self, mock_get):
        import requests

        mock_get.side_effect = requests.ConnectionError("refused")
        with self.assertRaises(ResolveError) as ctx:
            resolve_http("target_user")
        self.assertIn("could not fetch", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
