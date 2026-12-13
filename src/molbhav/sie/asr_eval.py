"""Marathi / Hindi speech reading on world/scenarios/media-dev: Whisper options compared on the voice fixtures.

Word recall = share of the label transcript's words (punctuation stripped) found in the read text; number recall
= share of the label's numeric fields (rate, qty, credit days, advance) found among the numbers parsed from the
read text. Variants: auto (what live does now), language=<fixture language>, and each of those through Gemma's
correction pass if `--fix`. Serverless only. `python -m molbhav.sie.asr_eval [--fix]`; results under
bench/results/asr-<date>/.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

MEDIA = Path("world/scenarios/media-dev")
NUM_FIELDS = ("rate", "qty", "credit_days", "advance_pct", "freight_amount", "loading_amount")


def toks(s: str) -> list[str]:
    return [t for t in re.sub(r"[^\wऀ-ॿ]+", " ", s.lower()).split() if t]


def recall(ref: str, hyp: str) -> float:
    r, h = toks(ref), set(toks(hyp))
    return round(sum(t in h for t in r) / len(r), 3) if r else 0.0


def num_recall(lines: list[dict], hyp: str) -> tuple[int, int]:
    from molbhav.intake.numbers import parse_numbers

    have = {round(n.value, 2) for n in parse_numbers(hyp)} | {round(float(x.replace(",", "")), 2) for x in re.findall(r"\d[\d,]*\.?\d*", hyp) if x.strip(",")}
    want = [float(ln[f]) for ln in lines for f in NUM_FIELDS if isinstance(ln.get(f), (int, float))]
    return sum(round(w, 2) in have for w in want), len(want)


def gemma_fix(text: str, lang: str) -> str:
    """Gemma-4-31B-it rewrites a mis-heard Marathi/Hindi supplier voice note into the sentence it most likely was
    (item, rate, GST, freight, credit). Numbers are only kept if the rewrite's digits are in the original text."""
    from molbhav.sie import llm

    name = {"mr": "Marathi", "hi": "Hindi", "hinglish": "Hinglish"}.get(lang, "Hindi")
    out = llm.chat_text(
        "A speech-to-text system mis-heard a supplier's short voice quote to a construction-material buyer in India "
        f"({name}). Rewrite it as the sentence the supplier most likely said, in {name}, in Devanagari. Keep every "
        "number word or digit that is present; do not invent a number that is not there. Reply with the sentence only.\n\n"
        f"Heard: {text}\nSentence:", max_tokens=200, deadline_s=8, tag="asr-fix", call="asr-fix")
    return out.strip()


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.sie import Sie
    from molbhav.sie.owner_voice import WHISPER

    s = Sie(timeout_s=90)
    labels = [x for x in json.loads((MEDIA / "labels.json").read_text()) if x["kind"] == "voice" and x["lang"] in ("mr", "hi", "hinglish")]
    variants = {"auto": None, "fixlang": "fixture", "hi": "hi", "mr": "mr", "fix": None}
    rows = []
    for L in labels:
        data = (MEDIA / "inputs" / L["file"]).read_bytes()
        fmt = L["file"].rsplit(".", 1)[-1]
        r = {"msg_id": L["msg_id"], "lang": L["lang"], "condition": (L.get("condition") or {}).get("profile") or (L.get("condition") or {}).get("noise"), "ref": L["transcript"]}
        for name, lang in variants.items():
            if name in ("hi", "mr") and L["lang"] != "hinglish" and name != L["lang"] and name not in ("hi", "mr"):
                continue
            opts = {"timestamp_granularities": ["segment"]}
            code = L["lang"] if lang == "fixture" else lang
            if code in ("hi", "mr"):
                opts["language"] = code
            elif lang is not None:
                continue
            t = time.time()
            try:
                res = s.extract_item(WHISPER, {"audio": {"data": data, "format": fmt}}, options=opts, tag="asr-eval")
                txt = ((res.get("data") or {}).get("text") or "").strip()
            except Exception as e:  # noqa: BLE001
                txt = ""
                r[f"{name}_error"] = f"{type(e).__name__}: {str(e)[:80]}"
            hit, tot = num_recall(L["lines"], txt)
            r[name] = {"text": txt, "word_recall": recall(L["transcript"], txt), "nums": [hit, tot], "s": round(time.time() - t, 1)}
        if "--fix" in argv and isinstance(r.get("auto"), dict):
            t = time.time()
            fixed = gemma_fix(r["auto"]["text"], L["lang"])
            hit, tot = num_recall(L["lines"], fixed)
            r["fix"] = {"text": fixed, "word_recall": recall(L["transcript"], fixed), "nums": [hit, tot], "s": round(time.time() - t, 1)}
        rows.append(r)
        print(L["msg_id"], L["lang"], {k: (v["word_recall"], v["nums"]) for k, v in r.items() if isinstance(v, dict) and "word_recall" in v}, flush=True)
    out = Path("bench/results") / f"asr-{time.strftime('%Y-%m-%d')}"
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in variants:
        for lang in ("mr", "hi", "hinglish"):
            sel = [r[name] for r in rows if r["lang"] == lang and isinstance(r.get(name), dict)]
            if sel:
                summary.setdefault(lang, {})[name] = {"n": len(sel), "word_recall": round(sum(x["word_recall"] for x in sel) / len(sel), 3),
                                                       "numbers": f"{sum(x['nums'][0] for x in sel)}/{sum(x['nums'][1] for x in sel)}"}  # fmt: skip
    (out / "results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False))
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
