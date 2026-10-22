"""Run the report CLI through each clean proxy until one gets ACK.

Free nodes die constantly; this rotates through proxies_clean.txt. Success is
ACCEPTED only when the newest audit entry says ACK - an attempt that ended in
UNKNOWN/ERROR rotates to the next node too.

Run: py -3.14 run_proxied.py [target] [reason] [engine]
"""
import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True, errors="replace")

target = sys.argv[1] if len(sys.argv) > 1 else "deemoniq"
reason = sys.argv[2] if len(sys.argv) > 2 else "9007"
engine = sys.argv[3] if len(sys.argv) > 3 else "browser"

nodes = [line.strip() for line in Path("proxies_clean.txt").read_text().splitlines() if line.strip()]
if not nodes:
    raise SystemExit("proxies_clean.txt is empty - run a checker first")
print(f"{len(nodes)} clean nodes; target={target} reason={reason} engine={engine}")

audit = Path("results.jsonl")


def last_classification() -> str:
    try:
        lines = audit.read_text(encoding="utf-8").splitlines()
        return json.loads(lines[-1]).get("classification", "?") if lines else "?"
    except Exception:
        return "?"


for index, node in enumerate(nodes, start=1):
    print(f"\n=== [{index}/{len(nodes)}] {node} ===")
    code = subprocess.call(
        [sys.executable, "-m", "ttreport", "run", "--targets", target,
         "--reason", reason, "--engine", engine, "--proxy", node]
    )
    verdict = last_classification()
    print(f"node {node}: rc={code} classification={verdict}")
    if code == 0 and verdict == "ACK":
        print(f"\nACK via {node}")
        raise SystemExit(0)
    print("rotating to next node")

raise SystemExit(1)
