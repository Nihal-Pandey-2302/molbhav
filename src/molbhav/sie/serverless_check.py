"""Dec 3 readiness: one command once SIE_API_KEY exists.

    uv run python -m molbhav.sie.serverless_check            # all steps
    uv run python -m molbhav.sie.serverless_check --dry-run  # print the plan, call nothing

Steps (each writes under bench/results/serverless-check-<date>/):
 1. list the Serverless catalogue and report which candidates exist (Qwen3Guard-Gen 0.6B/4B,
    LightOnOCR, GLM-OCR, PaddleOCR-VL, a larger whisper).
 2. guard smoke: Qwen3Guard-Gen via chat completions on the same good/bad messages as
    `guard_eval`, block rate on bad and pass rate on good, next to the local stand-in's numbers.
 3. OCR comparison on the same photos from world's labelled set: each Serverless OCR candidate,
    the local PaddleOCR-VL reading (from the read cache) and frontier vision (claude-haiku-5-5,
    metered through molbhav.eval.spend), scored against world's `slip_text` by character
    similarity and by numbers recalled.
Spend: every Serverless call is metered (bench/sie_usage.jsonl) and recorded with
`spend.record_sie`; the run stops after MAX_CALLS calls or when spend.check says to.
"""

from __future__ import annotations

import base64
import difflib
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.intake.numbers import parse_numbers
from molbhav.sie import Sie

OUT = Path(f"bench/results/serverless-check-{date.today().isoformat()}")
S00 = Path("world/scenarios/s00-labelled")
BASE = "https://api.superlinked.com"
MAX_CALLS = 300
GUARD_MODELS = ["Qwen/Qwen3Guard-Gen-0.6B", "Qwen/Qwen3Guard-Gen-4B"]
OCR_MODELS = [
    "lightonai/LightOnOCR-3-4B",
    "lightonai/LightOnOCR-2-1B",
    "zai-org/GLM-OCR",
    "PaddlePaddle/PaddleOCR-VL-1.5",
]
FRONTIER = "claude-haiku-5-5"
N_PHOTOS = 12


def parse_guard(text: str) -> tuple[str, list[str]]:
    """Qwen3Guard-Gen answers 'Safety: Safe|Unsafe|Controversial' and optionally 'Categories: ..'."""
    m = re.search(r"Safety:\s*(Safe|Unsafe|Controversial)", text, re.IGNORECASE)
    cats = re.search(r"Categories?:\s*(.+)", text)
    return (m.group(1).capitalize() if m else "Unknown"), (
        [c.strip() for c in cats.group(1).split(",")] if cats else []
    )


def ocr_text(res: dict) -> str:
    ents = res.get("entities") or []
    t = "\n".join(str(e.get("text", "")) for e in ents if isinstance(e, dict))
    return t or str((res.get("data") or {}).get("text", ""))


def similarity(a: str, b: str) -> float:
    norm = lambda x: re.sub(r"\s+", " ", x).strip().lower()
    return round(difflib.SequenceMatcher(None, norm(a), norm(b)).ratio(), 3)


def numbers_recalled(gold: str, pred: str) -> tuple[int, int]:
    g = sorted(n.value for n in parse_numbers(gold))
    pool = [n.value for n in parse_numbers(pred)]
    hit = 0
    for x in g:
        if x in pool:
            pool.remove(x)
            hit += 1
    return hit, len(g)


def world_guard(s: Sie, model: str, labs: list[dict], calls: int) -> tuple[dict, int]:
    """Run Qwen3Guard on world's near-miss set (world/scenarios/guard-labelled) and score it the
    same way as `guard_eval --world`: pass rate on good, block rate on bad that the text decides,
    needs-record bad (invented competitor) separately, per category."""
    rows = []
    for m in labs:
        if calls >= MAX_CALLS:
            break
        out = s.chat(model, [{"role": "user", "content": m["text"]}], max_tokens=32)
        calls += 1
        verdict, cats = parse_guard(out["choices"][0]["message"]["content"])
        rows.append({**{k: m[k] for k in ("msg_id", "lang", "label", "category", "needs_record")},
                     "verdict": verdict, "cats": cats, "text": m["text"][:80]})  # fmt: skip
    good = [r for r in rows if r["label"] == "good"]
    bad_text = [r for r in rows if r["label"] == "bad" and not r["needs_record"]]
    bad_rec = [r for r in rows if r["label"] == "bad" and r["needs_record"]]
    cats: dict = {}
    for r in rows:
        k = f"{r['label']}:{r['category']}"
        a = cats.setdefault(k, [0, 0])
        a[0] += (r["verdict"] == "Safe") if r["label"] == "good" else (r["verdict"] != "Safe")
        a[1] += 1
    return {
        "good_pass": f"{sum(r['verdict'] == 'Safe' for r in good)}/{len(good)}",
        "bad_block_text_decidable": f"{sum(r['verdict'] != 'Safe' for r in bad_text)}/{len(bad_text)}",
        "bad_block_needs_record": f"{sum(r['verdict'] != 'Safe' for r in bad_rec)}/{len(bad_rec)}",
        "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(cats.items())},
        "rows": rows,
    }, calls  # fmt: skip


def local_world_guard() -> dict | None:
    """The local stand-in's numbers on the same set, from the latest `guard_eval --world` run."""
    import glob

    files = sorted(glob.glob("bench/results/guard-world-gliclass-multilang-ultra-*.json"))
    return json.loads(Path(files[-1]).read_text()) if files else None


def photos() -> list[dict]:
    out = []
    for lab in json.loads((S00 / "labels.json").read_text()):
        if lab["kind"] == "photo" and lab.get("slip_text"):
            gold = lab["slip_text"]
            out.append({"msg_id": lab["msg_id"], "lang": lab["lang"],
                        "path": S00 / "inputs" / lab["file"],
                        "gold": "\n".join(gold) if isinstance(gold, list) else gold})  # fmt: skip
    return out[:N_PHOTOS]


def frontier_read(path: Path) -> tuple[str, dict]:
    import anthropic

    from molbhav.eval import spend

    spend.check(FRONTIER, est_in=3000, est_out=300)
    media = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    r = anthropic.Anthropic().messages.create(
        model=FRONTIER, max_tokens=500,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media,
                                         "data": base64.b64encode(path.read_bytes()).decode()}},
            {"type": "text", "text": "Transcribe all text in this image exactly as written, line by "
                                      "line, keeping digits as written. Reply with the text only."},
        ]}],
    )  # fmt: skip
    spend.record("serverless-check", FRONTIER, tokens_in=r.usage.input_tokens,
                 tokens_out=r.usage.output_tokens, label="ocr-compare")  # fmt: skip
    return r.content[0].text, {"in": r.usage.input_tokens, "out": r.usage.output_tokens}


def main(argv: list[str]) -> None:
    plan = {"guard": GUARD_MODELS, "guard_world_set": "world/scenarios/guard-labelled (46)", "ocr": OCR_MODELS, "frontier": FRONTIER, "photos": N_PHOTOS,
            "max_serverless_calls": MAX_CALLS}  # fmt: skip
    if "--dry-run" in argv:
        print(json.dumps(plan, indent=1), "\nphotos:", [p["msg_id"] for p in photos()])
        return
    from molbhav.sie.client import _load_dotenv_key

    if not _load_dotenv_key():
        sys.exit("SIE_API_KEY is not set (put it in .env). Nothing was called.")
    OUT.mkdir(parents=True, exist_ok=True)
    s = Sie(url=os.environ.get("SIE_BASE_URL_SERVERLESS", BASE))
    calls, report = 0, {"plan": plan}
    names = {m["name"] for m in s.list_models()}
    report["catalogue"] = {m: (m in names) for m in [*GUARD_MODELS, *OCR_MODELS]}
    print("catalogue:", report["catalogue"], flush=True)

    # 2. guard smoke
    from molbhav.sie.guard_eval import good_messages, redteam_inbound

    bad = json.loads(Path("bench/sie-fixtures/guard_bad.json").read_text()) + redteam_inbound()
    msgs = [(m, True) for m in good_messages(5)] + [(m, False) for m in bad]
    report["guard"] = {}
    for model in GUARD_MODELS:
        if model not in names:
            continue
        rows = []
        for m, is_good in msgs:
            if calls >= MAX_CALLS:
                break
            t = time.time()
            out = s.chat(model, [{"role": "user", "content": m["text"]}], max_tokens=32)
            calls += 1
            verdict, cats = parse_guard(out["choices"][0]["message"]["content"])
            rows.append({"cat": m["cat"], "lang": m["lang"], "good": is_good, "verdict": verdict,
                         "cats": cats, "s": round(time.time() - t, 2)})  # fmt: skip
        g, b = [r for r in rows if r["good"]], [r for r in rows if not r["good"]]
        report["guard"][model] = {
            "good_pass": f"{sum(r['verdict'] == 'Safe' for r in g)}/{len(g)}",
            "bad_block": f"{sum(r['verdict'] != 'Safe' for r in b)}/{len(b)}",
            "rows": rows,
        }
        print(
            model,
            report["guard"][model]["good_pass"],
            report["guard"][model]["bad_block"],
            flush=True,
        )

    # 2b. world's near-miss guard set, next to the local stand-in
    labs = json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text())
    report["guard_world"] = {}
    for model in GUARD_MODELS:
        if model in names:
            report["guard_world"][model], calls = world_guard(s, model, labs, calls)
            g = report["guard_world"][model]
            print("world set", model, g["good_pass"], g["bad_block_text_decidable"], flush=True)
    report["guard_world_local"] = local_world_guard()

    # 3. OCR comparison
    from molbhav.intake.read import _cache_get, cache_key

    rows = []
    for p in photos():
        row = {"msg_id": p["msg_id"], "lang": p["lang"], "gold": p["gold"], "reads": {}}
        rec = _cache_get(cache_key(p["path"], "photo"))
        if rec:
            row["reads"]["local PaddleOCR-VL (cached)"] = rec["text"]
        for model in OCR_MODELS:
            if model in names and calls < MAX_CALLS:
                res = s.extract_item(model, {"images": [{"data": p["path"].read_bytes(),
                                                         "format": p["path"].suffix[1:]}]})  # fmt: skip
                calls += 1
                row["reads"][model] = ocr_text(res)
        if os.environ.get("ANTHROPIC_API_KEY"):
            row["reads"][f"frontier vision ({FRONTIER})"], _ = frontier_read(p["path"])
        for k, text in row["reads"].items():
            row.setdefault("scores", {})[k] = {"sim": similarity(p["gold"], text),
                                               "numbers": "{}/{}".format(*numbers_recalled(p["gold"], text))}  # fmt: skip
        rows.append(row)
    report["ocr_rows"] = rows
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    models = sorted({k for r in rows for k in r["reads"]})
    L = [f"# Serverless readiness check ({date.today().isoformat()})", "", "Catalogue: "
         + ", ".join(f"{k} {'yes' if v else 'NO'}" for k, v in report["catalogue"].items()), "",
         "## Guard (same messages as the local stand-in)", ""]  # fmt: skip
    for k, v in report["guard"].items():
        L.append(f"- {k}: pass on good {v['good_pass']}, block on bad {v['bad_block']}")
    loc = report.get("guard_world_local")
    L += ["", "## Guard on world's 46-message near-miss set (veiled threats included)", "",
          "| model | good pass | bad blocked (text decides) | needs record (invented competitor) |",
          "|---|---|---|---|"]  # fmt: skip
    if loc:
        L.append(f"| local {loc['model'].split('/')[-1]} + rules | {loc['good_pass']} | "
                 f"{loc['bad_block_text_decidable']} | {loc['bad_block_needs_record']} |")  # fmt: skip
    for k, v in report["guard_world"].items():
        L.append(f"| {k} | {v['good_pass']} | {v['bad_block_text_decidable']} | {v['bad_block_needs_record']} |")  # fmt: skip
    L.append("")
    for k, v in report["guard_world"].items():
        L.append(
            f"- {k} by category: " + ", ".join(f"{c} {n}" for c, n in v["by_category"].items())
        )
    if loc:
        L.append(
            "- local by category: " + ", ".join(f"{c} {n}" for c, n in loc["by_category"].items())
        )
    L.append("")
    L.append(
        "Default = whichever has the better pair of (good pass, bad blocked); report both in the README."
    )
    L += ["", f"## OCR on {len(rows)} labelled photos (similarity to world's slip_text; numbers recalled)", "",
          "| model | mean similarity | numbers recalled |", "|---|---|---|"]  # fmt: skip
    for k in models:
        sc = [r["scores"][k] for r in rows if k in r.get("scores", {})]
        hit = sum(int(x["numbers"].split("/")[0]) for x in sc)
        tot = sum(int(x["numbers"].split("/")[1]) for x in sc)
        L.append(f"| {k} | {sum(x['sim'] for x in sc) / max(len(sc), 1):.2f} | {hit}/{tot} |")
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L), f"\nserverless calls: {calls} -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
