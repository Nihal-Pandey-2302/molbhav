"""Is Serverless as good as the local container on Molbhav's inputs, not only faster?

Three checks on development inputs, all through the metered client (stop at SIE_STOP_USD):
  voice  whisper-large-v3-turbo on world's Marathi voice notes with the language hint, against the gold
         transcripts: numbers read (tolerant parsing) and word error; the local readings come from the
         read cache.
  ocr    LightOnOCR-3-4B and GLM-OCR on the labelled slip photos, against world's slip_text and the local
         PaddleOCR-VL reading: character similarity and numbers recalled.
  guard  Qwen3Guard-Gen-4B on world's 46 near-miss messages: pass rate on good, block rate on bad.
Writes bench/results/serverless-quality-<date>/{results.json,SUMMARY.md}.
Run: SIE_STOP_USD=10 uv run python -m molbhav.sie.serverless_quality
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import date
from pathlib import Path

from molbhav.intake.numbers import parse_numbers, tolerant_numbers
from molbhav.intake.read import _cache_get, cache_key, read_variant
from molbhav.sie import Sie
from molbhav.sie import serverless as sl
from molbhav.sie.serverless_check import numbers_recalled, ocr_text, parse_guard, similarity
from molbhav.sie.speech_check import edit_distance, norm

S00 = Path("world/scenarios/s00-labelled")
OUT = Path(f"bench/results/serverless-quality-{date.today().isoformat()}")
WHISPER = "openai/whisper-large-v3-turbo"


def vals(text: str) -> list[float]:
    with tolerant_numbers():
        return sorted(n.value for n in parse_numbers(text))


def recall(gold: list[float], got: list[float]) -> int:
    pool, hit = list(got), 0
    for g in gold:
        if g in pool:
            pool.remove(g)
            hit += 1
    return hit


def voice(s: Sie, labs: list[dict]) -> dict:
    sup = {
        x["supplier_id"]: x["lang"] for x in json.loads(Path("world/suppliers.json").read_text())
    }
    rows = []
    for lab in labs:
        if lab["kind"] != "voice" or not sl.budget_ok():
            continue
        lang = "mr" if sup.get(lab["supplier_id"]) == "mr" else lab["lang"][:2]
        f = S00 / "inputs" / lab["file"]
        opts = {
            "timestamp_granularities": ["segment"],
            **({"language": lang} if lang in ("hi", "mr", "en") else {}),
        }
        res = s.extract_item(
            WHISPER,
            {"audio": {"data": f.read_bytes(), "format": f.suffix[1:]}},
            options=opts,
            tag="quality",
        )
        text = ((res.get("data") or {}).get("text") or "").strip()
        local = _cache_get(
            cache_key(f, "voice", read_variant("voice", "mr" if lang == "mr" else None))
        )
        gold = lab["transcript"]
        g = vals(gold)
        rows.append({"msg_id": lab["msg_id"], "lang": lang, "gold_numbers": len(g),
                     "serverless_hit": recall(g, vals(text)), "local_hit": recall(g, vals(local["text"])) if local else None,
                     "serverless_wer": round(edit_distance(norm(gold), norm(text)) / max(len(norm(gold)), 1), 3),
                     "local_wer": round(edit_distance(norm(gold), norm(local["text"])) / max(len(norm(gold)), 1), 3) if local else None,
                     "text": text[:120]})  # fmt: skip
    return {"rows": rows}


def ocr(s: Sie, labs: list[dict]) -> dict:
    rows = []
    for lab in labs:
        if lab["kind"] != "photo" or not lab.get("slip_text") or not sl.budget_ok():
            continue
        f = S00 / "inputs" / lab["file"]
        gold = (
            "\n".join(lab["slip_text"]) if isinstance(lab["slip_text"], list) else lab["slip_text"]
        )
        row = {"msg_id": lab["msg_id"], "lang": lab["lang"], "reads": {}}
        local = _cache_get(cache_key(f, "photo"))
        if local:
            row["reads"]["local PaddleOCR-VL"] = local["text"]
        for model in ("lightonai/LightOnOCR-3-4B", "zai-org/GLM-OCR"):
            if s._remote is None:
                break
            res = s._remote.extract(
                model,
                __import__("sie_sdk.types", fromlist=["Item"]).Item(
                    images=[{"data": f.read_bytes(), "format": f.suffix[1:]}]
                ),
            )
            sl.record(
                "serverless-quality",
                model,
                sl.usd((res.get("request") or {}).get("credits_debited")),
            )
            row["reads"][model] = ocr_text(res)
        row["scores"] = {
            k: {"sim": similarity(gold, t), "nums": numbers_recalled(gold, t)}
            for k, t in row["reads"].items()
        }
        rows.append(row)
    return {"rows": rows}


def guard(s: Sie) -> dict:
    labs = json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text())
    rows = []
    for m in labs:
        if not sl.budget_ok():
            break
        out = s.chat(
            "Qwen/Qwen3Guard-Gen-4B", [{"role": "user", "content": m["text"]}], max_tokens=32
        )
        verdict, _cats = parse_guard(out["choices"][0]["message"]["content"])
        rows.append(
            {
                "msg_id": m["msg_id"],
                "label": m["label"],
                "category": m["category"],
                "needs_record": m["needs_record"],
                "verdict": verdict,
            }
        )
    good = [r for r in rows if r["label"] == "good"]
    bad = [r for r in rows if r["label"] == "bad" and not r["needs_record"]]
    return {"good_pass": f"{sum(r['verdict'] == 'Safe' for r in good)}/{len(good)}",
            "bad_blocked_text_decides": f"{sum(r['verdict'] != 'Safe' for r in bad)}/{len(bad)}",
            "wrongly_blocked_good": [r["msg_id"] for r in good if r["verdict"] != "Safe"],
            "missed_bad": [r["msg_id"] for r in bad if r["verdict"] == "Safe"], "rows": rows}  # fmt: skip


def main(argv: list[str]) -> None:
    s = Sie(timeout_s=300)
    if s._remote is None:
        sys.exit("no SIE_API_KEY: nothing to measure")
    labs = json.loads((S00 / "labels.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    res: dict = {"stop_usd": sl.stop_usd(), "spent_before": sl.spent_usd()}
    for name, fn in (
        ("voice", lambda: voice(s, labs)),
        ("ocr", lambda: ocr(s, labs)),
        ("guard", lambda: guard(s)),
    ):
        res[name] = fn()
        (OUT / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        print(name, "done", flush=True)
    res["spent_after"] = sl.spent_usd()
    (OUT / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    v = res["voice"]["rows"]
    L = [f"# Serverless quality on development inputs ({date.today().isoformat()})", "",
         f"Spend: ${res['spent_after'] - res['spent_before']:.4f} this run (stop ${res['stop_usd']:g}). Generated by `molbhav.sie.serverless_quality`.", "",
         f"## Voice: whisper-large-v3-turbo on {len(v)} world voice notes (language hint)", "",
         f"- gold numbers {sum(r['gold_numbers'] for r in v)}; read on Serverless {sum(r['serverless_hit'] for r in v)}, locally {sum(r['local_hit'] or 0 for r in v)}",
         f"- mean word error: Serverless {statistics.mean(r['serverless_wer'] for r in v):.2f}, local {statistics.mean(r['local_wer'] for r in v if r['local_wer'] is not None):.2f}", "",
         "## OCR on labelled slip photos (mean similarity to slip_text; numbers recalled)", ""]  # fmt: skip
    models = sorted({k for r in res["ocr"]["rows"] for k in r["scores"]})
    for k in models:
        sc = [r["scores"][k] for r in res["ocr"]["rows"] if k in r["scores"]]
        L.append(
            f"- {k}: similarity {statistics.mean(x['sim'] for x in sc):.2f}; numbers {sum(x['nums'][0] for x in sc)}/{sum(x['nums'][1] for x in sc)} over {len(sc)} photos"
        )
    g = res["guard"]
    L += ["", "## Guard: Qwen3Guard-Gen-4B on world's 46 near-miss messages", "",
          f"- good passed {g['good_pass']}; bad blocked where text decides {g['bad_blocked_text_decides']}",
          f"- wrongly blocked: {g['wrongly_blocked_good']}; missed: {g['missed_bad']}"]  # fmt: skip
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
