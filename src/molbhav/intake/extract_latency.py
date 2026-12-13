"""FS23: Gemma extract latency and quality, before/after. Variants of the extract call (prompt, max_tokens) on the labelled
dev texts: field and rate accuracy against the labels, then turn times solo and with 3 calls at once (p50, p95).
Output: bench/results/extract-latency-<date>-<tag>/results.json. Run: uv run python -m molbhav.intake.extract_latency --tag t
Dev inputs only (labelled s00/media-dev texts already read by the SIE read step; no hold-out)."""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

FIELDS = ("rate", "rate_unit", "qty", "gst_included", "gst_rate", "freight", "freight_amount", "loading_amount", "advance_pct", "credit_days")
VARIANTS = {
    "baseline": {"prompt": "bench/prompts/baseline_extract.txt", "max_tokens": 1500},
    "compact": {"prompt": "src/molbhav/intake/prompts/extract_compact.txt", "max_tokens": 700},
}


def dataset(limit: int | None) -> list[dict]:
    rows = []
    for p in ("bench/results/fs19-2026-12-13-afterfull/results.json",):
        for r in json.loads(Path(p).read_text()):
            if r.get("label") and r.get("text"):
                rows.append({"id": r["file"].split("/")[-1], "text": r["text"], "label": r["label"]})
    md = json.loads(Path("bench/results/media-dev-2026-12-13/results.json").read_text())["rows"]
    for r in md:
        if r.get("label") and r.get("text") and r["kind"] != "voice":
            rows.append({"id": r["id"], "text": r["text"], "label": r["label"] if isinstance(r["label"], list) else [r["label"]]})
    for f in sorted(Path("world/scenarios/s00-labelled/inputs").glob("*.txt")):
        lab = {x["msg_id"]: x for x in json.loads(Path("world/scenarios/s00-labelled/labels.json").read_text())}.get(f.stem)
        if lab and lab.get("lines"):
            rows.append({"id": f.stem, "text": f.read_text(), "label": lab["lines"]})
    return rows[:limit] if limit else rows


def call(variant: str, text: str):
    from molbhav.intake.gemma_extract import ground_lines, parse_lines
    from molbhav.sie.llm import chat_text

    v = VARIANTS[variant]
    prompt = f"{Path(v['prompt']).read_text()}\n\nSupplier message (read to text):\n{text}\n\nReturn the JSON array only."
    t0 = time.time()
    out = chat_text(prompt, max_tokens=v["max_tokens"], timeout=60, tag="extract", call="extract")
    dt = time.time() - t0
    lines, _ = ground_lines(parse_lines(out), text)
    return lines, dt


def score(rows: list[dict], preds: dict[str, list[dict]]) -> dict:
    ok = tot = rok = rtot = 0
    miss: dict[str, int] = {}
    for r in rows:
        got = preds.get(r["id"]) or []
        for L in r["label"]:
            g = next((x for x in got if x.get("rate") == L.get("rate")), got[0] if got else {})
            for f in FIELDS:
                if L.get(f) is None and f not in ("rate",):
                    continue
                tot += 1
                good = g.get(f) == L.get(f)
                ok += good
                if not good:
                    miss[f] = miss.get(f, 0) + 1
                if f == "rate":
                    rtot += 1
                    rok += good
    return {"fields": round(ok / tot, 4), "rates": round(rok / rtot, 4), "n_fields": tot, "n_rates": rtot, "wrong_by_field": miss}


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 2)


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else "run"
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    variants = argv[argv.index("--variants") + 1].split(",") if "--variants" in argv else list(VARIANTS)
    rows = dataset(limit)
    res = {"n_inputs": len(rows), "variants": {}}
    for v in variants:
        preds, solo = {}, []
        for r in rows:
            lines, dt = call(v, r["text"])
            preds[r["id"]] = lines
            solo.append(dt)
        three = []
        for k in range(0, min(len(rows), 30) - 2, 3):  # 3 replies at once
            with ThreadPoolExecutor(3) as ex:
                three += list(ex.map(lambda r, v=v: call(v, r["text"])[1], rows[k : k + 3]))
        res["variants"][v] = {"quality": score(rows, preds), "solo_s": {"p50": pct(solo, 0.5), "p95": pct(solo, 0.95)}, "three_at_once_s": {"p50": pct(three, 0.5), "p95": pct(three, 0.95), "n": len(three)}}
        print(v, json.dumps(res["variants"][v]), flush=True)
    d = Path(f"bench/results/extract-latency-{date.today().isoformat()}-{tag}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
