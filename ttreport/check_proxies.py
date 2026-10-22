"""Mass-sample NextProxy nodes and keep only ones TikTok actually serves.

Pulls several pages of nodes (credits are unlimited on this key), samples the
lowest-latency candidates, validates them in parallel with the tool's own
resolver (a node is CLEAN only if TikTok returns the real profile page - no
challenge/captcha, no ban). Writes clean nodes to proxies_clean.txt.

Run: py -3.14 check_proxies.py [username] [candidates] [clean_target]
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from ttreport.config import load
from ttreport.resolver import ResolveError, resolve_http

sys.stdout.reconfigure(line_buffering=True, errors="replace")

API = "https://nextproxy.site/api/proxies"
username = sys.argv[1].lstrip("@") if len(sys.argv) > 1 else "deemoniq"
max_candidates = int(sys.argv[2]) if len(sys.argv) > 2 else 150
clean_target = int(sys.argv[3]) if len(sys.argv) > 3 else 6

config = load()
api_key = config["nextproxy"]["api_key"]

# --- pull candidate nodes, cheapest latency first -------------------------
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
        payload = r.json()
    except Exception as exc:
        print(f"page {page} fetch failed: {exc}")
        break
    batch = payload.get("proxies") or []
    if not batch:
        break
    nodes.extend(batch)
    page += 1

nodes = [n for n in nodes if n.get("status") == "active" and not n.get("isProOnly")]
nodes.sort(key=lambda n: int(n.get("latency") or 9999))
nodes = nodes[:max_candidates]
print(f"candidates: {len(nodes)} (from {page - 1} pages, latency-sorted)")

# --- parallel validation ---------------------------------------------------
def check(node: dict) -> tuple[str, str, str]:
    proxy = f"http://{node['ip']}:{node['port']}"
    started = time.time()
    try:
        target = resolve_http(username, timeout=8, proxy=proxy)
        elapsed = time.time() - started
        if target.resolved:
            return ("CLEAN", proxy, f"{node.get('countryName', '?')} id={target.user_id} ({elapsed:.1f}s)")
        return ("NO-ID", proxy, f"page loaded, no user data ({elapsed:.1f}s)")
    except ResolveError as exc:
        return ("BLOCKED", proxy, f"{exc} ({time.time() - started:.1f}s)")
    except Exception as exc:
        return ("FAIL", proxy, f"{type(exc).__name__}: {exc}")

clean: list[str] = []
counts: dict[str, int] = {}
reasons: dict[str, int] = {}


def categorise(detail: str) -> str:
    low = detail.lower()
    for marker, label in (
        ("timed out", "timeout (dead node)"),
        ("actively refused", "refused (dead node)"),
        ("407", "proxy auth required"),
        ("challenge", "TikTok challenge page"),
        ("captcha", "TikTok captcha"),
        ("no user data", "empty profile page"),
        ("http 4", "HTTP 4xx"),
        ("http 5", "HTTP 5xx"),
    ):
        if marker in low:
            return label
    return "other: " + detail[:60]
started = time.time()
with ThreadPoolExecutor(max_workers=16) as pool:
    futures = {pool.submit(check, node): node for node in nodes}
    for future in as_completed(futures):
        verdict, proxy, detail = future.result()
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict == "CLEAN":
            clean.append(proxy)
            print(f"  CLEAN   {proxy}  {detail}")
        else:
            label = categorise(detail)
            reasons[label] = reasons.get(label, 0) + 1
        if len(clean) >= clean_target:
            break

print(f"\ndone in {time.time() - started:.0f}s  verdicts: {counts}")
for label, count in sorted(reasons.items(), key=lambda item: -item[1]):
    print(f"  {count:4d}  {label}")
print(f"clean: {len(clean)}")
with open("proxies_clean.txt", "w", encoding="ascii") as fh:
    fh.write("\n".join(clean) + ("\n" if clean else ""))
if clean:
    print("saved to proxies_clean.txt; run e.g.:")
    print(f"  py -3.14 -m ttreport run --targets {username} --reason 9007 "
          f"--engine auto --proxy {clean[0]}")
