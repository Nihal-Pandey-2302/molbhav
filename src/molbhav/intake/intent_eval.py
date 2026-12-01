"""Intent accuracy of gliclass on labelled supplier replies.

Gold intent comes from world/scenarios/intent-labelled/labels.json when it exists (list of
{msg_id, lang, text, intent}); otherwise the only gold available is that every s00-labelled
message is a supplier quote, so the check reports how many are recognised as a quote.
Writes bench/results/intent-<date>.json. Run: uv run python -m molbhav.intake.intent_eval
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

from molbhav.intake.intent import MODEL, classify_intent
from molbhav.intake.read import _cache_get, cache_key
from molbhav.sie import Sie

S00 = Path("world/scenarios/s00-labelled")
LABELLED = Path("world/scenarios/intent-labelled/labels.json")
MODELS = [
    MODEL,
    "knowledgator/gliclass-instruct-large-v1.0",
    "knowledgator/gliclass-multilang-ultra",
]


def load_items() -> tuple[list[dict], str]:
    if LABELLED.exists():
        return json.loads(LABELLED.read_text()), "intent-labelled"
    items = []
    for lab in json.loads((S00 / "labels.json").read_text()):
        f = S00 / "inputs" / lab["file"]
        if lab["kind"] == "text":
            text = f.read_text()
        else:
            rec = _cache_get(cache_key(f, lab["kind"]))
            text = rec["text"] if rec else ""
        if text:
            items.append({"msg_id": lab["msg_id"], "lang": lab["lang"], "kind": lab["kind"],
                          "text": text, "intent": "quote"})  # fmt: skip
    return items, "s00-all-quotes"


def main() -> None:
    s = Sie(timeout_s=900)
    items, source = load_items()
    out: dict = {"source": source, "n": len(items), "models": {}}
    for model in MODELS:
        rows, conf = [], Counter()
        for it in items:
            pred, score = classify_intent(it["text"], s, model=model)
            conf[(it["intent"], pred)] += 1
            rows.append({**{k: it[k] for k in ("msg_id", "lang", "intent")}, "pred": pred,
                         "score": round(score, 3)})  # fmt: skip
        ok = sum(v for (g, p), v in conf.items() if g == p)
        by_lang: dict = {}
        for r in rows:
            a = by_lang.setdefault(r["lang"], [0, 0])
            a[0] += r["intent"] == r["pred"]
            a[1] += 1
        out["models"][model] = {
            "accuracy": f"{ok}/{len(items)}",
            "by_lang": {k: f"{v[0]}/{v[1]}" for k, v in by_lang.items()},
            "confusion": {f"{g}->{p}": v for (g, p), v in sorted(conf.items())},
            "rows": rows,
        }
        print(
            model, out["models"][model]["accuracy"], out["models"][model]["confusion"], flush=True
        )
    p = Path(f"bench/results/intent-{date.today().isoformat()}.json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("->", p)


if __name__ == "__main__":
    main()
