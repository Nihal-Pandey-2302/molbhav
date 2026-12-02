"""The digit stream of OCR text, with confusable characters read as digits where that is safe.

Handwriting OCR turns digits into letters: "55,400" comes out as "SS,400", "500" as "SOO". A grounding
check that only accepts real digits then drops a correct value read from the image by a vision model.
`digit_stream(text)` returns every number written with digits and, flagged `fuzzy=True`, the numbers
that only exist after mapping S/s->5, O/o->0, l/I/|->1, B->8, Z->2.

A confusable run counts only when it is at least three characters, stands alone (no letter touching
it, so "Rs", "Fe500D" and ordinary words are left alone) and either contains a real digit ("SS,400") or is at least three
characters and sits next to a rupee sign or a price/unit word ("SOO per bag"). Two independent
readings agreeing (the vision model's value and this stream) is a stronger signal than either, so
callers should treat a fuzzy match as grounded but worth confirming, not as an exact digit match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CONFUSABLE = {
    "S": "5",
    "s": "5",
    "O": "0",
    "o": "0",
    "l": "1",
    "I": "1",
    "|": "1",
    "B": "8",
    "Z": "2",
}
_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_RUN = re.compile(r"(?<![A-Za-zऀ-ॿ])[0-9०-९SsOolI|BZ][0-9०-९SsOolI|BZ,.]*(?![A-Za-zऀ-ॿ])")
_MONEY_NEAR = re.compile(
    r"(?:₹|rs\b\.?|inr|रु|रुपये|रुपए|per\b|प्रति|/-|/\s*(?:kg|ton|tonne|bag|mt)|टन|किलो|kg\b|bag\b|बैग|बॅग)",
    re.IGNORECASE,
)


@dataclass
class DigitToken:
    value: float
    start: int
    end: int
    text: str
    fuzzy: bool


def _to_value(run: str) -> float | None:
    t = run.translate(_DEV).strip(",.")
    if not t or not re.fullmatch(r"\d[\d,]*(?:\.\d+)?", t):
        return None
    try:
        return float(t.replace(",", ""))
    except ValueError:
        return None


def digit_stream(text: str) -> list[DigitToken]:
    out: list[DigitToken] = []
    for m in _RUN.finditer(text):
        run = m.group().rstrip(",.")
        end = m.start() + len(run)
        has_digit = any(c.isdigit() for c in run)
        has_conf = any(c in CONFUSABLE for c in run)
        if not has_conf:
            v = _to_value(run)
            if v is not None:
                out.append(DigitToken(v, m.start(), end, run, False))
            continue
        if len(re.sub(r"[,.]", "", run)) < 3:  # "Z6" is OCR junk, not a number
            continue
        near = text[max(0, m.start() - 12) : m.start()] + " " + text[end : end + 12]
        if not has_digit and not (len(run) >= 3 and _MONEY_NEAR.search(near)):
            continue
        fixed = "".join(CONFUSABLE.get(c, c) for c in run)
        v = _to_value(fixed)
        if v is not None:
            out.append(DigitToken(v, m.start(), end, run, True))
    return out


def grounds(value: float, text: str) -> tuple[bool, bool]:
    """(found, fuzzy): `value` is in the text's digit stream; fuzzy when only a confusable reading
    ("SS,400" for 55400) supports it. An exact digit match wins over a fuzzy one."""
    toks = digit_stream(text)
    if any(abs(t.value - value) <= 0.01 and not t.fuzzy for t in toks):
        return True, False
    if any(abs(t.value - value) <= 0.01 for t in toks):
        return True, True
    return False, False
