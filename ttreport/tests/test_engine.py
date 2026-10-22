import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ttreport import engine
from ttreport.config import default_config
from ttreport.proxy_source import ProxyPool, ProxySourceError
from ttreport.replay import ReplayResult, Template
from ttreport.resolver import ResolveError, Target

TEMPLATE = Template(
    method="POST",
    url="https://www.tiktok.com/api/report/item/?object_id=olduser&reason=90013"
    "&device_id=123&msToken=abc",
    headers={"Cookie": "sessionid=x", "Content-Type": "application/x-www-form-urlencoded"},
    body="object_id=olduser&reason=90013",
    captured_at="0",
    source_target="olduser",
)

TARGET = Target(username="someone", user_id="7000000000000000000", sec_uid="MS4wLjABxxx")


def ack():
    return ReplayResult(200, '{"status_code":0,"status_msg":""}', None, 5, "curl_cffi")


def reject():
    return ReplayResult(200, '{"status_code":0,"status_msg":"url doesn\'t match"}', None, 5, "curl_cffi")


def captcha():
    return ReplayResult(200, '{"status_msg":"please complete the captcha"}', None, 5, "curl_cffi")


def collect():
    rows = []
    return rows, rows.append


class DryRunTests(unittest.TestCase):
    @patch("ttreport.engine.BrowserSession")
    @patch("ttreport.engine.replay_send")
    @patch("ttreport.engine.resolve_http")
    def test_resolves_without_submitting(self, mock_resolve, mock_send, mock_browser):
        mock_resolve.return_value = TARGET
        rows, render = collect()
        with tempfile.TemporaryDirectory() as tmp:
            summary = engine.run(
                engine.RunOptions(
                    targets=["someone"],
                    reason_code=9007,
                    dry_run=True,
                    audit_path=Path(tmp) / "audit.jsonl",
                ),
                default_config(),
                notify=lambda _m: None,
                render=render,
            )
        self.assertTrue(summary.dry_run)
        self.assertEqual(summary.counts, {"RESOLVED": 1})
        self.assertEqual(summary.attempts, 0)
        self.assertEqual(summary.stopped_reason, "dry run; nothing submitted")
        mock_send.assert_not_called()
        mock_browser.assert_not_called()
        self.assertEqual(rows[0]["classification"], "RESOLVED")
        self.assertIn("id=7000000000000000000", rows[0]["detail"])

    @patch("ttreport.engine.resolve_http")
    def test_failed_resolution_counts_failed(self, mock_resolve):
        mock_resolve.side_effect = ResolveError("account may not exist")
        with tempfile.TemporaryDirectory() as tmp:
            summary = engine.run(
                engine.RunOptions(
                    targets=["ghost"],
                    reason_code=9007,
                    dry_run=True,
                    audit_path=Path(tmp) / "audit.jsonl",
                ),
                default_config(),
                notify=lambda _m: None,
            )
        self.assertEqual(summary.counts, {"FAILED": 1})

    @patch("ttreport.engine.resolve_http")
    def test_dry_run_passes_static_proxy_and_spends_no_credits(self, mock_resolve):
        mock_resolve.return_value = TARGET
        config = default_config()
        config["proxy"] = "http://1.1.1.1:8080"
        messages = []
        with tempfile.TemporaryDirectory() as tmp:
            summary = engine.run(
                engine.RunOptions(
                    targets=["someone"],
                    reason_code=9007,
                    dry_run=True,
                    audit_path=Path(tmp) / "audit.jsonl",
                ),
                config,
                notify=messages.append,
            )
        self.assertEqual(summary.counts, {"RESOLVED": 1})
        mock_resolve.assert_called_once_with(
            "someone", timeout=15, proxy="http://1.1.1.1:8080"
        )
        self.assertTrue(any("configured proxy" in m for m in messages))
        # The pool fetcher must never be reached during a dry run.
        self.assertFalse(any("NextProxy pool" in m for m in messages))


class ResolveProxyTests(unittest.TestCase):
    def test_override_wins_without_fetching(self):
        with patch("ttreport.engine.fetch_pool") as mock_fetch:
            proxy, pool = engine.resolve_proxy(
                default_config(), "http://9.9.9.9:8080", lambda _m: None
            )
        self.assertEqual(proxy, "http://9.9.9.9:8080")
        self.assertIsNone(pool)
        mock_fetch.assert_not_called()

    def test_config_proxy_used_without_fetching(self):
        config = default_config()
        config["proxy"] = "http://1.1.1.1:3128"
        with patch("ttreport.engine.fetch_pool") as mock_fetch:
            proxy, pool = engine.resolve_proxy(config, "", lambda _m: None)
        self.assertEqual(proxy, "http://1.1.1.1:3128")
        self.assertIsNone(pool)
        mock_fetch.assert_not_called()

    def test_nextproxy_pool_fetched_once(self):
        config = default_config()
        config["nextproxy"]["api_key"] = "nex_test"
        messages = []
        with patch(
            "ttreport.engine.fetch_pool",
            return_value=ProxyPool(proxies=["1.2.3.4:80", "5.6.7.8:80"]),
        ) as mock_fetch:
            proxy, pool = engine.resolve_proxy(config, "", messages.append)
        self.assertEqual(proxy, "")
        self.assertEqual(len(pool), 2)
        mock_fetch.assert_called_once()
        self.assertTrue(any("pool: 2 nodes" in m for m in messages))

    def test_fetch_failure_falls_back_to_direct(self):
        config = default_config()
        config["nextproxy"]["api_key"] = "nex_test"
        messages = []
        with patch(
            "ttreport.engine.fetch_pool",
            side_effect=ProxySourceError("credits exhausted (HTTP 402)"),
        ):
            proxy, pool = engine.resolve_proxy(config, "", messages.append)
        self.assertEqual(proxy, "")
        self.assertIsNone(pool)
        self.assertTrue(any("continuing with direct" in m for m in messages))

    def test_no_proxy_configured_notifies_operator(self):
        messages = []
        proxy, pool = engine.resolve_proxy(default_config(), "", messages.append)
        self.assertEqual((proxy, pool), ("", None))
        self.assertTrue(any("No proxy configured" in m for m in messages))

    def test_direct_sentinel_forces_no_proxy(self):
        config = default_config()
        config["nextproxy"]["api_key"] = "nex_test"
        messages = []
        with patch("ttreport.engine.fetch_pool") as mock_fetch:
            proxy, pool = engine.resolve_proxy(config, "direct", messages.append)
            self.assertEqual((proxy, pool), ("", None))
            config["proxy"] = "DIRECT"
            proxy, pool = engine.resolve_proxy(config, "", messages.append)
            self.assertEqual((proxy, pool), ("", None))
        mock_fetch.assert_not_called()
        self.assertTrue(any("own IP" in m for m in messages))


class ReplayLoopTests(unittest.TestCase):
    def _run(self, result_factory, targets=None, pause=None):
        rows, render = collect()
        tmp = tempfile.mkdtemp()
        with patch("ttreport.engine.time.sleep"), patch(
            "ttreport.engine.load_template", return_value=TEMPLATE
        ), patch("ttreport.engine.resolve_http", return_value=TARGET), patch(
            "ttreport.engine.replay_send", side_effect=lambda *a, **k: result_factory()
        ) as mock_send:
            summary = engine.run(
                engine.RunOptions(
                    targets=targets or ["someone"],
                    reason_code=9007,
                    audit_path=Path(tmp) / "audit.jsonl",
                ),
                default_config(),
                notify=lambda _m: None,
                render=render,
                pause=pause or (lambda _m: None),
            )
        return summary, rows, Path(tmp) / "audit.jsonl", mock_send

    def test_ack_counted_and_audited(self):
        summary, rows, audit_path, mock_send = self._run(ack)
        self.assertEqual(summary.engine_used, "replay")
        self.assertEqual(summary.attempts, 1)
        self.assertEqual(summary.counts, {"ACK": 1})
        self.assertEqual(summary.stopped_reason, "all targets processed")
        self.assertEqual(len(rows), 1)
        self.assertIn("replay", rows[0]["engine"])
        mock_send.assert_called_once()
        lines = audit_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["classification"], "ACK")
        self.assertEqual(record["reason_code"], 9007)
        self.assertEqual(record["http_status"], 200)

    def test_three_consecutive_rejects_stop_the_run(self):
        summary, _rows, _audit, mock_send = self._run(
            reject, targets=["a", "b", "c", "d"]
        )
        self.assertEqual(summary.counts, {"REJECT": 3})
        self.assertEqual(summary.attempts, 3)
        self.assertIn("consecutive rejections", summary.stopped_reason)
        self.assertEqual(mock_send.call_count, 3)

    def test_captcha_stops_replay_and_skips_pause(self):
        pause_calls = []
        summary, _rows, _audit, _send = self._run(
            captcha, pause=pause_calls.append
        )
        self.assertEqual(summary.counts, {"CAPTCHA": 1})
        self.assertIn("captcha", summary.stopped_reason.lower())
        self.assertEqual(pause_calls, [])

    def test_delay_sleeps_between_targets_only(self):
        with patch("ttreport.engine.time.sleep") as mock_sleep:
            rows, render = collect()
            with patch("ttreport.engine.load_template", return_value=TEMPLATE), patch(
                "ttreport.engine.resolve_http", return_value=TARGET
            ), patch("ttreport.engine.replay_send", return_value=ack()):
                engine.run(
                    engine.RunOptions(
                        targets=["a", "b"],
                        reason_code=9007,
                        delay_range=(2, 3),
                        audit_path=Path(tempfile.mkdtemp()) / "audit.jsonl",
                    ),
                    default_config(),
                    notify=lambda _m: None,
                    render=render,
                )
        mock_sleep.assert_called_once()
        slept = mock_sleep.call_args.args[0]
        self.assertGreaterEqual(slept, 2)
        self.assertLessEqual(slept, 3)


if __name__ == "__main__":
    unittest.main()
