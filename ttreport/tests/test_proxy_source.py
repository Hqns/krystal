import unittest
from unittest.mock import MagicMock, patch

from ttreport.proxy_source import (
    ProxyPool,
    ProxySourceError,
    fetch_pool,
    fetch_random,
)

CFG = {"api_key": "nex_test", "type": "https", "country": "DE", "pool_size": 10}


def fake_response(status=200, json_data=None, text="", headers=None):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = json_data
    response.text = text
    response.headers = headers or {}
    return response


class FetchPoolTests(unittest.TestCase):
    @patch("ttreport.proxy_source.requests.get")
    def test_builds_request_with_key_and_filters(self, mock_get):
        mock_get.return_value = fake_response(
            json_data={"status": "success", "proxies": [{"ip": "1.2.3.4", "port": "8080"}]},
            headers={"X-Credits-Remaining": "Unlimited"},
        )
        pool = fetch_pool(CFG, timeout=5)
        url = mock_get.call_args.args[0]
        self.assertTrue(url.endswith("/api/proxies"))
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["limit"], 10)
        self.assertEqual(params["format"], "json")
        self.assertEqual(params["type"], "https")
        self.assertEqual(params["country"], "DE")
        self.assertEqual(mock_get.call_args.kwargs["headers"]["X-API-Key"], "nex_test")
        self.assertEqual(mock_get.call_args.kwargs["timeout"], 5)
        self.assertEqual(pool.proxies, ["1.2.3.4:8080"])
        self.assertEqual(pool.credits_remaining, "Unlimited")

    @patch("ttreport.proxy_source.requests.get")
    def test_slices_to_pool_size_even_if_server_overreturns(self, mock_get):
        nodes = [{"ip": f"10.0.0.{i}", "port": "8080"} for i in range(1, 6)]
        mock_get.return_value = fake_response(json_data={"proxies": nodes})
        pool = fetch_pool({**CFG, "pool_size": 2})
        self.assertEqual(len(pool), 2)
        self.assertEqual(pool.proxies[0], "10.0.0.1:8080")

    @patch("ttreport.proxy_source.requests.get")
    def test_dedupes_nodes(self, mock_get):
        nodes = [
            {"ip": "1.1.1.1", "port": "80"},
            {"ip": "1.1.1.1", "port": "80"},
            {"ip": "2.2.2.2", "port": "80"},
        ]
        mock_get.return_value = fake_response(json_data={"proxies": nodes})
        pool = fetch_pool({**CFG, "pool_size": 5})
        self.assertEqual(pool.proxies, ["1.1.1.1:80", "2.2.2.2:80"])

    @patch("ttreport.proxy_source.requests.get")
    def test_http_402_raises_credit_error(self, mock_get):
        mock_get.return_value = fake_response(status=402)
        with self.assertRaises(ProxySourceError) as ctx:
            fetch_pool(CFG)
        self.assertIn("credits", str(ctx.exception).lower())

    @patch("ttreport.proxy_source.requests.get")
    def test_http_500_raises(self, mock_get):
        mock_get.return_value = fake_response(status=503)
        with self.assertRaises(ProxySourceError) as ctx:
            fetch_pool(CFG)
        self.assertIn("503", str(ctx.exception))

    @patch("ttreport.proxy_source.requests.get")
    def test_timeout_raises_source_error(self, mock_get):
        import requests

        mock_get.side_effect = requests.Timeout("timed out")
        with self.assertRaises(ProxySourceError) as ctx:
            fetch_pool(CFG)
        self.assertIn("unreachable", str(ctx.exception))

    @patch("ttreport.proxy_source.requests.get")
    def test_non_json_body_raises(self, mock_get):
        mock_get.return_value = fake_response(text="<html>oops</html>")
        mock_get.return_value.json.side_effect = ValueError("no json")
        with self.assertRaises(ProxySourceError):
            fetch_pool(CFG)

    @patch("ttreport.proxy_source.requests.get")
    def test_missing_proxies_key_raises(self, mock_get):
        mock_get.return_value = fake_response(json_data={"status": "success"})
        with self.assertRaises(ProxySourceError):
            fetch_pool(CFG)

    @patch("ttreport.proxy_source.requests.get")
    def test_empty_pool_raises(self, mock_get):
        mock_get.return_value = fake_response(json_data={"proxies": []})
        with self.assertRaises(ProxySourceError) as ctx:
            fetch_pool(CFG)
        self.assertIn("empty", str(ctx.exception))

    @patch("ttreport.proxy_source.requests.get")
    def test_empty_api_key_never_calls_network(self, mock_get):
        with self.assertRaises(ProxySourceError) as ctx:
            fetch_pool({**CFG, "api_key": ""})
        mock_get.assert_not_called()
        self.assertIn("api_key", str(ctx.exception))


class FetchRandomTests(unittest.TestCase):
    @patch("ttreport.proxy_source.requests.get")
    def test_parses_single_line(self, mock_get):
        mock_get.return_value = fake_response(text="9.9.9.9:3128\n")
        self.assertEqual(fetch_random(CFG), "9.9.9.9:3128")

    @patch("ttreport.proxy_source.requests.get")
    def test_rejects_html_response(self, mock_get):
        mock_get.return_value = fake_response(text="<html>error page</html>")
        with self.assertRaises(ProxySourceError):
            fetch_random(CFG)

    @patch("ttreport.proxy_source.requests.get")
    def test_empty_key_rejected(self, mock_get):
        with self.assertRaises(ProxySourceError):
            fetch_random({**CFG, "api_key": ""})
        mock_get.assert_not_called()


class PoolTests(unittest.TestCase):
    def test_round_robin(self):
        pool = ProxyPool(proxies=["a:1", "b:2"])
        self.assertEqual([pool.next(), pool.next(), pool.next()], ["a:1", "b:2", "a:1"])

    def test_empty_pool_raises(self):
        with self.assertRaises(ProxySourceError):
            ProxyPool(proxies=[]).next()

    def test_browser_server_format(self):
        pool = ProxyPool(proxies=["a:1"])
        self.assertEqual(pool.browser_server(), "http://a:1")


if __name__ == "__main__":
    unittest.main()
