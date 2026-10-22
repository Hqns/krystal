"""Fetch free proxy candidates from several public sources.

Sources are mixed: checked lists with metadata (monosans, proxifly, GeoNode)
first, then bulk lists (ProxyScrape, proxy-list.download). Everything is
normalised to bare ip:port lines; validation is a separate step because most
free nodes are dead on arrival.

Run: py -3.14 fetch_free_proxies.py [cap]
"""
import re
import sys
from pathlib import Path

import requests

sys.stdout.reconfigure(line_buffering=True, errors="replace")

cap = int(sys.argv[1]) if len(sys.argv) > 1 else 1500

SOURCES: list[tuple[str, str]] = [
    ("monosans-http",
     "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt"),
    ("monosans-socks5",
     "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt"),
    ("proxifly-http",
     "https://cdn.jsdelivr.net/gh/proxifly/free-proxy-list@main/proxies/protocols/http/data.txt"),
    ("geonode",
     "https://proxylist.geonode.com/api/proxy-list?limit=500&page=1&sort_by=lastChecked&sort_type=desc"),
    ("proxyscrape-http",
     "https://api.proxyscrape.com/v4/free-proxy-list/get?request=display_proxies"
     "&protocol=http&proxy_format=ipport&format=text&timeout=5000"),
    ("proxy-list-download-http",
     "https://www.proxy-list.download/api/v1/get?type=http"),
]

PATTERN = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})")

seen: set[str] = set()
ordered: list[str] = []
per_source: dict[str, int] = {}

for name, url in SOURCES:
    if len(ordered) >= cap:
        break
    try:
        response = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
        text = response.text
    except Exception as exc:
        print(f"{name}: fetch failed ({type(exc).__name__})")
        continue
    count = 0
    for match in PATTERN.finditer(text):
        host, port = match.groups()
        if not 0 < int(port) < 65536:
            continue
        entry = f"{host}:{port}"
        if entry in seen:
            continue
        seen.add(entry)
        ordered.append(entry)
        count += 1
        if len(ordered) >= cap:
            break
    per_source[name] = count
    print(f"{name}: +{count} (total {len(ordered)})")

Path("proxies_external.txt").write_text("\n".join(ordered) + "\n", encoding="ascii")
print(f"saved {len(ordered)} unique candidates to proxies_external.txt")
