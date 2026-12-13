"""FS38/3 measurement (run in the booked slot; Serverless, ~3 models x N short calls, one at a time): dev Hindi/Marathi supplier
texts translated to English by madlad400-3b-mt, Hy-MT2-1.8B and Gemma-4-31B-it; per model: the share whose translation passes the
code check (numbers identical, GST polarity kept), seconds p50/p95, credits. Output bench/results/translate-<date>/results.json.
`uv run python -m molbhav.sie.translate_eval [--limit 30]`. Adopt a model only if the check passes on at least 90% and p95 fits."""

from __future__ import annotations

import json
import os
import re
import statistics
import sys
from datetime import date
from pathlib import Path


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import extract_latency as E
    from molbhav.sie import translate as T
    from molbhav.sie.llm import GEMMA

    n = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 30
    names = {}
    for f in ("world/catalogue.json", "world/wide/catalogue.json"):
        raw = json.loads(Path(f).read_text())
        for x in (raw.get("items", raw) if isinstance(raw, dict) else raw):
            names[x["sku"]] = x["name"]
    cases = []
    for r in E.dataset(None):
        if not re.search(r"[\u0900-\u097f]", r["text"]):
            continue
        items = [(ln["raw_item"], names[ln["sku"]]) for ln in r["label"] if ln.get("raw_item") and ln.get("sku") in names and ln["raw_item"] in r["text"]]
        cases.append({"id": r["id"], "text": r["text"], "items": items, "facts": r["label"]})
    cases = cases[:n]
    res = {"n": len(cases), "models": {}}
    out_rows: dict[str, list] = {}
    for name, model in (("madlad400-3b-mt", T.MADLAD), ("Hy-MT2-1.8B", T.HY), ("gemma-4-31B-it", GEMMA)):
        rows = []
        for c in cases:
            tr = T.translate(c["text"], "en", model, items=c["items"], facts=c["facts"])
            rows.append({"id": c["id"], "ok": tr.ok, "why": tr.why, "s": tr.seconds, "credits": tr.credits, "text": tr.text})
        out_rows[name] = rows
        s_ = sorted(r["s"] for r in rows)
        res["models"][name] = {"pass_all_checks": sum(r["ok"] for r in rows), "of": len(rows), "p50_s": round(statistics.median(s_), 2), "p95_s": s_[min(len(s_) - 1, int(0.95 * len(s_)))], "credits": sum(r["credits"] or 0 for r in rows), "failures": [{k: r[k] for k in ("id", "why")} for r in rows if not r["ok"]][:8]}
        print(name, {k: v for k, v in res["models"][name].items() if k != "failures"}, flush=True)
    # blind meaning grade: 20 messages, the translations that PASSED the code checks, model names hidden (shuffled labels A/B/C)
    import random

    rng = random.Random(7)
    labels = dict(zip(rng.sample(["A", "B", "C"], 3), out_rows, strict=True))
    blind = []
    for i, c in enumerate(cases[:20]):
        blind.append({"id": c["id"], "source": c["text"], "translations": {lab: next(r["text"] for r in out_rows[m] if r["id"] == c["id"] and r["ok"]) if any(r["id"] == c["id"] and r["ok"] for r in out_rows[m]) else None for lab, m in labels.items()}})
    res["blind_key"] = labels
    d = Path(f"bench/results/translate-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    (d / "blind-20.json").write_text(json.dumps(blind, indent=1, ensure_ascii=False))  # the key stays in results.json: graders read only this file
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
