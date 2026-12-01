"""Which NER model finds quote fields in Hindi/Marathi/Hinglish text? Dev inputs only.

For each labelled text message, a gold span (rate, gst, freight, ...) counts as found when a
predicted entity of the matching label overlaps it. Writes bench/results/ner-compare-<date>/.
Run: uv run python -m molbhav.intake.ner_compare [model ...]
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

from molbhav.sie import Sie

D = Path("world/scenarios/s00-labelled")
OUT = Path(f"bench/results/ner-compare-{date.today().isoformat()}")
LABEL_OF = {
    "rate": "rate",
    "gst_included": "gst",
    "gst_rate": "gst",
    "freight": "freight",
    "credit_days": "credit days",
    "advance_pct": "advance payment",
    "delivery_date": "delivery date",
    "valid_until": "validity",
    "qty": "quantity",
    "freight_amount": "freight",
    "loading_amount": "loading charge",
}
LABELS = [
    "item",
    "quantity",
    "rate",
    "gst",
    "freight",
    "loading charge",
    "advance payment",
    "credit days",
    "delivery date",
    "validity",
    "brand",
    "grade",
]
MODELS = [
    "fastino/gliner2-large-v1",
    "urchade/gliner_multi-v2.1",
    "knowledgator/gliner-bi-large-v2.0",
]


def overlap(a0, a1, b0, b1) -> bool:
    return a0 < b1 and b0 < a1


def main(models: list[str]) -> None:
    s = Sie(timeout_s=1800)
    labels = json.loads((D / "labels.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    res: dict = {}
    for model in models:
        agg: dict = defaultdict(lambda: [0, 0])  # lang -> [found, total]
        ents_total: dict = defaultdict(int)
        per = []
        for lab in labels:
            if lab["kind"] != "text":
                continue
            text = (D / "inputs" / lab["file"]).read_text()
            try:
                ents = s.extract(model, text, labels=LABELS).get("entities") or []
            except Exception as e:  # noqa: BLE001
                per.append({"msg_id": lab["msg_id"], "error": str(e)[:200]})
                continue
            ents_total[lab["lang"]] += len(ents)
            for f, sp in (lab.get("spans") or {}).items():
                want = LABEL_OF.get(f)
                if not want or not sp:
                    continue
                hit = any(
                    e["label"] == want
                    and e.get("start") is not None
                    and overlap(e["start"], e["end"], sp["start"], sp["end"])
                    for e in ents
                )
                agg[lab["lang"]][0] += hit
                agg[lab["lang"]][1] += 1
                per.append({"msg_id": lab["msg_id"], "field": f, "found": hit})
            # the first gold item text, located in the message
            for ln in lab["lines"]:
                i = text.find(ln["raw_item"])
                if i >= 0:
                    hit = any(
                        e["label"] == "item"
                        and e.get("start") is not None
                        and overlap(e["start"], e["end"], i, i + len(ln["raw_item"]))
                        for e in ents
                    )
                    agg[lab["lang"]][0] += hit
                    agg[lab["lang"]][1] += 1
                    per.append({"msg_id": lab["msg_id"], "field": "item", "found": hit})
        res[model] = {
            "by_lang": {k: {"found": v[0], "total": v[1]} for k, v in agg.items()},
            "entities_returned": dict(ents_total),
            "detail": per,
        }
        (OUT / "ner.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        print(model, {k: f"{v[0]}/{v[1]}" for k, v in agg.items()}, dict(ents_total), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or MODELS)
