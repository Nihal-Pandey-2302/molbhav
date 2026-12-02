"""Does confusable-character normalisation of OCR text recover correct numbers, and does it invent
wrong ones? Uses the OCR text from `dev_eval` (results.json) for world's photo and scanned-PDF
dev inputs. Gold numbers are the labelled numeric fields of each message. Writes
bench/results/intake-<date>/DIGITS.md. Run: uv run python -m molbhav.intake.digits_eval
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from molbhav.intake.dev_eval import D
from molbhav.intake.digits import digit_stream
from molbhav.intake.numbers import parse_numbers

OUT = Path(f"bench/results/intake-{date.today().isoformat()}")
NUM = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")


def main() -> None:
    rows = json.loads((OUT / "results.json").read_text())
    labs = {lab["msg_id"]: lab for lab in json.loads((D / "labels.json").read_text())}
    keys = (
        "inputs",
        "gold",
        "words_or_digits",
        "exact",
        "with_fuzzy",
        "fuzzy_tokens",
        "fuzzy_wrong",
    )
    tot = dict.fromkeys(keys, 0)
    detail = []
    for r in rows:
        lab = labs[r["msg_id"]]
        scanned = r["kind"] == "pdf" and "image_only_pdf" in lab.get("tags", [])
        if r["kind"] != "photo" and not scanned:
            continue
        text = r.get("text") or ""
        gold = [float(g[f]) for g in lab["lines"] for f in NUM if g.get(f) is not None]
        goldset = set(gold)
        pn = {n.value for n in parse_numbers(text)}
        toks = digit_stream(text)
        exact = {t.value for t in toks if not t.fuzzy}
        allv = {t.value for t in toks}
        tot["inputs"] += 1
        tot["gold"] += len(gold)
        tot["words_or_digits"] += sum(g in pn for g in gold)
        tot["exact"] += sum(g in exact for g in gold)
        tot["with_fuzzy"] += sum(g in allv for g in gold)
        for t in toks:
            if t.fuzzy:
                tot["fuzzy_tokens"] += 1
                bad = t.value not in goldset
                tot["fuzzy_wrong"] += bad
                detail.append(
                    (r["msg_id"], t.text, t.value, "not in gold" if bad else "gold value")
                )
    L = ["# Confusable-character digit stream on OCR text (photos and scanned PDFs, dev inputs)", "",
         f"- inputs: {tot['inputs']}; gold numeric values: {tot['gold']}",
         f"- found by the agent's current number parse (digits and words): {tot['words_or_digits']}",
         f"- found in the exact digit stream: {tot['exact']}",
         f"- found when confusable readings are added: {tot['with_fuzzy']}  (recovered: {tot['with_fuzzy'] - tot['exact']})",
         f"- fuzzy tokens produced: {tot['fuzzy_tokens']}, of which not a gold value (would ground a wrong claim): {tot['fuzzy_wrong']}",
         "", "Fuzzy tokens:"] + [f"- {m}: {t!r} -> {v:g} ({w})" for m, t, v, w in detail]  # fmt: skip
    (OUT / "DIGITS.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
