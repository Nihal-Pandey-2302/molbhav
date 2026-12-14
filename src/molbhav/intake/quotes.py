"""extract_quotes(msg, catalogue): the extraction entry point for the agent.

Rules first (they work on Devanagari, Hinglish and English, with spans); if the rules find no
rate and the text is mostly Latin, GLiNER2 runs as a second opinion. GLiNER2 and gliner_multi
return nothing useful on Devanagari words, measured in bench/results/ner-compare-*.
"""

from __future__ import annotations

from molbhav.contracts import InboundMessage, Item, QuoteLine
from molbhav.intake.extract import extract as extract_ner
from molbhav.intake.rules import AliasIndex, extract_rules
from molbhav.sie import Sie
from molbhav.sie.client import step


def _latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c.isascii() for c in letters) / len(letters) if letters else 0.0


def _confusable_digits(msg: InboundMessage):
    """Photo text where handwriting OCR put letters for digits ("SS,400" for 55,400): the same text with those runs
    written as digits, character for character, so every span still points into the original. Returns (message, the
    (start, end) of each run changed)."""
    from dataclasses import replace

    from molbhav.intake.digits import CONFUSABLE, digit_stream

    text = msg.text or ""
    if msg.kind != "photo" or not text:
        return msg, []
    swapped = [(t.start, t.end) for t in digit_stream(text) if t.fuzzy]
    if not swapped:
        return msg, []
    chars = list(text)
    for a, b in swapped:
        chars[a:b] = [CONFUSABLE.get(c, c) for c in text[a:b]]
    return replace(msg, text="".join(chars)), swapped


def _item_words(raw: str | None) -> set[str]:
    from molbhav.sie.ask_scope import content

    return content(raw or "")


def _merge_headers(lines: list[QuoteLine]) -> list[QuoteLine]:
    """A slip whose header names the item ("UltraTech PPC cement 50 kg bag") and whose body gives the rate yields two
    lines: one with no rate and one with it. A line with no rate whose item words overlap a rated line's is that line's
    header: its empty fields are filled from it and it is dropped, so the owner is not asked about a rate that is there."""
    rated = [q for q in lines if q.rate is not None]
    if not rated or len(rated) == len(lines):
        return lines
    keep: list[QuoteLine] = []
    for q in lines:
        if q.rate is None:
            mine = _item_words(q.raw_item)
            twin = next((r for r in rated if mine and _item_words(r.raw_item) and len(mine & _item_words(r.raw_item)) >= min(len(mine), len(_item_words(r.raw_item)), 2)), None)  # fmt: skip
            if twin is not None:
                for f in ("sku", "gst_included", "gst_rate", "freight", "freight_amount", "loading_amount", "advance_pct", "credit_days", "delivery_date", "valid_until", "brand", "grade", "qty", "qty_unit", "rate_unit"):  # fmt: skip
                    if getattr(twin, f, None) is None and getattr(q, f, None) is not None:
                        setattr(twin, f, getattr(q, f))
                        if f in q.spans:
                            twin.spans.setdefault(f, q.spans[f])
                if len(q.raw_item or "") > len(twin.raw_item or ""):
                    twin.raw_item = q.raw_item
                continue
        keep.append(q)
    return keep


@step("extract")
def extract_quotes(
    msg: InboundMessage,
    catalogue: list[Item] | dict[str, Item],
    client: Sie | None = None,
    index: AliasIndex | None = None,
) -> list[QuoteLine]:
    fixed, swapped = _confusable_digits(msg)
    lines = extract_rules(fixed, catalogue, index)
    for ql in lines:  # a value read from "SS,400" is 55,400 by a confusable-letter reading: confirm it in writing
        fields = [f for f in ("rate", "qty", "freight_amount", "loading_amount") if f in ql.spans
                  and any(a < ql.spans[f]["end"] and ql.spans[f]["start"] < b for a, b in swapped)]
        if fields:
            ql.spans.setdefault("_fuzzy", {"fields": []})["fields"].extend(fields)
    if not any(q.rate is not None for q in lines) and _latin_share(msg.text or "") > 0.8:
        lines = extract_ner(msg, client) or lines
    lines = _merge_headers(lines)
    from molbhav.intake import competing, evidence

    competing.flag_unplaced(competing.mark(lines, msg.text or ""), msg.text or "")  # FS41: two quotes for one item are marked, never picked between

    evidence.attach(lines, msg)  # FS16: cached layout only (no model call); live reads prefetch it
    return lines
