"""Intent accuracy of gliclass on labelled supplier replies.

Gold intent comes from world/scenarios/intent-labelled/labels.json when it exists (list of
{msg_id, lang, text, intent}); otherwise the only gold available is that every s00-labelled
message is a supplier quote, so the check reports how many are recognised as a quote.
Writes bench/results/intent-<date>.json. Run: uv run python -m molbhav.intake.intent_eval
"""

from __future__ import annotations

import json
import sys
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
    "knowledgator/gliclass-multilang-edge",
]


def load_items() -> tuple[list[dict], str]:
    if LABELLED.exists():
        return json.loads(LABELLED.read_text()), "intent-labelled"
    items = json.loads(Path("bench/sie-fixtures/intent_probe.json").read_text())
    items = [{"msg_id": f"probe{i}", "kind": "probe", **it} for i, it in enumerate(items)]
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
    return (
        items,
        "s00-all-quotes + 20 self-written non-quote probes (bench/sie-fixtures/intent_probe.json)",
    )


INTENTS = ["quote", "counter", "accept", "refuse", "question", "other"]


def frontier_intent(text: str, backend) -> str:
    prompt = (
        "A supplier replied to a buyer on WhatsApp (Hindi, Marathi, Hinglish or English). "
        "Classify what the reply is doing as exactly one word of: quote (gives a price), "
        "counter (counter-offers on price or terms), accept (accepts the deal), refuse "
        "(refuses or cannot supply), question (asks a question), other (greeting or unrelated).\n"
        f"Reply: {text}\nAnswer with the one word only."
    )
    w = backend.complete("You classify supplier replies.", [{"role": "user", "content": prompt}])
    w = w.text.strip().lower().strip(".*` \n").split()[0] if w.text.strip() else "other"
    return w if w in INTENTS else "other"


def per_intent(rows: list[dict]) -> dict:
    out = {}
    for i in INTENTS:
        gold = [r for r in rows if r["intent"] == i]
        pred = [r for r in rows if r["pred"] == i]
        tp = sum(r["intent"] == i for r in pred)
        out[i] = {"recall": f"{sum(r['pred'] == i for r in gold)}/{len(gold)}",
                  "precision": f"{tp}/{len(pred)}"}  # fmt: skip
    return out


def main() -> None:
    s = Sie(timeout_s=900)
    items, source = load_items()
    out: dict = {"source": source, "n": len(items), "models": {}}
    for model in MODELS:
        rows, conf = [], Counter()
        for it in items:
            neg = (
                None
                if "context" not in it
                else it["context"] in ("buyer asked lower rate", "buyer offered price")
            )
            pred, score = classify_intent(it["text"], s, model=model, negotiating=neg)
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
            "per_intent": per_intent(rows),
            "accuracy": f"{ok}/{len(items)}",
            "by_lang": {k: f"{v[0]}/{v[1]}" for k, v in by_lang.items()},
            "confusion": {f"{g}->{p}": v for (g, p), v in sorted(conf.items())},
            "rows": rows,
        }
        print(
            model, out["models"][model]["accuracy"], out["models"][model]["confusion"], flush=True
        )
    if "--frontier" in sys.argv and source == "intent-labelled":
        from molbhav.agent.llm import get_backend

        backend = get_backend(None, run_id="intent-eval", label="intent-frontier")
        rows = []
        for it in items:
            pred = frontier_intent(it["text"], backend)
            rows.append({**{k: it[k] for k in ("msg_id", "lang", "intent")}, "pred": pred})
        ok = sum(r["intent"] == r["pred"] for r in rows)
        by_lang: dict = {}
        for r in rows:
            a = by_lang.setdefault(r["lang"], [0, 0])
            a[0] += r["intent"] == r["pred"]
            a[1] += 1
        out["models"][f"frontier via {backend.name}"] = {"accuracy": f"{ok}/{len(items)}", "per_intent": per_intent(rows),
                                   "by_lang": {k: f"{v[0]}/{v[1]}" for k, v in by_lang.items()},
                                   "rows": rows}  # fmt: skip
    prev = Path(f"bench/results/intent-{date.today().isoformat()}-text-only.json")
    if (
        "--frontier" not in sys.argv and prev.exists()
    ):  # keep the frontier row from the text-only run
        for k, v in json.loads(prev.read_text())["models"].items():
            if k.startswith("frontier"):
                out["models"][k + " (text only, no thread state)"] = v
    L = [
        f"# Intent on {source} ({len(items)} replies)",
        "",
        "| model | accuracy | "
        + " | ".join(f"{i} recall" for i in INTENTS)
        + " | hi | mr | hinglish | en |",
        "|" + "---|" * (7 + len(INTENTS) - 1),
    ]
    for m, v in out["models"].items():
        L.append(f"| {m} | {v['accuracy']} | " + " | ".join(v["per_intent"][i]["recall"] for i in INTENTS)
                 + " | " + " | ".join(v["by_lang"].get(k, "-") for k in ("hi", "mr", "hinglish", "en")) + " |")  # fmt: skip
    p = Path(f"bench/results/intent-{date.today().isoformat()}.json")
    p.with_suffix(".md").write_text("\n".join(L) + "\n")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("->", p)


if __name__ == "__main__":
    main()
