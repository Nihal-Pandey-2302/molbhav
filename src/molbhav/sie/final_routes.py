"""FS36: per-call waits, errors and credits on the final routes, from the usage logs of world's pinned slot-8 runs
(world/cache/fw30/{final-r2,final-r3,gskip-r1,gskip-r2}/live/*/sie_usage.jsonl). `python -m molbhav.sie.final_routes` writes
bench/results/fs36-<date>/{results.json,SUMMARY.md}. No model call, no spend."""

from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ARMS = ("final-r2", "final-r3", "gskip-r1", "gskip-r2")
USD_PER_CREDIT = 0.00001


def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(p * len(s)))], 3)  # the judge driver's percentile


def load(root: str = "world/cache/fw30") -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for arm in ARMS:
        rows, sessions = [], 0
        for f in sorted(glob.glob(f"{root}/{arm}/live/*/sie_usage.jsonl")):
            sessions += 1
            for line in open(f):  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                r["_run"] = os.path.basename(os.path.dirname(f))
                rows.append(r)
        out[arm] = {"rows": rows, "sessions": sessions}  # type: ignore[assignment]
    return out


def summarise(data: dict) -> dict:
    res: dict = {"arms": {}, "by_call": {}, "errors": {}}
    tot_credits = 0.0
    sessions = 0
    by = defaultdict(lambda: {"lat": [], "credits": 0.0, "n": 0, "serverless": 0, "lock": []})
    errs: Counter = Counter()
    for arm, d in data.items():
        rows = d["rows"]
        c = sum(float(r.get("credits_debited") or 0) for r in rows)
        res["arms"][arm] = {"sessions": d["sessions"], "calls": len(rows), "credits": round(c, 1), "usd": round(c * USD_PER_CREDIT, 4)}
        tot_credits += c
        sessions += d["sessions"]
        for r in rows:
            k = f"{r.get('call')} | {str(r.get('model'))[:42]} | {'serverless' if r.get('serverless') else 'local'}"
            b = by[k]
            b["n"] += 1
            if not r.get("cached"):
                b["lat"].append(float(r.get("latency_s") or 0))
            b["credits"] += float(r.get("credits_debited") or 0)
            b["serverless"] += bool(r.get("serverless"))
            if r.get("lock_wait_s") is not None:
                b["lock"].append(float(r["lock_wait_s"]))
            fb = str(r.get("fallback") or "")
            for code in re.findall(r"\b(429|503|502|504|timeout|Timeout|LocalHeavyRefused|ChatUnavailable)\b", fb):
                errs[(k, code)] += 1
    for k, b in sorted(by.items(), key=lambda kv: -kv[1]["credits"]):
        res["by_call"][k] = {"n": b["n"], "p50": pct(b["lat"], 0.5), "p90": pct(b["lat"], 0.9), "p95": pct(b["lat"], 0.95),
                             "max": round(max(b["lat"]), 3) if b["lat"] else None, "credits": round(b["credits"], 1),
                             "lock_wait_p90": pct(b["lock"], 0.9) if b["lock"] else None}
    res["errors"] = {f"{k[0]} :: {k[1]}": v for k, v in errs.items()}
    res["total"] = {"sessions": sessions, "credits": round(tot_credits, 1), "usd": round(tot_credits * USD_PER_CREDIT, 4),
                    "credits_per_session": round(tot_credits / sessions, 1) if sessions else None}
    return res


def main(argv: list[str]) -> None:
    d = Path(f"bench/results/fs36-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    res = summarise(load())
    (d / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res["total"]), json.dumps(res["errors"]))
    for k, v in list(res["by_call"].items())[:14]:
        print(k, v)


if __name__ == "__main__":
    main(sys.argv[1:])
