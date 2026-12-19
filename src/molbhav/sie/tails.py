"""FS43: why do gliner2 and docling have long Serverless tails? Splits each call by concurrency (other calls of the same model in flight),
time since the model's previous call (cold start), and input kind, from the pinned slot-8 usage logs. No model call, no spend.
`python -m molbhav.sie.tails` -> bench/results/fs43-<date>/results.json."""

from __future__ import annotations

import glob
import json
import sys
from datetime import date, datetime
from pathlib import Path

MODELS = ("fastino/gliner2-large-v1", "docling")


def _t(r: dict) -> float:
    return datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%S%z").timestamp()


def pct(xs: list[float], p: float):
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(p * len(s)))], 2) if s else None


def analyse(rows: list[dict], model: str) -> dict:
    xs = sorted((r for r in rows if r.get("model") == model and r.get("serverless") and not r.get("cached")), key=_t)
    for r in xs:  # the log line is written when the call returns: it started latency_s earlier
        r["_end"] = _t(r)
        r["_start"] = r["_end"] - float(r["latency_s"])
    for r in xs:
        r["_conc"] = sum(1 for o in xs if o is not r and o["_start"] < r["_end"] and o["_end"] > r["_start"])
    by_conc: dict[str, list[float]] = {}
    for r in xs:
        k = "alone" if r["_conc"] == 0 else "1-2 others" if r["_conc"] <= 2 else "3+ others"
        by_conc.setdefault(k, []).append(float(r["latency_s"]))
    gaps = []
    last_end = None
    for r in xs:
        gaps.append((r["_start"] - last_end) if last_end is not None else None)
        last_end = max(last_end or 0, r["_end"])
    cold = [float(r["latency_s"]) for r, g in zip(xs, gaps) if g is not None and g > 120]
    warm = [float(r["latency_s"]) for r, g in zip(xs, gaps) if g is not None and g <= 120]
    by_in: dict[str, list[float]] = {}
    for r in xs:
        by_in.setdefault(str(r.get("input")), []).append(float(r["latency_s"]))
    slow = [r for r in xs if float(r["latency_s"]) >= (pct([float(x["latency_s"]) for x in xs], 0.9) or 0)]
    return {
        "n": len(xs), "p50": pct([float(r["latency_s"]) for r in xs], 0.5), "p95": pct([float(r["latency_s"]) for r in xs], 0.95),
        "by_concurrency": {k: {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95)} for k, v in by_conc.items()},
        "after_idle_gt_120s": {"n": len(cold), "p50": pct(cold, 0.5), "p95": pct(cold, 0.95)},
        "after_idle_le_120s": {"n": len(warm), "p50": pct(warm, 0.5), "p95": pct(warm, 0.95)},
        "by_input": {k: {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95)} for k, v in by_in.items()},
        "slowest_decile": {"n": len(slow), "with_3plus_others": sum(1 for r in slow if r["_conc"] >= 3),
                           "after_idle_gt_120s": sum(1 for r, g in zip(xs, gaps) if r in slow and g is not None and g > 120)},
    }


def main(argv: list[str]) -> None:
    rows = []
    for arm in ("final-r2", "final-r3", "gskip-r1", "gskip-r2"):
        for f in glob.glob(f"world/cache/fw30/{arm}/live/*/sie_usage.jsonl"):
            rows += [json.loads(line) for line in open(f)]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    res = {m: analyse(rows, m) for m in MODELS}
    d = Path(f"bench/results/fs43-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
