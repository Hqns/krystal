import unittest

from ttreport.browser import _Sniffer


class _FakeRequest:
    def __init__(self, url, method="GET", headers=None, post_data=None):
        self.url = url
        self.method = method
        self.headers = headers or {}
        self.post_data = post_data


class _FakeResponse:
    def __init__(self, url, status=200, body=""):
        self.url = url
        self.status = status
        self._body = body

    def text(self):
        return self._body


class _RaisingRequest:
    """Binary body: Playwright's utf-8 decoder raises on .post_data."""

    url = "https://www.tiktok.com/api/graphql"
    method = "POST"
    headers = {"content-type": "application/octet-stream"}

    @property
    def post_data(self):
        raise UnicodeDecodeError("utf-8", b"\xcb", 1, 2, "invalid continuation byte")

    @property
    def post_data_buffer(self):
        return b"\xcbreason=9007&user_id=123"


class SnifferTests(unittest.TestCase):
    def test_binary_body_survives_via_latin1_fallback(self):
        sniffer = _Sniffer()
        sniffer.on_request(_RaisingRequest())
        self.assertIsNotNone(sniffer.request)
        self.assertIn("reason=9007", sniffer.request["post_data"])
        self.assertEqual(len(sniffer.seen), 1)
        self.assertTrue(sniffer.seen[0].startswith("POST "))

    def test_classic_api_report_path_captured(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/report/item/?object_id=1&reason=9007",
                method="POST",
                post_data="object_id=1&reason=9007",
            )
        )
        self.assertIsNotNone(sniffer.request)
        self.assertEqual(sniffer.request["method"], "POST")
        self.assertEqual(sniffer.request["post_data"], "object_id=1&reason=9007")

    def test_body_bearing_report_post_captured_without_report_url(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/graphql",
                method="POST",
                post_data='{"reason":"9007","user_id":"123"}',
            )
        )
        self.assertIsNotNone(sniffer.request)
        self.assertIn("graphql", sniffer.request["url"])

    def test_response_recorded_only_for_captured_request_url(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/graphql",
                method="POST",
                post_data='{"reason":"x","user_id":"1"}',
            )
        )
        sniffer.on_response(_FakeResponse("https://www.tiktok.com/api/other", 200, "nope"))
        self.assertIsNone(sniffer.response)
        sniffer.on_response(_FakeResponse("https://www.tiktok.com/api/graphql", 200, '{"ok":1}'))
        self.assertEqual(sniffer.response, (200, '{"ok":1}'))

    def test_telemetry_report_endpoint_not_matched_but_logged(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://mssdk16-normal.tiktokw.eu/web/report?X-Bogus=1",
                method="POST",
                post_data='{"magic":538969122,"strData":"blob"}',
            )
        )
        self.assertIsNone(sniffer.request)
        self.assertEqual(len(sniffer.seen), 1)
        self.assertTrue(sniffer.seen[0].startswith("POST "))

    def test_post_wins_over_earlier_get_match(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest("https://www.tiktok.com/api/report/page", method="GET")
        )
        self.assertIsNone(sniffer.request)
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/report/page",
                method="POST",
                post_data="object_id=9&reason=9007",
            )
        )
        self.assertEqual(sniffer.request["method"], "POST")

    def test_get_does_not_clobber_post(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/report/page",
                method="POST",
                post_data="object_id=9",
            )
        )
        sniffer.on_request(
            _FakeRequest("https://www.tiktok.com/api/report/page", method="GET")
        )
        self.assertEqual(sniffer.request["method"], "POST")

    def test_slardar_body_with_reason_and_user_id_not_matched(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://mon16-normal.tiktokv.eu/monitor_browser/collect/batch/"
                "?biz_id=tiktok_webapp",
                method="POST",
                post_data='{"reason":"perf","user_id":"7698980885861631494"}',
            )
        )
        self.assertIsNone(sniffer.request)
        self.assertEqual(len(sniffer.seen), 1)

    FEEDBACK_URL = (
        "https://www.tiktok.com/aweme/v2/aweme/feedback/?aid=1988"
        "&object_id=7183609921706640390&reason=90012&report_type=user"
        "&uniqueId=deemoniq"
    )

    def test_feedback_get_submission_matched_with_response(self):
        sniffer = _Sniffer()
        sniffer.on_request(_FakeRequest(self.FEEDBACK_URL, method="GET"))
        self.assertIsNotNone(sniffer.request)
        self.assertEqual(sniffer.request["method"], "GET")
        sniffer.on_response(_FakeResponse(self.FEEDBACK_URL, 200, '{"status_code":0}'))
        self.assertEqual(sniffer.response, (200, '{"status_code":0}'))

    def test_feedback_poll_not_matched(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/api/feedback/v1/newest_reply/?aid=1284",
                method="GET",
            )
        )
        self.assertIsNone(sniffer.request)

    def test_feedback_get_without_reason_not_matched(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(
                "https://www.tiktok.com/aweme/v2/aweme/feedback/?aid=1988",
                method="GET",
            )
        )
        self.assertIsNone(sniffer.request)

    def test_all_headers_preferred_so_cookie_is_captured(self):
        class _FullHeadersRequest(_FakeRequest):
            def all_headers(self):
                return {
                    "cookie": "sessionid=abc",
                    "user-agent": "Mozilla/5.0",
                    "content-length": "0",
                }

        sniffer = _Sniffer()
        sniffer.on_request(_FullHeadersRequest(self.FEEDBACK_URL, method="GET"))
        self.assertEqual(sniffer.request["headers"]["cookie"], "sessionid=abc")

    def test_headers_fallback_when_all_headers_absent(self):
        sniffer = _Sniffer()
        sniffer.on_request(
            _FakeRequest(self.FEEDBACK_URL, method="GET",
                         headers={"user-agent": "x"})
        )
        self.assertEqual(sniffer.request["headers"], {"user-agent": "x"})

    def test_stale_reasons_response_cleared_when_submission_request_arrives(self):
        # reasons catalog response arrives while no request is matched yet
        sniffer = _Sniffer()
        reasons_url = "https://www.tiktok.com/node/report/reasons?object_id=1"
        sniffer.on_response(_FakeResponse(reasons_url, 200, '{"reason_code":9101}'))
        self.assertIsNotNone(sniffer.response)
        # submission request then lands: the stale response must be dropped
        sniffer.on_request(_FakeRequest(self.FEEDBACK_URL, method="GET"))
        self.assertIsNotNone(sniffer.request)
        self.assertIsNone(sniffer.response)
        sniffer.on_response(_FakeResponse(self.FEEDBACK_URL, 200, '{"status_code":0}'))
        self.assertEqual(sniffer.response, (200, '{"status_code":0}'))

    def test_feedback_response_kept_when_it_arrives_before_its_request(self):
        # service-worker flag can deliver the response event first
        sniffer = _Sniffer()
        sniffer.on_response(_FakeResponse(self.FEEDBACK_URL, 200, '{"status_code":0}'))
        self.assertEqual(sniffer.response, (200, '{"status_code":0}'))
        sniffer.on_request(_FakeRequest(self.FEEDBACK_URL, method="GET"))
        self.assertIsNotNone(sniffer.request)
        self.assertEqual(sniffer.response, (200, '{"status_code":0}'))

    def test_unrelated_requests_logged_but_not_captured(self):
        sniffer = _Sniffer()
        sniffer.on_request(_FakeRequest("https://x/feed/?offset=0"))
        self.assertIsNone(sniffer.request)
        self.assertEqual(len(sniffer.seen), 1)
        self.assertTrue(sniffer.seen[0].startswith("GET "))
        sniffer.on_request(
            _FakeRequest("https://x/api/user/me/", method="POST", post_data="a=1")
        )
        self.assertIsNone(sniffer.request)
        self.assertEqual(len(sniffer.seen), 2)
        self.assertTrue(sniffer.seen[1].startswith("POST "))

    def test_seen_capped_and_reset_clears_everything(self):
        sniffer = _Sniffer()
        for index in range(60):
            sniffer.on_request(
                _FakeRequest(
                    f"https://x/p/{index}", method="POST", post_data="a=1"
                )
            )
        self.assertLessEqual(len(sniffer.seen), 40)
        sniffer.reset()
        self.assertEqual(sniffer.seen, [])
        self.assertIsNone(sniffer.request)
        self.assertIsNone(sniffer.response)


if __name__ == "__main__":
    unittest.main()
