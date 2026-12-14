"""First reply per thread vs later replies, from the `timings` events of the rehearsal sessions' run.db files (read-only).
Usage: uv run python dev/p95-first-turn/first_vs_later.py [glob] > dev/p95-first-turn/out.txt"""
import glob
import json
import sqlite3
import statistics as st
import sys
from pathlib import Path

pat = sys.argv[1] if len(sys.argv) > 1 else str(Path.home() / ".cache/molbhav/rehearse/*/live-*/run.db")
for p in sorted(glob.glob(pat)):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    first, later = {}, []
    for t, body in c.execute("select thread_id, body from events where kind='timings' order by id"):
        b = json.loads(body)
        if "turn_s" not in b:
            continue
        if t not in first:
            first[t] = b["turn_s"]
        else:
            later.append(b["turn_s"])
    c.close()
    if not first:
        continue
    f = list(first.values())
    print(f"{p.split('/')[-3]}: first n={len(f)} median={st.median(f):.1f}s max={max(f):.1f}s | "
          f"later n={len(later)} median={st.median(later):.1f}s max={max(later):.1f}s" if later else f"{p}: first only")
