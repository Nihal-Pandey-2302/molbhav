"""SIE-first field extraction: the frontier model is called only when SIE's own reading cannot be trusted.

`cascade(msg, catalogue)` reads the message with the rule extractor (and GLiNER2 on Latin text), then
checks that reading. It *escalates* (asks for the frontier model) when any check fails:
  no_lines        nothing was extracted
  missing_rate    a line has no rate, or a rate without a unit
  ungrounded      an extracted number is not among the numbers written in the text
  fuzzy           a value came from a misspelt number word (low confidence)
  unaccounted     the text holds a price-like number (a rupee mark, or a number with a unit) that no
                  extracted field explains: SIE may have missed a line or a term
  voice           a voice note (ESCALATE_KINDS): transcripts carry too many misheard words and numbers
  long_text       more than MAX_CHARS: too much for the rules to have covered
Behind a setting: `cascade_enabled()` is False unless MOLBHAV_CASCADE=on, so the measured path is
unchanged. When it passes, the lines are SIE's; `escalate` says nothing about correctness, only that
no check failed. eval measures accuracy and frontier tokens against today's path.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from molbhav.contracts import InboundMessage, Item, QuoteLine
from molbhav.intake.numbers import parse_numbers, tolerant_numbers
from molbhav.intake.quotes import extract_quotes
from molbhav.intake.rules import AliasIndex

MAX_CHARS = 900
ESCALATE_KINDS = (
    "voice",
)  # whisper garbles Hindi and Marathi words and numbers: let the frontier read them
NUM_FIELDS = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")
_SPEC = re.compile(
    r"(?:mm|एमएम|मिमी|gauge|गेज|fe\s?\d|opc|ppc|gstin|phone|ph:|\+91|%|percent|प्रतिशत)",
    re.IGNORECASE,
)


@dataclass
class Cascade:
    lines: list[QuoteLine]
    escalate: bool
    reasons: list[str] = field(default_factory=list)


def cascade_enabled() -> bool:
    return os.environ.get("MOLBHAV_CASCADE", "off") == "on"


def _numbers(text: str, tolerant: bool) -> list:
    with tolerant_numbers(tolerant):
        return parse_numbers(text)


def check(msg: InboundMessage, lines: list[QuoteLine]) -> list[str]:
    text = msg.text or msg.raw_text or ""
    reasons: list[str] = []
    if msg.kind in ESCALATE_KINDS:
        reasons.append("voice")
    if not lines:
        return ["no_lines"]
    if len(text) > MAX_CHARS:
        reasons.append("long_text")
    nums = _numbers(text, msg.kind == "voice")
    written = {n.value for n in nums}
    used: set[float] = set()
    for q in lines:
        if q.rate is None or q.rate_unit is None:
            reasons.append("missing_rate")
        for f in NUM_FIELDS:
            v = getattr(q, f)
            if v is None:
                continue
            used.add(float(v))
            if float(v) not in written and not any(abs(float(v) - w) < 0.01 for w in written):
                reasons.append("ungrounded")
        if q.spans.get("_fuzzy"):
            reasons.append("fuzzy")
        if q.gst_rate:
            used.add(round(q.gst_rate * 100, 2))
    for n in nums:  # price-like numbers nothing explains
        near = text[max(0, n.start - 10) : n.end + 14]
        if n.value in used or _SPEC.search(near) or n.value < 1:
            continue
        if n.money_marked or re.search(
            r"(?:per|प्रति|/)\s*(?:kg|ton|tonne|bag|mt|टन|किलो|बॅग|बैग)",
            text[n.end : n.end + 16],
            re.IGNORECASE,
        ):
            reasons.append("unaccounted")
    return sorted(set(reasons))


def cascade(
    msg: InboundMessage,
    catalogue: list[Item] | dict[str, Item],
    client=None,
    index: AliasIndex | None = None,
) -> Cascade:
    lines = extract_quotes(msg, catalogue, client, index)
    reasons = check(msg, lines)
    return Cascade(lines, bool(reasons), reasons)
