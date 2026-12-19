"""Offline check of the frontier-fallback rule (no model call, no spend). eval's cascade rows hold `pred_today` (the frontier's
lines after grounding: a field it could not ground is None) and `pred_sie` (SIE's own reading, with spans). The rule: a field the
frontier left empty is filled from SIE's line only when SIE's value carries a span of its own field (evidence in the text) and
the frontier did not hold a different value. Rescores both with eval's scorer. `python -m molbhav.intake.fallback_offline [results.jsonl]`
-> bench/results/fallback-offline-<date>/{results.json,SUMMARY.md}."""

from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from molbhav.eval.extraction import FIELDS, load_labels, score_input

# categorical fields only: filling a number (rate, qty, loading) from the other reader was wrong 7 of 9 times offline (misread voice and photo figures)
FILL_FIELDS = ("freight", "gst_included", "gst_rate")
SRC = "bench/results/cascade-eval-final-2026-12-14/results.jsonl"


def fill(today: list[dict], sie: list[dict]) -> tuple[list[dict], list[tuple[str, str, object]]]:
    out = copy.deepcopy(today)
    changed: list[tuple[str, str, object]] = []
    for i, ln in enumerate(out):
        s = sie[i] if i < len(sie) else None
        if s is None:
            continue
        for f in FILL_FIELDS:
            if ln.get(f) is None and s.get(f) is not None and f in (s.get("spans") or {}):
                ln[f] = s[f]
                changed.append((ln.get("quote_line_id", str(i)), f, s[f]))
    return out, changed


def tally(scores: list[dict]) -> tuple[int, int]:
    right = total = 0
    for sc in scores:
        for f, vs in sc["fields"].items():  # noqa: PERF102 CI lint: behaviour-neutral, 2026-12-19
            right += sum(v == "right" for v in vs)
            total += len(vs)
    return right, total


def main(argv: list[str]) -> None:
    src = argv[0] if argv else SRC
    rows = [json.loads(line) for line in open(src)]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    labels = {it.input_id: it for it in load_labels()}
    before, after, changes, verdicts = [], [], [], Counter()
    for r in rows:
        it = labels.get(r["input_id"])
        if it is None or r.get("error"):
            continue
        today, sie = r["pred_today"], r["pred_sie"]
        new, ch = fill(today, sie)
        b, a = score_input(today, it), score_input(new, it)
        before.append(b)
        after.append(a)
        for qid, f, v in ch:
            changes.append({"input_id": r["input_id"], "line": qid, "field": f, "value": v})
        for f in FIELDS:  # per field: did the fill turn a wrong/missed verdict right, or a right one wrong?
            for vb, va in zip(b["fields"].get(f, []), a["fields"].get(f, []), strict=False):
                if vb != va:
                    verdicts[f"{vb}->{va}"] += 1
    rb, tb = tally(before)
    ra, ta = tally(after)
    res = {"inputs": len(before), "before": {"right": rb, "total": tb, "pct": round(100 * rb / tb, 2)},
           "after": {"right": ra, "total": ta, "pct": round(100 * ra / ta, 2)},
           "fields_changed": len(changes), "verdict_changes": dict(verdicts),
           "by_field": dict(Counter(c["field"] for c in changes)), "changes": changes[:60]}
    d = Path(f"bench/results/fallback-offline-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "changes"}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
