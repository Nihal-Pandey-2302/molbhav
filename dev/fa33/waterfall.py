"""FA33: where a turn's wall time goes. `uv run python dev/fa33/waterfall.py <label> <root> [<root>...]` reads the
`timings` events (with their spans) of every live session under the roots and writes dev/fa33/waterfall-<label>.md:
per span p50/p95 duration and start offset, and the gap (time inside the turn covered by no span)."""
import glob
import json
import sqlite3
import statistics as st
import sys
from pathlib import Path


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, round(q * (len(v) - 1)))] if v else 0.0


def union(spans):
    tot, end = 0.0, -1.0
    for _p, a, b in sorted(spans, key=lambda x: x[1]):
        a = max(a, end)
        if b > a:
            tot += b - a
            end = b
    return tot


def main():
    label, roots = sys.argv[1], sys.argv[2:]
    turns = []
    for r in roots:
        for db in glob.glob(f"{r}/live-*/run.db"):
            c = sqlite3.connect(db)
            for (b,) in c.execute("select body from events where kind='timings'"):
                d = json.loads(b)
                if d.get("spans"):
                    turns.append(d)
    by, start, gaps, tot = {}, {}, [], []
    for t in turns:
        sp = t["spans"]
        tot.append(t["turn_s"])
        gaps.append(max(t["turn_s"] - union(sp), 0.0))
        for p in {x[0] for x in sp}:
            xs = [x for x in sp if x[0] == p]
            by.setdefault(p, []).append(sum(b - a for _p, a, b in xs))
            start.setdefault(p, []).append(min(a for _p, a, _b in xs))
    lines = [f"# FA33 waterfall: {label} ({len(turns)} turns from {len(roots)} root(s))\n",
             f"turn_s p50 {pct(tot, .5):.2f} p95 {pct(tot, .95):.2f}; uncovered gap p50 {pct(gaps, .5):.2f} p95 {pct(gaps, .95):.2f}\n",
             "| span | n | dur p50 s | dur p95 s | starts at p50 s |", "|---|---|---|---|---|"]
    for p in sorted(by, key=lambda k: -pct(by[k], .5)):
        lines.append(f"| {p} | {len(by[p])} | {pct(by[p], .5):.2f} | {pct(by[p], .95):.2f} | {st.median(start[p]):.2f} |")
    out = Path(__file__).with_name(f"waterfall-{label}.md")
    out.write_text("\n".join(lines) + "\n")
    print(out)


if __name__ == "__main__":
    main()
