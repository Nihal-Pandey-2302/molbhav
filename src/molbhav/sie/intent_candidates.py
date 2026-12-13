"""Is there an SIE model that reads reply intent better than gliclass-multilang-ultra on our 72 labelled replies?

All candidates run on SIE Serverless (metered, SIE_STOP_USD stop; the local container is not used). Same
items, same label set, same thread-state rule as `molbhav.intake.intent_eval`:
  classifiers (extract with labels): GLiNER2.5-Decide, DeBERTa-v3-large zero-shot, gliclass-instruct-large
  chat models: Qwen3.5-4B, Qwen3.8-27B-FP8, gemma-4-31B-it (prompted with the six intents and whether the
  buyer has already pushed on price)
Reports accuracy per candidate, per intent and per language, median latency and credits spent.
Writes bench/results/intent-candidates-<date>/{results.json,SUMMARY.md}.
Run: SIE_STOP_USD=10 uv run python -m molbhav.sie.intent_candidates
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx
from sie_sdk import SIEClient
from sie_sdk.types import Item

from molbhav.intake.intent import LABELS
from molbhav.sie import serverless as sl
from molbhav.sie.client import _credits, _load_dotenv_key

OUT = Path(f"bench/results/intent-candidates-{date.today().isoformat()}")
INTENTS = ["quote", "counter", "accept", "refuse", "question", "other"]
CLASSIFIERS = [
    "fastino/GLiNER2.5-Decide",
    "MoritzLaurer/deberta-v3-large-zeroshot-v2.0",
    "knowledgator/gliclass-instruct-large-v1.0",
]
CHAT = [
    "Qwen/Qwen3.5-4B",
    "Qwen/Qwen3.8-27B-FP8",
    "google/gemma-4-31B-it:h100-96k-hires-out8k-no-spec",
]  # gemma is listed only with a profile
MIN_SCORE = 0.35


def prompt(text: str, negotiating: bool) -> str:
    state = (
        "The buyer has already pushed for a lower price or made an offer in this thread."
        if negotiating
        else "This is the supplier's first reply to the buyer's enquiry."
    )
    return (
        "A supplier replied to a buyer on WhatsApp (Hindi, Marathi, Hinglish or English). Classify what the reply is doing "
        "as exactly one word of: quote (gives a price), counter (counter-offers on price or terms after the buyer pushed), "
        "accept (accepts the deal), refuse (refuses or cannot supply), question (asks a question), other (greeting or unrelated).\n"
        f"{state}\nReply: {text}\nAnswer with the one word only."
    )


def main() -> None:
    key = _load_dotenv_key()
    if not key:
        sys.exit("SIE_API_KEY is not set")
    sdk = SIEClient(sl.SERVERLESS_URL, api_key=key, timeout_s=120)
    items = json.loads(Path("world/scenarios/intent-labelled/labels.json").read_text())
    res: dict = (
        json.loads((OUT / "results.json").read_text())
        if (OUT / "results.json").exists() and "--models" in sys.argv
        else {}
    )
    only = sys.argv[sys.argv.index("--models") + 1].split(",") if "--models" in sys.argv else None
    for model in [*CLASSIFIERS, *CHAT]:
        if only and model not in only and model.split(":")[0] not in only:
            continue
        rows, lat, cred, err = [], [], 0, None
        for it in items:
            if not sl.budget_ok():
                err = f"stopped: ${sl.stop_usd():g} reached"
                break
            neg = it["context"] in ("buyer asked lower rate", "buyer offered price")
            t = time.time()
            try:
                if model in CLASSIFIERS:
                    r = sdk.extract(model, Item(text=it["text"]), labels=list(LABELS))
                    cls = r.get("classifications") or []
                    top = max(cls, key=lambda c: c["score"]) if cls else None
                    pred = (
                        LABELS.get(top["label"], "other")
                        if top and top["score"] >= MIN_SCORE
                        else "other"
                    )
                    if top and top["score"] >= MIN_SCORE:
                        if neg and pred == "quote":
                            pred = "counter"
                        elif not neg and pred == "counter":
                            pred = "quote"
                    c = _credits(r) or 0
                else:
                    for attempt in range(
                        5
                    ):  # 503 PROVISIONING and 429 carry Retry-After: wait and retry
                        r = httpx.post(f"{sl.SERVERLESS_URL}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                       json={"model": model, "messages": [{"role": "user", "content": prompt(it["text"], neg)}],
                                             "max_tokens": 600, "temperature": 0}, timeout=120)  # fmt: skip
                        if r.status_code not in (429, 503) or attempt == 4:
                            break
                        time.sleep(float(r.headers.get("Retry-After", 5 * (attempt + 1))))
                    r.raise_for_status()
                    out = r.json()
                    txt = (out["choices"][0]["message"]["content"] or "").strip().lower()
                    words = [w.strip(".*`\"' \n:") for w in txt.split()]
                    pred = next((w for w in reversed(words) if w in INTENTS), "other")
                    c = sl.chat_credits(out) or 0
                cred += c
                sl.record("intent-candidates", model, sl.usd(c))
            except Exception as e:  # noqa: BLE001 - a model that fails is a result
                err = f"{type(e).__name__}: {e}"[:200]
                break
            lat.append(time.time() - t)
            rows.append(
                {"msg_id": it["msg_id"], "lang": it["lang"], "intent": it["intent"], "pred": pred}
            )
        ok = sum(r["intent"] == r["pred"] for r in rows)
        per = {
            i: f"{sum(r['pred'] == i for r in rows if r['intent'] == i)}/{sum(r['intent'] == i for r in rows)}"
            for i in INTENTS
        }
        lang = {
            lg: f"{sum(r['intent'] == r['pred'] for r in rows if r['lang'] == lg)}/{sum(r['lang'] == lg for r in rows)}"
            for lg in ("hi", "mr", "hinglish", "en")
        }
        res[model] = {"n": len(rows), "correct": ok, "error": err, "per_intent": per, "per_lang": lang,
                      "median_s": round(statistics.median(lat), 2) if lat else None, "credits": cred,
                      "confusion": dict(Counter(f"{r['intent']}->{r['pred']}" for r in rows if r["intent"] != r["pred"]))}  # fmt: skip
        print(
            model,
            res[model]["correct"],
            "/",
            res[model]["n"],
            res[model]["error"] or "",
            flush=True,
        )
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    note = (
        "Serverless only; local gliclass-multilang-ultra with thread state got 62/72 and a frontier model on text alone "
        "67/72 (bench/results/intent-2026-12-02.md). Generated by `molbhav.sie.intent_candidates`."
    )
    L = [
        f"# Reply intent: other models on world's 72 labelled replies ({date.today().isoformat()})",
        "",
        note,
        "",
    ]
    L.append(
        "| model | correct | "
        + " | ".join(INTENTS)
        + " | hi | mr | hinglish | en | median s | credits |"
    )
    L.append("|---|---|" + "---|" * (len(INTENTS) + 6))
    for m, v in res.items():
        L.append(f"| `{m}` | {v['correct']}/{v['n']}{' (' + v['error'] + ')' if v['error'] else ''} | " + " | ".join(v["per_intent"][i] for i in INTENTS)
                 + " | " + " | ".join(v["per_lang"][k] for k in ("hi", "mr", "hinglish", "en")) + f" | {v['median_s']} | {v['credits']} |")  # fmt: skip
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
