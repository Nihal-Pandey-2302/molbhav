"""Count Serverless-chat fallbacks in the SIE usage lines an arm wrote (coord's infra rule, 2026-12-17: an arm whose share of
fallback-guarded messages is materially above the pilots' is re-run, not scored).

    python -m molbhav.eval.guard_fallbacks <sie_usage.jsonl> <first line number (1-based)> <out.txt> [<last line>]

Reads the lines from the first line on (the arm's own; the file is appended to, the caller notes its length before the arm).
For every call kind that has a Serverless chat path (guard, intent, screen, extract-cascade): calls, calls with a `fallback`
reason, and the reasons bucketed (HTTP 503, timeout, no key, stop reached, other)."""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

CALLS = ("guard", "intent", "screen", "extract-cascade")


def bucket(reason: str) -> str:
    r = reason.lower()
    if "503" in r:
        return "http_503"
    if "timeout" in r or "timed out" in r:
        return "timeout"
    if "no sie_api_key" in r:
        return "no_key"
    if "stop" in r and "reached" in r:
        return "stop_reached"
    return "other"


def count(lines: list[str]) -> dict:
    tot: collections.Counter = collections.Counter()
    fb: collections.Counter = collections.Counter()
    why: dict[str, collections.Counter] = {c: collections.Counter() for c in CALLS}
    for ln in lines:
        try:
            d = json.loads(ln)
        except json.JSONDecodeError:
            continue
        c = d.get("call")
        if c not in CALLS:
            continue
        tot[c] += 1
        if d.get("fallback"):
            fb[c] += 1
            why[c][bucket(str(d["fallback"]))] += 1
    return {c: {"calls": tot[c], "fallback": fb[c], "why": dict(why[c])} for c in CALLS}


def report(usage: Path, first: int, last: int | None = None) -> str:
    lines = usage.read_text().splitlines()[first - 1 : last]
    res = count(lines)
    out = [f"# Serverless chat fallbacks in {usage.name}, lines {first} to {last or len(lines) + first - 1}", ""]
    for c, v in res.items():
        share = f"{100 * v['fallback'] / v['calls']:.1f}%" if v["calls"] else "n/a"
        out.append(f"- {c}: {v['calls']} calls, {v['fallback']} with a fallback ({share}); reasons {v['why'] or 'none'}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    a = sys.argv[1:]
    Path(a[2]).write_text(report(Path(a[0]), int(a[1]), int(a[3]) if len(a) > 3 else None))
