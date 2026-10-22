import json
import tempfile
import unittest
from pathlib import Path

from ttreport import config


class ValidateTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        self.assertEqual(config.validate(config.default_config()), config.default_config())

    def test_delay_range_order_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"delay_range": [5, 1]})
        self.assertEqual(ctx.exception.field, "delay_range")

    def test_delay_range_fraction_rejected(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"delay_range": [1.5, 4]})

    def test_unknown_key_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"dealy_range": [1, 2]})
        self.assertIn("dealy_range", str(ctx.exception))

    def test_zero_session_cap_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"session_cap": 0})
        self.assertEqual(ctx.exception.field, "session_cap")

    def test_bool_session_cap_rejected(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"session_cap": True})

    def test_non_string_proxy_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"proxy": 12345})
        self.assertEqual(ctx.exception.field, "proxy")

    def test_partial_config_merged_with_defaults(self):
        merged = config.validate({"proxy": "http://u:p@h:1"})
        self.assertEqual(merged["proxy"], "http://u:p@h:1")
        self.assertEqual(merged["session_cap"], config.DEFAULTS["session_cap"])


class LoadSaveTests(unittest.TestCase):
    def test_missing_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nope.json"
            self.assertEqual(config.load(path), config.default_config())

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cfg" / "config.json"
            config.save({"proxy": "http://u:p@h:9999", "delay_range": [3, 6]}, path)
            loaded = config.load(path)
            self.assertEqual(loaded["proxy"], "http://u:p@h:9999")
            self.assertEqual(loaded["delay_range"], [3, 6])
            self.assertEqual(loaded["timeout"], config.DEFAULTS["timeout"])

    def test_invalid_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(config.ConfigError) as ctx:
                config.load(path)
            self.assertIn("invalid JSON", str(ctx.exception))

    def test_non_object_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("[1,2,3]", encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load(path)

    def test_saved_file_is_valid_json_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config.save(config.default_config(), path)
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(payload, dict)


class NextProxyTests(unittest.TestCase):
    def test_partial_nextproxy_deep_merges(self):
        merged = config.validate({"nextproxy": {"api_key": "nex_x"}})
        self.assertEqual(merged["nextproxy"]["api_key"], "nex_x")
        self.assertEqual(merged["nextproxy"]["type"], "https")
        self.assertEqual(merged["nextproxy"]["pool_size"], 10)

    def test_unknown_subkey_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"nextproxy": {"dealy": 1}})
        self.assertEqual(ctx.exception.field, "nextproxy.dealy")

    def test_bad_type_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"nextproxy": {"type": "http5"}})
        self.assertEqual(ctx.exception.field, "nextproxy.type")

    def test_pool_size_bounds(self):
        for bad in (0, 2501, True, "10"):
            with self.assertRaises(config.ConfigError):
                config.validate({"nextproxy": {"pool_size": bad}})

    def test_country_format(self):
        self.assertEqual(config.validate({"nextproxy": {"country": "de"}})["nextproxy"]["country"], "de")
        for bad in ("USA", 42):
            with self.assertRaises(config.ConfigError):
                config.validate({"nextproxy": {"country": bad}})

    def test_non_dict_nextproxy_rejected(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.validate({"nextproxy": "nex_live_key"})
        self.assertEqual(ctx.exception.field, "nextproxy")

    def test_default_config_is_isolated_copy(self):
        first = config.default_config()
        first["nextproxy"]["api_key"] = "mutated"
        self.assertEqual(config.DEFAULTS["nextproxy"]["api_key"], "")


if __name__ == "__main__":
    unittest.main()
