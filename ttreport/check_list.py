"""Validate a hand-provided proxy list against TikTok.

Probes each host:port as http:// then socks5:// with the tool's own resolver
(anonymous profile fetch). Survivors are browser-validated sequentially: the
logged-in browser must hydrate the profile through the node. Clean nodes are
written to proxies_clean.txt.

Run: py -3.14 check_list.py [file] [username]
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from ttreport.browser import BrowserSession
from ttreport.resolver import ResolveError, resolve_http

sys.stdout.reconfigure(line_buffering=True, errors="replace")

source = sys.argv[1] if len(sys.argv) > 1 else "proxies_custom.txt"
username = sys.argv[2].lstrip("@") if len(sys.argv) > 2 else "deemoniq"

with open(source, encoding="ascii") as fh:
    nodes = [line.strip() for line in fh if line.strip() and not line.startswith("#")]
print(f"nodes to probe: {len(nodes)} ({source})")


def probe(node: str) -> tuple[str, str, str]:
    """Try http first, then socks5; report the scheme that reached TikTok."""
    last = ""
    for scheme in ("http", "socks5"):
        proxy = f"{scheme}://{node}"
        started = time.time()
        try:
            target = resolve_http(username, timeout=10, proxy=proxy)
            if target.resolved:
                return ("LIVE", proxy, f"id={target.user_id} ({time.time() - started:.1f}s)")
            return ("REACHABLE", proxy, f"page, no id ({time.time() - started:.1f}s)")
        except ResolveError as exc:
            text = str(exc)
            if "challenge" in text or "no user data" in text:
                return ("REACHABLE", proxy, f"challenged ({time.time() - started:.1f}s)")
            last = f"{scheme}: ...{text[-220:]}"
            # dead for this scheme; try the next one
        except Exception as exc:
            last = f"{scheme}: {type(exc).__name__}: {str(exc)[-160:]}"
    return ("DEAD", node, last)


alive: list[str] = []
started = time.time()
with ThreadPoolExecutor(max_workers=8) as pool:
    futures = {pool.submit(probe, node): node for node in nodes}
    for future in as_completed(futures):
        kind, proxy, detail = future.result()
        print(f"  {kind:9s} {proxy:28s} {detail}")
        if kind != "DEAD":
            alive.append(proxy)
print(f"stage 1: {len(alive)}/{len(nodes)} reach TikTok ({time.time() - started:.0f}s)")

# --- stage 2: real logged-in browser through each survivor ------------------
clean: list[str] = []
for proxy in alive:
    started = time.time()
    try:
        with BrowserSession(proxy=proxy, notify=lambda _m: None) as session:
            if not session.is_logged_in():
                print(f"  NO-LOGIN {proxy} ({time.time() - started:.0f}s)")
                continue
            target = session.resolve(username)
            if target.resolved:
                clean.append(proxy)
                print(f"  CLEAN    {proxy} id={target.user_id} ({time.time() - started:.0f}s)")
            else:
                print(f"  NO-ID    {proxy} ({time.time() - started:.0f}s)")
    except Exception as exc:
        print(f"  FAIL     {proxy} {str(exc)[:120]} ({time.time() - started:.0f}s)")

print(f"\nclean nodes: {len(clean)}")
with open("proxies_clean.txt", "w", encoding="ascii") as fh:
    fh.write("\n".join(clean) + ("\n" if clean else ""))
if clean:
    print("saved to proxies_clean.txt; run e.g.:")
    print(f"  py -3.14 -m ttreport run --targets {username} --reason 9007 "
          f"--engine auto --proxy {clean[0]}")
