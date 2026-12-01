"""How many CORRECT values does the agent's grounding check drop on text that OCR/ASR garbled?

For each dev input, world's gold quote lines stand in for what a frontier model reading the
original image/audio would return correctly. Each gold line goes through the agent's
`molbhav.negotiate.grounded_intake.ground` against the text intake actually produced (the result
of `dev_eval`); every gold field that gets dropped is a correct value lost. Also reports the same
with the proposed fix: numbers grounded against the digit stream only, words not grounded.
Writes bench/results/intake-<date>/GROUNDING.md. Run: uv run python -m molbhav.intake.grounding_probe
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import fields
from datetime import date
from pathlib import Path

from molbhav.contracts import QuoteLine
from molbhav.intake.dev_eval import D
from molbhav.negotiate.grounded_intake import NUM_FIELDS, ground

OUT = Path(f"bench/results/intake-{date.today().isoformat()}")
SKIP = {"gst_rate", "quote_line_id", "supplier_id", "spans", "extracted_by", "sku", "raw_item", "match_score",
        "match_margin"}  # fmt: skip
_DEV = str.maketrans("०१२३४५६७८९", "0123456789")


def digit_stream(text: str) -> list[float]:
    """Numbers written as digits (Latin or Devanagari) only: OCR keeps these, words it garbles."""
    out = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text.translate(_DEV)):
        try:
            out.append(float(m.group().replace(",", "")))
        except ValueError:
            pass
    return out


def ground_numbers_only(line: QuoteLine, text: str) -> list[str]:
    """Proposed rule for photos and scanned PDFs: a number must be in the digit stream; words are
    not grounded (unit, GST and freight stay but are flagged unverified)."""
    nums = digit_stream(text)
    dropped = []
    for f in NUM_FIELDS:
        v = getattr(line, f)
        if v is not None and not any(abs(float(v) - n) <= 0.01 for n in nums):
            setattr(line, f, None)
            dropped.append(f)
    if line.gst_rate is not None and not any(abs(line.gst_rate * 100 - n) <= 0.01 for n in nums):
        line.gst_rate = None
        dropped.append("gst_rate")
    return dropped


def main() -> None:
    rows = json.loads((OUT / "results.json").read_text())
    labs = {lab["msg_id"]: lab for lab in json.loads((D / "labels.json").read_text())}
    tot: dict = defaultdict(Counter)
    drop: dict = defaultdict(Counter)
    drop2: dict = defaultdict(Counter)
    for r in rows:
        kind = ("scanned_pdf" if "image_only_pdf" in labs[r["msg_id"]].get("tags", []) and r["kind"] == "pdf"
                else r["kind"])  # fmt: skip
        text = r.get("text") or ""
        for g in labs[r["msg_id"]]["lines"]:
            known = {f.name for f in fields(QuoteLine)}
            base = QuoteLine(**{k: v for k, v in g.items() if k in known})
            gold_fields = [f for f in known - SKIP if getattr(base, f) is not None]
            for variant, fn, acc in (
                ("current", ground, drop),
                ("numbers_only", ground_numbers_only, drop2),
            ):
                ln = deepcopy(base)
                dropped = set(fn(ln, text))
                for f in gold_fields:
                    if variant == "current":
                        tot[kind][f] += 1
                    if f in dropped:
                        acc[kind][f] += 1
    L = ["# Does grounding drop correct values? (gold values vs the text intake read)", "",
         "Each gold field of every labelled quote line is passed through the agent's `ground()` against",
         "the text intake produced. A dropped gold field is a correct value lost (the agent then asks).",
         "`numbers_only` is the proposed rule: numbers need to appear in the digit stream; words are not",
         "grounded. `gst_rate` is left out: world's gold has the catalogue rate even when the message does",
         "not state it, so it can never be grounded.", "", "| input kind | gold fields | dropped now | dropped by numbers_only |", "|---|---|---|---|"]  # fmt: skip
    for kind in ("text", "voice", "photo", "pdf", "scanned_pdf"):
        n = sum(tot[kind].values())
        if n:
            L.append(f"| {kind} | {n} | {sum(drop[kind].values())} ({sum(drop[kind].values()) / n:.0%}) "
                     f"| {sum(drop2[kind].values())} ({sum(drop2[kind].values()) / n:.0%}) |")  # fmt: skip
    L += ["", "Dropped now, by field (dropped/gold):"]
    for kind in ("text", "voice", "photo", "scanned_pdf"):
        c = drop[kind]
        L.append(
            f"- {kind}: " + ", ".join(f"{f} {c[f]}/{tot[kind][f]}" for f, _ in c.most_common())
        )
    # the other direction: wrong numbers the rules read that grounding would accept
    from molbhav.negotiate.grounded_intake import _numbers

    wrong = passed = 0
    for r in rows:
        nums = _numbers(r.get("text") or "")
        for f in r.get("fields", []):
            if f["field"] in NUM_FIELDS and f["pred"] is not None and not f["ok"]:
                wrong += 1
                passed += any(abs(float(f["pred"]) - n) <= 0.01 for n in nums)
    L += [
        "",
        (
            f"Wrong numbers the rules extracted: {wrong}; of those, {passed} are in the text, so "
            "grounding would accept them (a wrong reading grounded in the same wrong text passes)."
        ),
    ]
    (OUT / "GROUNDING.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
