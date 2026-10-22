"""Stage 2: browser-validate reachable NextProxy nodes.

Pre-filter (parallel, fast): drop dead/auth nodes via anonymous profile fetch.
Then, sequentially, launch the real logged-in browser through each reachable
node and resolve the profile: a node is CLEAN only if the browser hydrates the
profile (proves the proxy carries TikTok traffic end to end). Writes clean
nodes to proxies_clean.txt.

Run: py -3.14 check_browsers.py [username] [candidates]
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from ttreport.browser import BrowserSession
from ttreport.config import load
from ttreport.resolver import ResolveError, resolve_http

sys.stdout.reconfigure(line_buffering=True, errors="replace")

API = "https://nextproxy.site/api/proxies"
username = sys.argv[1].lstrip("@") if len(sys.argv) > 1 else "deemoniq"
max_candidates = int(sys.argv[2]) if len(sys.argv) > 2 else 300

config = load()
api_key = config["nextproxy"]["api_key"]

# --- candidate nodes, latency first ----------------------------------------
nodes: list[dict] = []
page = 1
while len(nodes) < max_candidates and page <= 6:
    try:
        r = requests.get(
            API,
            params={"limit": 100, "page": page, "format": "json", "type": "https", "country": "all"},
            headers={"X-API-Key": api_key},
            timeout=15,
        )
        batch = (r.json() or {}).get("proxies") or []
    except Exception as exc:
        print(f"page {page} fetch failed: {exc}")
        break
    if not batch:
        break
    nodes.extend(batch)
    page += 1

nodes = [n for n in nodes if n.get("status") == "active" and not n.get("isProOnly")]
nodes.sort(key=lambda n: int(n.get("latency") or 9999))
nodes = nodes[:max_candidates]
print(f"candidates: {len(nodes)}")

# --- stage 1: fast anonymous reachability pre-filter ------------------------
def probe(node: dict) -> tuple[str, str] | None:
    proxy = f"http://{node['ip']}:{node['port']}"
    try:
        resolve_http(username, timeout=8, proxy=proxy)
        return ("LIVE", proxy)  # even anonymous fetch worked
    except ResolveError as exc:
        text = str(exc)
        if "challenge" in text or "no user data" in text:
            return ("REACHABLE", proxy)  # node reaches TikTok, IP challenged
        return None  # dead / auth / net error
    except Exception:
        return None

reachable: list[str] = []
started = time.time()
with ThreadPoolExecutor(max_workers=16) as pool:
    futures = [pool.submit(probe, node) for node in nodes]
    for future in as_completed(futures):
        result = future.result()
        if result:
            kind, proxy = result
            reachable.append(proxy)
            if kind == "LIVE":
                print(f"  LIVE (anonymous ok) {proxy}")
print(f"stage 1: {len(reachable)} reachable of {len(nodes)} ({time.time() - started:.0f}s)")

# --- stage 2: real browser through each reachable node ----------------------
clean: list[str] = []
for proxy in reachable:
    if len(clean) >= 6:
        break
    started = time.time()
    try:
        with BrowserSession(proxy=proxy, notify=lambda _m: None) as session:
            if not session.is_logged_in():
                print(f"  NO-LOGIN {proxy}  ({time.time() - started:.0f}s)")
                continue
            target = session.resolve(username)
            if target.resolved:
                clean.append(proxy)
                print(f"  CLEAN   {proxy}  browser resolved id={target.user_id} ({time.time() - started:.0f}s)")
            else:
                print(f"  NO-ID   {proxy}  ({time.time() - started:.0f}s)")
    except Exception as exc:
        print(f"  FAIL    {proxy}  {exc} ({time.time() - started:.0f}s)")

print(f"\nclean browser nodes: {len(clean)}")
with open("proxies_clean.txt", "w", encoding="ascii") as fh:
    fh.write("\n".join(clean) + ("\n" if clean else ""))
if clean:
    print("saved to proxies_clean.txt; run e.g.:")
    print(f"  py -3.14 -m ttreport run --targets {username} --reason 9007 "
          f"--engine auto --proxy {clean[0]}")
