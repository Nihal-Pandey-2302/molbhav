"""Gemma-4-31B-it (SIE Serverless) as the field extractor over SIE-read text.

Entry point for eval's harness: `gemma_reader(msg) -> list[dict]`, the same `Reader` shape as
`molbhav.eval.extraction.full_reader`, so `molbhav eval extract` can run it like any config. The
input is read to text by the SIE read step first (voice: whisper, photo: OCR, pdf: docling, through the
hash-keyed read cache); Gemma then fills the typed fields with the same prompt the frontier reader
gets (`bench/prompts/baseline_extract.txt`). Grounding rule: a numeric field whose value does not
appear in the source text (digits, Devanagari digits, or a spoken number word) is set to null and
listed in `dropped`, so the model can never invent a number. Raises `ChatUnavailable` on a Serverless
failure; the caller decides the fallback (the cascade falls back to the frontier reader).

    from molbhav.intake.gemma_extract import gemma_reader
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.digits import grounds
from molbhav.intake.numbers import parse_numbers
from molbhav.sie.llm import GEMMA, chat_text

PROMPT = Path(__file__).resolve().parents[3] / "bench" / "prompts" / "baseline_extract.txt"
NUMERIC = ("qty", "rate", "freight_amount", "loading_amount", "advance_pct", "credit_days")


_ZERO_KEYS = {
    "advance_pct": r"advance|advanc|adv\b|एडवांस|अडवांस|अॅडव्हान्स|ॲडव्हान्स|अग्रिम|अडव्हान्स|पेशगी|आगाऊ",
    "credit_days": r"credit|क्रेडिट|क्रेडीट|उधार|उधारी|उधारि",
    "freight_amount": r"freight|delivery|transport|cartage|भाडे|भाड़ा|भाडा|किराया|वाहतूक|डिलिव्हरी|डिलीवरी",
    "loading_amount": r"loading|unloading|लोडिंग|अनलोडिंग|उतराई|चढ़ाई|चढाई",
}
_ZERO_WORDS = r"no\b|nil\b|zero|nahi|nahin|nahi\b|without|free\b|included|नाही|नहीं|निल|शून्य|मोफत|समाविष्ट|शामिल|बिना|विना|नको"


def zero_in_words(field: str, text: str) -> bool:
    """A stated zero ("no advance", "advance नाही", "freight free/included") is in the text even though the
    digit 0 is not: the field word and a no/nil/zero word within 30 characters of each other, either order."""
    key = _ZERO_KEYS.get(field)
    if not key:
        return False
    t = text.lower()
    return bool(
        re.search(rf"(?:{key})[^\n\d]{{0,30}}(?:{_ZERO_WORDS})|(?:{_ZERO_WORDS})[^\n\d]{{0,30}}(?:{key})", t)
    )


def zero_digit_near(field: str, text: str) -> bool:
    """A written zero that belongs to the field: for each bare 0, the field word within 30 characters before it ("credit days 0",
    "advance: 0%") or within 15 after it ("0 din credit", "0% advance"), with no other field's word in between."""
    key = _ZERO_KEYS.get(field)
    if not key:
        return False
    others = "|".join(v for k, v in _ZERO_KEYS.items() if k != field)
    t = text.lower()
    for z in re.finditer(r"(?<![\d.,])[0०](?![\d.,]*\d)", t):
        before = t[max(0, z.start() - 40): z.start()]
        for m in re.finditer(key, before):
            gap = before[m.end():]
            if len(gap) <= 30 and "\n" not in gap and not re.search(r"\d", gap) and not re.search(others, gap):
                return True
        after = t[z.end(): z.end() + 30]
        m = re.search(key, after)
        if m:
            gap = after[: m.start()]
            if len(gap) <= 15 + 8 and "\n" not in gap and not re.search(r"\d", gap) and not re.search(others, gap):
                return True
    return False


def zero_supported(field: str, text: str) -> bool:
    """Does the text itself state a zero for this field, in words or as a digit next to the field's own word? agent's grounding should
    accept advance_pct/credit_days/freight_amount/loading_amount = 0 only when this is True (and never because some other 0 is in the text)."""
    return zero_in_words(field, text) or zero_digit_near(field, text)


def _grounded(value: float, text: str, words: list[float], field: str = "") -> bool:
    if value == 0 and zero_in_words(field, text):
        return True
    return grounds(value, text)[0] or any(abs(w - value) <= 0.01 for w in words)


DATE_FIELDS = ("delivery_date", "valid_until")


def _ref_date(ref) -> date:  # noqa: F821 CI lint: behaviour-neutral, 2026-12-19
    from datetime import date

    if isinstance(ref, date):
        return ref
    try:
        return date.fromisoformat(str(ref)[:10])
    except ValueError:
        return date.today()


def fix_years(lines: list[dict], text: str, ref=None) -> None:
    """A date the supplier wrote without a year ("24 Dec") comes back from the model with a guessed year (2024). When the year
    is not in the text, the year is the message's own, or the next one when the date would then lie before the message
    (the same rule `resolve_date` applies on the GLiNER2 path)."""
    from datetime import date

    today = _ref_date(ref)
    for ln in lines:
        for f in DATE_FIELDS:
            v = ln.get(f)
            if not isinstance(v, str):
                continue
            try:
                d = date.fromisoformat(v)
            except ValueError:
                continue
            if str(d.year) in text:
                continue
            try:
                d = d.replace(year=today.year)
                if d < today:
                    d = d.replace(year=today.year + 1)
            except ValueError:  # 29 Feb
                continue
            ln[f] = d.isoformat()


def ground_lines(lines: list[dict], text: str, ref=None) -> tuple[list[dict], list[dict]]:
    """Null every numeric field the source text does not contain. Returns (lines, dropped).
    Dates written without a year get the message's year (`fix_years`; `ref` = the message timestamp, today when absent)."""
    fix_years(lines, text, ref)
    words = [n.value for n in parse_numbers(text)]
    dropped: list[dict] = []
    for ln in lines:
        for f in NUMERIC:
            v = ln.get(f)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and not _grounded(float(v), text, words, f):
                dropped.append({"field": f, "value": v, "raw_item": ln.get("raw_item")})
                ln[f] = None
        g = ln.get("gst_rate")  # 0.18 is grounded by "18" or "18%" in the text
        if isinstance(g, (int, float)) and not _grounded(round(float(g) * 100, 4), text, words):
            dropped.append({"field": "gst_rate", "value": g, "raw_item": ln.get("raw_item")})
            ln["gst_rate"] = None
    return lines, dropped


def parse_lines(out: str) -> list[dict]:
    m = re.search(r"\[.*\]", out, re.DOTALL)
    try:
        return [d for d in json.loads(m.group(0)) if isinstance(d, dict)] if m else []
    except json.JSONDecodeError:
        return []


def extract_text(text: str, *, model: str = GEMMA, kind: str | None = None, ref=None) -> tuple[list[dict], list[dict]]:
    """(grounded lines, dropped fields) from already-read text."""
    prompt = f"{PROMPT.read_text()}\n\nSupplier message (read to text):\n{text}\n\nReturn the JSON array only."
    out = chat_text(prompt, model=model, max_tokens=1500, timeout=60, tag="extract", call="extract")
    lines, dropped = ground_lines(parse_lines(out), text, ref)
    from molbhav.intake.silent_terms import apply

    if kind in ("pdf", "text"):  # OCR and speech garble the very words these checks look for
        lines, _cleared = apply(lines, text)  # "not stated" terms are not a doubt: they do not count as dropped
    return lines, dropped


def gemma_reader(msg: InboundMessage) -> list[dict]:
    """eval Reader: SIE read (cached) -> Gemma fields -> grounding. `gemma_reader.last_dropped`
    holds the fields the grounding rule nulled for the last message."""
    from molbhav.intake.read import read

    text = read(msg, lang_hint=msg.lang).text or ""
    if not text.strip():
        return []
    lines, dropped = extract_text(text, kind=msg.kind)
    gemma_reader.last_dropped = dropped  # type: ignore[attr-defined]
    return lines
