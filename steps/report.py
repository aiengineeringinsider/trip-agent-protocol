"""Read the trace: what was slow, what failed, and what did it cost?

    python -m steps.report
"""
import json
from collections import defaultdict

from tracing import FILE

rows = [json.loads(line) for line in FILE.read_text().splitlines()]
groups = defaultdict(list)
for row in rows:
    groups[(row["kind"], row["name"])].append(row)
print(f"{len({r['run'] for r in rows})} runs\n")
print(f"{'':28}{'calls':>6}{'failed':>8}{'median':>9}{'slowest':>9}")
for (kind, name), group in sorted(groups.items()):
    times = sorted(r["ms"] for r in group)
    failed = sum(not r["ok"] for r in group)
    print(f"{kind + ' ' + name:28}{len(group):6}{failed:8}"
          f"{times[len(times) // 2] / 1000:8.1f}s{times[-1] / 1000:8.1f}s")
sent = sum(r.get("sent", 0) for r in rows)
written = sum(r.get("written", 0) for r in rows)
print(f"\n{sent} tokens in, {written} tokens out")
