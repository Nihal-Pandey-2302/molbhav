"""FS44: docling latency and overlap during a drill window, from bench/sie_usage.jsonl (one row per call, `ts` = when it was logged,
i.e. at the end of the call; start = ts - latency_s). Docling rows with step == "read" are reads of a PDF; step None are the background
evidence prefetch. Reports p50/p95/max latency per class and route, how many prefetch calls overlapped a read (any model) in time, and
the count of error/429/503 lines in the given log files. `python -m molbhav.sie.fs44_measure --since ISO --until ISO [--log F ...]`"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(q * len(s)))], 2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--log", action="append", default=[])
    ap.add_argument("--usage", action="append", default=[], help="sie_usage.jsonl files (default bench/sie_usage.jsonl); a drill's live dirs each have their own")
    ap.add_argument("--out", default="bench/results/fs44-measure-2026-12-14")
    a = ap.parse_args()
    lo, hi = datetime.fromisoformat(a.since), datetime.fromisoformat(a.until)
    rows = []
    for f in a.usage or ["bench/sie_usage.jsonl"]:
        for line in open(f):  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
            r = json.loads(line)
            t = datetime.fromisoformat(r["ts"])
            if lo <= t <= hi and not r.get("cached"):
                r["end"] = t.timestamp()
                r["start"] = r["end"] - float(r.get("latency_s") or 0)
                rows.append(r)
    dl = [r for r in rows if "docling" in str(r.get("model"))]
    pre = [r for r in dl if r.get("step") != "read"]
    reads = [r for r in rows if r.get("step") == "read"]
    over = sum(1 for p in pre if any(r["start"] < p["end"] and p["start"] < r["end"] for r in reads))
    res: dict = {"window": [a.since, a.until], "uncached_calls": len(rows), "docling_calls": len(dl),
                 "prefetch_calls": len(pre), "prefetch_overlapping_a_read": over}
    for name, grp in (("prefetch", pre), ("pdf_read", [r for r in dl if r.get("step") == "read"])):
        for route in (True, False):
            g = [float(r["latency_s"]) for r in grp if bool(r.get("serverless")) is route and r.get("latency_s") is not None]
            res[f"{name}_{'serverless' if route else 'local'}"] = {"n": len(g), "p50": pct(g, .5), "p95": pct(g, .95), "max": max(g) if g else None}
    pat = re.compile(r"\b(429|503|scale[- ]?out|rate.?limit|overloaded|too many requests)\b", re.IGNORECASE)
    res["log_hits"] = {str(p): len([ln for ln in Path(p).read_text(errors="replace").splitlines() if pat.search(ln)]) for p in a.log}
    d = Path(a.out)
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
