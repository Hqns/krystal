"""NextProxy pool client.

Credit-conscious by design: one pool fetch per run (JSON + limit), never one
call per request. /api/proxies?format=txt was measured to ignore `limit` and
stream the entire ~64k node pool, so txt mode is not used for pool fetches;
/api/random?format=txt exists only as the single-node fallback.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import requests

BASE_URL = "https://nextproxy.site/api"


class ProxySourceError(Exception):
    pass


@dataclass
class ProxyPool:
    proxies: list[str]
    credits_remaining: str = ""
    fetched_at: float = field(default_factory=time.time)
    _index: int = 0

    def __len__(self) -> int:
        return len(self.proxies)

    def next(self) -> str:
        """Round-robin over the pool."""
        if not self.proxies:
            raise ProxySourceError("proxy pool is empty")
        proxy = self.proxies[self._index % len(self.proxies)]
        self._index += 1
        return proxy

    def browser_server(self, proxy: str | None = None) -> str:
        """Playwright --proxy-server form: the pool serves HTTP proxies."""
        return f"http://{proxy or self.next()}"


def _request(url: str, cfg: dict, timeout: int, params: dict | None = None) -> requests.Response:
    api_key = cfg.get("api_key", "")
    if not api_key:
        raise ProxySourceError(
            "nextproxy.api_key is empty; set it in ~/.ttreport/config.json or pass --proxy"
        )
    try:
        response = requests.get(
            url,
            params=params,
            headers={"X-API-Key": api_key},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ProxySourceError(f"NextProxy unreachable: {exc}") from exc
    if response.status_code == 402:
        raise ProxySourceError(
            "NextProxy credits exhausted (HTTP 402); recharge in the Developer Console"
        )
    if response.status_code >= 400:
        raise ProxySourceError(f"NextProxy returned HTTP {response.status_code}")
    return response


def fetch_pool(cfg: dict, timeout: int = 15) -> ProxyPool:
    """One API call for up to pool_size nodes. Never called per-request."""
    params = {
        "limit": int(cfg.get("pool_size", 10)),
        "format": "json",
        "type": cfg.get("type", "https"),
        "country": cfg.get("country") or "all",
    }
    response = _request(f"{BASE_URL}/proxies", cfg, timeout, params)

    try:
        payload = response.json()
    except ValueError as exc:
        raise ProxySourceError(f"NextProxy returned non-JSON body: {exc}") from exc
    nodes = payload.get("proxies") if isinstance(payload, dict) else None
    if not isinstance(nodes, list):
        raise ProxySourceError("NextProxy response has no 'proxies' list")

    pool_size = int(cfg.get("pool_size", 10))
    proxies: list[str] = []
    seen: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict) or "ip" not in node or "port" not in node:
            continue
        entry = f"{node['ip']}:{node['port']}"
        if entry in seen:
            continue
        seen.add(entry)
        proxies.append(entry)
        if len(proxies) >= pool_size:
            break

    if not proxies:
        raise ProxySourceError("NextProxy returned an empty pool for these filters")

    credits = response.headers.get("X-Credits-Remaining", "")
    return ProxyPool(proxies=proxies, credits_remaining=str(credits))


def fetch_random(cfg: dict, timeout: int = 15) -> str:
    """Single-node fallback: one call, one ip:port line."""
    params = {"format": "txt", "type": cfg.get("type", "https"), "country": cfg.get("country") or "all"}
    response = _request(f"{BASE_URL}/random", cfg, timeout, params)
    text = response.text.strip()
    if text.count(":") != 1 or not all(part for part in text.split(":")):
        raise ProxySourceError(f"unexpected /api/random payload: {text[:60]!r}")
    return text
