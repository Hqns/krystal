"""Validate candidate proxies with a cookie-authenticated TikTok fetch.

This mirrors what the replay engine actually does: a logged-in profile fetch
through the node. A node is CLEAN if TikTok returns the real profile (no
challenge page). Clean nodes (with scheme) are merged into proxies_clean.txt.

Run: py -3.14 check_cookie_nodes.py [file] [username] [workers]
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ttreport.replay import load_template
from ttreport.resolver import ResolveError, resolve_http

sys.stdout.reconfigure(line_buffering=True, errors="replace")

source = sys.argv[1] if len(sys.argv) > 1 else "proxies_external.txt"
username = sys.argv[2].lstrip("@") if len(sys.argv) > 2 else "deemoniq"
workers = int(sys.argv[3]) if len(sys.argv) > 3 else 24

template = load_template()
cookie = ""
for name, value in template.headers.items():
    if name.lower() == "cookie":
        cookie = value
        break
if not cookie:
    raise SystemExit("template has no cookie; capture one with `ttreport capture` first")

nodes = [line.strip() for line in Path(source).read_text().splitlines()
         if line.strip() and not line.startswith("#")]
print(f"nodes: {len(nodes)} ({source}), cookie: {'yes' if cookie else 'no'}")


def probe(node: str) -> tuple[str | None, str]:
    if "://" in node:
        schemes = [node.split("://", 1)[0]]
        hostport = node.split("://", 1)[1]
    else:
        schemes = ["http", "socks5"]
        hostport = node
    last = ""
    for scheme in schemes:
        proxy = f"{scheme}://{hostport}"
        try:
            target = resolve_http(username, timeout=8, proxy=proxy, cookies=cookie)
            if target.resolved:
                return proxy, f"id={target.user_id}"
            return None, "page without ids"
        except ResolveError as exc:
            last = str(exc)[-120:]
            if "challenge" in last:
                return None, "challenged"
        except Exception as exc:
            last = f"{type(exc).__name__}: {str(exc)[-90:]}"
    return None, last


clean: list[str] = []
counts: dict[str, int] = {}
started = time.time()
with ThreadPoolExecutor(max_workers=workers) as pool:
    futures = {pool.submit(probe, node): node for node in nodes}
    for future in as_completed(futures):
        proxy, detail = future.result()
        if proxy:
            clean.append(proxy)
            print(f"  CLEAN {proxy}  {detail}")
        else:
            key = detail.split(":")[0][:40]
            counts[key] = counts.get(key, 0) + 1

print(f"\ndone in {time.time() - started:.0f}s: {len(clean)} clean of {len(nodes)}")
print("failures:", dict(sorted(counts.items(), key=lambda item: -item[1])[:8]))

merged: list[str] = []
existing = Path("proxies_clean.txt")
if existing.exists():
    merged = [line.strip() for line in existing.read_text().splitlines() if line.strip()]
for proxy in clean:
    if proxy not in merged:
        merged.append(proxy)
existing.write_text("\n".join(merged) + ("\n" if merged else ""), encoding="ascii")
print(f"proxies_clean.txt now has {len(merged)} nodes")
