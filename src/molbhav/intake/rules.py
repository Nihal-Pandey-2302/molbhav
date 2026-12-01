"""Rule-based quote extraction for Hindi, Marathi and Hinglish text.

Why this exists: GLiNER2 and gliner_multi return nothing useful on Devanagari words (they split
them into fragments; see bench/results/ner-compare-*). Numbers, units and keywords are regular
enough for rules, and the item is found by looking up the catalogue's own aliases (which world
wrote in en, hinglish, hi and mr). Every value keeps its span. Unstated fields stay None.
"""

from __future__ import annotations

import re
from dataclasses import asdict

from molbhav.contracts import InboundMessage, Item, QuoteLine, Span
from molbhav.intake.extract import _terms, resolve_date, unit_of
from molbhav.intake.numbers import Number, parse_numbers

_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_RATE_KW = re.compile(
    r"(?:rate|रेट|भाव|दर|bhav|bhaav|ab|अब|आता|price|@|₹|rs\.?|रुपये|रु\.?)\s*[:=-]?\s*$", re.IGNORECASE
)
_AFTER_NON_RATE = re.compile(
    r"^\s*(?:%|percent|din\b|days?\b|दिन|दिवस|mm\b|एमएम|मिमी|number\b|no\b|नंबर)", re.IGNORECASE
)
_CONTEXT_NON_RATE = re.compile(
    r"(?:gst|जीएसटी|freight|भाड़ा|भाडा|वाहतूक|loading|लोडिंग|advance|एडवांस|credit|उधार|fe|फे)"
    r"\s*[:=-]?\s*(?:₹|rs\.?|रु\.?)?\s*$",
    re.IGNORECASE,
)
_PER_BEFORE = re.compile(r"(?:per|प्रति|/|ka|का|चा|की|ची|के)\s*$", re.IGNORECASE)
_UNIT_AFTER = re.compile(r"^\s*(?:per|प्रति|/|ka|का|चा)?\s*", re.IGNORECASE)
_GRADE = re.compile(r"fe\s?-?\s?(?:500|550|600)\s?d?|\bppc\b|\bopc\b(?:\s?\d{2})?", re.IGNORECASE)
_ON_DELIVERY = re.compile(
    r"delivery\s*(?:par|pe|per|pe\b)|on delivery|cod\b|डिलीवरी\s*पर|डिलिव्हरीला|पर डिलीवरी|cash on",
    re.IGNORECASE,
)
_VALID = re.compile(
    r"(kal|aaj|parso|today|tomorrow|कल|आज|परसों|उद्या)\s*(?:tak|तक|पर्यंत)?\s*(?:valid|वैध|मान्य)",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"(?<!\d)\.(?!\d)|[।\n;]")


def _norm(text: str) -> str:
    return text.translate(_DEV).lower()  # same length: offsets stay valid


class AliasIndex:
    """Longest-first alias lookup over the catalogue (names and aliases)."""

    def __init__(self, catalogue: list[Item] | dict[str, Item]):
        items = list(catalogue.values()) if isinstance(catalogue, dict) else catalogue
        self.by_alias: dict[str, set[str]] = {}
        self.items = {i.sku: i for i in items}
        for i in items:
            for a in [i.name, *i.aliases]:
                key = re.sub(r"\s+", " ", _norm(a)).strip()
                if len(key) >= 3:
                    self.by_alias.setdefault(key, set()).add(i.sku)
        self.patterns = sorted(self.by_alias, key=len, reverse=True)
        self.rx = {a: re.compile(r"\s*".join(map(re.escape, a.split()))) for a in self.patterns}

    def find(self, text: str) -> list[tuple[int, int, str]]:
        t, taken, hits = _norm(text), [False] * (len(text) + 1), []
        for a in self.patterns:
            for m in self.rx[a].finditer(t):
                if m.start() > 0 and t[m.start() - 1].isalnum() and a[0].isalnum():
                    continue
                if any(taken[m.start() : m.end()]):
                    continue
                for k in range(m.start(), m.end()):
                    taken[k] = True
                hits.append((m.start(), m.end(), a))
        return sorted(hits)


def _span(msg_id: str, text: str, s: int, e: int) -> dict:
    return asdict(Span(msg_id, s, e, text[s:e]))


def _rate_candidate(text: str, nums: list[Number], skip: list[tuple[int, int]]):
    for n in nums:
        if any(a <= n.start < b for a, b in skip):
            continue
        before, after = text[max(0, n.start - 16) : n.start], text[n.end : n.end + 24]
        if _CONTEXT_NON_RATE.search(before) or (
            _AFTER_NON_RATE.match(after) and not n.money_marked
        ):
            continue
        has_unit = unit_of(after[:14]) and _UNIT_AFTER.match(after)
        if n.money_marked or _RATE_KW.search(before) or (has_unit and _PER_BEFORE.search(before)):
            return n
        if unit_of(after[:14]) and re.match(r"^\s*(?:per|प्रति|/|ka|का|चा)", after, re.IGNORECASE):
            return n
    return None


def extract_rules(
    msg: InboundMessage, catalogue: list[Item] | dict[str, Item], index: AliasIndex | None = None
) -> list[QuoteLine]:
    text = msg.text or msg.raw_text or ""
    if not text.strip():
        return []
    ix = index or AliasIndex(catalogue)
    hits = ix.find(text)
    nums = parse_numbers(text)
    if not hits:
        windows = [(0, len(text), None)]
    else:
        windows = [
            (h[0] if k else 0, hits[k + 1][0] if k + 1 < len(hits) else len(text), h)
            for k, h in enumerate(hits)
        ]
    out: list[QuoteLine] = []
    for k, (lo, hi, hit) in enumerate(windows):
        seg_nums = [n for n in nums if lo <= n.start < hi]
        skip = [(hit[0], hit[1])] if hit else []
        raw = text[hit[0] : hit[1]] if hit else ""
        ql = QuoteLine(f"{msg.msg_id}-q{k + 1}", msg.supplier_id, raw, extracted_by="regex")
        if hit:
            ql.spans["raw_item"] = _span(msg.msg_id, text, hit[0], hit[1])
            skus = ix.by_alias[hit[2]]
            if len(skus) == 1:
                it = ix.items[next(iter(skus))]
                ql.brand, ql.grade = it.brand, it.grade
        rate = _rate_candidate(text, seg_nums, skip)
        if rate:
            ql.rate = rate.value
            ql.spans["rate"] = _span(msg.msg_id, text, rate.start, rate.end)
            after = text[rate.end : rate.end + 30]
            m = re.search(
                r"(?:per|प्रति|/|ka|का|चा|की|ची|के)\s*(\S+)|^\s*(?:rs\.?|रुपये|रुपए|₹)?\s*(\S+)",
                after,
                re.IGNORECASE,
            )
            ql.rate_unit = unit_of(m.group(0)) if m else None
            if ql.rate_unit is None:
                ql.rate_unit = unit_of(after)
            # a quantity: a number followed by a unit and not the rate
        for n in seg_nums:
            if n is rate or any(a <= n.start < b for a, b in skip):
                continue
            after = text[n.end : n.end + 12]
            before = text[max(0, n.start - 8) : n.start]
            if (
                ql.qty is None
                and unit_of(after)
                and not _PER_BEFORE.search(before)
                and not n.money_marked
                and not _AFTER_NON_RATE.match(after)
                and not _CONTEXT_NON_RATE.search(text[max(0, n.start - 16) : n.start])
            ):
                ql.qty, ql.qty_unit = n.value, unit_of(after)
                ql.spans["qty"] = _span(msg.msg_id, text, n.start, n.end)
        seg = text[lo:hi] if len(windows) > 1 else text
        off = lo if len(windows) > 1 else 0
        _terms(ql, text, off, off + len(seg), msg)
        if ql.grade is None:
            g = _GRADE.search(seg)
            if g:
                ql.grade = re.sub(r"\s+", "", g.group()).upper().replace("-", "")
                ql.spans["grade"] = _span(msg.msg_id, text, off + g.start(), off + g.end())
        if ql.advance_pct is None and _ON_DELIVERY.search(seg):
            ql.advance_pct, ql.credit_days = 0.0, 0
        v = _VALID.search(seg)
        if v:
            ql.valid_until = resolve_date(v.group(1), msg.ts)
        if ql.rate is not None or ql.raw_item:
            out.append(ql)
    return out
