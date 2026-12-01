"""Before/after of reading Marathi suppliers' voice notes with whisper's language=mr hint.

Reads (or finds in the cache) every labelled voice input whose supplier speaks Marathi, with and
without the hint (separate cache keys), and compares both with world's gold transcript: word error
rate, whether the numbers match, and quote-field accuracy from the rules extractor.
Heavy (whisper): holds the SIE lock exclusively while reading. Writes
bench/results/mr-hint-<date>.json. Run: uv run python -m molbhav.intake.hint_compare
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.dev_eval import FIELDS, load_catalogue, same
from molbhav.intake.numbers import parse_numbers
from molbhav.intake.read import read_ex
from molbhav.intake.rules import AliasIndex, extract_rules
from molbhav.sie import Sie
from molbhav.sie.client import exclusive
from molbhav.sie.speech_check import edit_distance, norm

D = Path("world/scenarios/s00-labelled")


def main() -> None:
    suppliers = {
        s["supplier_id"]: s["lang"] for s in json.loads(Path("world/suppliers.json").read_text())
    }
    ix = AliasIndex(load_catalogue())
    s = Sie(timeout_s=1800)
    rows = []
    labs = [
        lab
        for lab in json.loads((D / "labels.json").read_text())
        if lab["kind"] == "voice" and suppliers.get(lab["supplier_id"]) == "mr"
    ]
    with exclusive():  # one pass, whisper loaded once
        for lab in labs:
            row = {"msg_id": lab["msg_id"], "gold": lab["transcript"]}
            for name, hint in (("plain", None), ("hint_mr", "mr")):
                m = InboundMessage(
                    msg_id=lab["msg_id"], thread_id="t", supplier_id=lab["supplier_id"], ts="",
                    kind="voice", raw_path=str(D / "inputs" / lab["file"]),
                )  # fmt: skip
                m, _ = read_ex(m, s, lang_hint=hint)
                gold_words = norm(lab["transcript"])
                pred = extract_rules(m, [], ix)
                ok = n = 0
                for i, g in enumerate(lab["lines"]):
                    p = pred[i] if i < len(pred) else None
                    for f in FIELDS:
                        gv, pv = g.get(f), (getattr(p, f, None) if p else None)
                        if gv is None and pv is None:
                            continue
                        n += 1
                        ok += same(pv, gv)
                row[name] = {
                    "text": m.text,
                    "wer": round(
                        edit_distance(gold_words, norm(m.text or "")) / max(len(gold_words), 1), 3
                    ),
                    "numbers_match": sorted(x.value for x in parse_numbers(m.text or ""))
                    == sorted(x.value for x in parse_numbers(lab["transcript"])),
                    "fields_ok": ok,
                    "fields_n": n,
                }
            rows.append(row)
    summ = {}
    for name in ("plain", "hint_mr"):
        summ[name] = {
            "mean_wer": round(sum(r[name]["wer"] for r in rows) / max(len(rows), 1), 3),
            "numbers_match": f"{sum(r[name]['numbers_match'] for r in rows)}/{len(rows)}",
            "fields": f"{sum(r[name]['fields_ok'] for r in rows)}/{sum(r[name]['fields_n'] for r in rows)}",
        }
    out = Path(f"bench/results/mr-hint-{date.today().isoformat()}.json")
    out.write_text(json.dumps({"summary": summ, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summ, indent=1), "->", out)


if __name__ == "__main__":
    main()
