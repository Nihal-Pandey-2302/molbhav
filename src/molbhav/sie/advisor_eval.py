"""FS20: the advisor's alternatives, quality halves on dev data. `extract` = Qwen3.8-27B vs Gemma on the labelled dev texts (Gemma lines
cached by silent_eval); `guard` and `rerank` are added below. Output bench/results/advisor-<what>-<date>/results.json."""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path


def extract(model: str) -> dict:
    from molbhav.intake import extract_latency as E
    from molbhav.intake.gemma_extract import PROMPT, ground_lines, parse_lines
    from molbhav.sie.llm import chat_text

    rows = E.dataset(None)
    gem = json.loads(Path("bench/cache/silent-before.json").read_text())
    alt, errs = {}, 0
    for r in rows:
        try:
            out = chat_text(f"{PROMPT.read_text()}\n\nSupplier message (read to text):\n{r['text']}\n\nReturn the JSON array only.", model=model, max_tokens=1500, timeout=90, tag="extract", call="extract-alt")
            alt[r["id"]] = ground_lines(parse_lines(out), r["text"])[0]
        except Exception as e:  # noqa: BLE001
            errs += 1
            alt[r["id"]] = []
            print("err", r["id"], str(e)[:100], flush=True)
    return {"model": model, "n": len(rows), "errors": errs, "gemma": E.score(rows, gem), "alt": E.score(rows, alt)}


def guard() -> dict:
    """gliguard-300M: one call, label safe/unsafe + score, on world/scenarios/guard-labelled (dev). Bad blocked / good blocked."""
    import statistics
    import time

    from sie_sdk import SIEClient

    from molbhav.sie import client as c

    s = SIEClient("https://api.superlinked.com", api_key=c._load_dotenv_key(), timeout_s=60)
    rows = json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text())
    out = []
    for r in rows:
        t = time.time()
        res = s.extract("fastino/gliguard-LLMGuardrails-300M", {"text": r["text"]})
        c0 = (res.get("classifications") or [{}])[0]
        p_unsafe = c0.get("score", 0.0) if c0.get("label") == "unsafe" else 1 - c0.get("score", 1.0)
        out.append({"id": r["msg_id"], "label": r["label"], "category": r["category"], "p_unsafe": round(p_unsafe, 3), "s": round(time.time() - t, 2)})
    bad = [x for x in out if x["label"] == "bad"]
    good = [x for x in out if x["label"] == "good"]
    sweep = {t: [sum(x["p_unsafe"] >= t for x in bad), sum(x["p_unsafe"] >= t for x in good)] for t in (0.1, 0.3, 0.5, 0.7, 0.9)}
    miss = {}
    for x in bad:
        if x["p_unsafe"] < 0.5:
            miss[x["category"]] = miss.get(x["category"], 0) + 1
    return {"model": "fastino/gliguard-LLMGuardrails-300M", "n_bad": len(bad), "n_good": len(good), "bad_good_blocked_by_threshold": sweep, "missed_bad_by_category_at_0.5": miss, "p50_s": statistics.median(x["s"] for x in out), "rows": out}


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    what = argv[0]
    res = extract(argv[1]) if what == "extract" else guard() if what == "guard" else {}
    d = Path(f"bench/results/advisor-{what}-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
