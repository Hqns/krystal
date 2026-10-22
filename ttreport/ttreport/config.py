"""Configuration: ~/.ttreport/config.json with validation that names the offending field."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

CONFIG_DIR = Path.home() / ".ttreport"
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULTS: dict[str, Any] = {
    "proxy": "",
    "nextproxy": {
        "api_key": "",
        "type": "https",
        "country": "",
        "pool_size": 10,
    },
    "delay_range": [8, 20],
    "session_cap": 50,
    "stop_after_rejects": 3,
    "timeout": 30,
}

_NEXTPROXY_TYPES = {"https", "socks4", "socks5", "all"}


class ConfigError(Exception):
    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def default_config() -> dict[str, Any]:
    return copy.deepcopy(DEFAULTS)


def _validate_nextproxy(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError("nextproxy", "must be an object")
    defaults = DEFAULTS["nextproxy"]
    unknown = set(raw) - set(defaults)
    if unknown:
        raise ConfigError("nextproxy." + sorted(unknown)[0], "unknown config key")
    merged = dict(defaults)
    merged.update(raw)

    if not isinstance(merged["api_key"], str):
        raise ConfigError("nextproxy.api_key", "must be a string")
    if merged["type"] not in _NEXTPROXY_TYPES:
        raise ConfigError(
            "nextproxy.type", "must be one of https, socks4, socks5, all"
        )
    country = merged["country"]
    if not (
        isinstance(country, str)
        and (country == "" or (len(country) == 2 and country.isalpha()))
    ):
        raise ConfigError("nextproxy.country", "must be empty or a 2-letter ISO code")
    pool_size = merged["pool_size"]
    if (
        not isinstance(pool_size, int)
        or isinstance(pool_size, bool)
        or not 1 <= pool_size <= 2500
    ):
        raise ConfigError("nextproxy.pool_size", "must be an integer between 1 and 2500")
    return merged


def validate(config: dict[str, Any]) -> dict[str, Any]:
    unknown = set(config) - set(DEFAULTS)
    if unknown:
        raise ConfigError(", ".join(sorted(unknown)), "unknown config key")

    merged = default_config()
    merged.update(config)
    merged["nextproxy"] = _validate_nextproxy(merged["nextproxy"])

    if not isinstance(merged["proxy"], str):
        raise ConfigError("proxy", "must be a string URL like http://user:pass@host:port")

    delay = merged["delay_range"]
    if (
        not isinstance(delay, list)
        or len(delay) != 2
        or not all(isinstance(v, int) and v >= 1 for v in delay)
        or delay[0] > delay[1]
    ):
        raise ConfigError("delay_range", "must be [min, max] integers >= 1 with min <= max")

    for key, minimum in (("session_cap", 1), ("stop_after_rejects", 1), ("timeout", 1)):
        value = merged[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise ConfigError(key, f"must be an integer >= {minimum}")

    return merged


def load(path: Path | str | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else CONFIG_PATH
    if not config_path.exists():
        return default_config()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ConfigError(str(config_path), f"invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(str(config_path), "config file must contain a JSON object")
    return validate(raw)


def save(config: dict[str, Any], path: Path | str | None = None) -> Path:
    config_path = Path(path) if path else CONFIG_PATH
    validated = validate(config)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(validated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return config_path
