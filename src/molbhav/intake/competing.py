"""FS41: two quotes for the same item in one document (two suppliers on one sheet, two dated quotes, a quote and its revision).

The extractors emit one line per quote, or silently only the later one. Nothing downstream may pick one of them unasked:
`mark` tags every line of such a group with `spans["_competing"] = {group, of, label}` (the underscore key has a prior example in
`_fuzzy`), and `question` writes the question that asks the supplier which one stands. Numbers in the question come from the
lines, never from a model. Works on QuoteLine objects and on the dict form the cascade readers return."""

from __future__ import annotations

import re

MARKER = re.compile(
    r"(?:quot(?:e|ation)\s*(?:no\.?|#)?\s*[\w/-]*\s*(?:dated|dt\.?|date)?\s*[:\-]?\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|dated\s*:?\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|revised[^\n]{0,40}|replaces[^\n]{0,30}|option\s*\d+|quote\s+[A-Z]\b|"
    r"quotation\s*(?:no\.?|#)?\s*[\w/-]+)", re.IGNORECASE)


def _get(ln, f):
    return ln.get(f) if isinstance(ln, dict) else getattr(ln, f, None)


def _key(ln) -> tuple:
    from molbhav.sie.ask_scope import content

    return (frozenset(content(_get(ln, "raw_item") or "")), _get(ln, "rate_unit"), _get(ln, "qty_unit"))


def groups(lines: list) -> list[list[int]]:
    """Indexes of lines that quote the same item in the same unit at different rates."""
    by: dict[tuple, list[int]] = {}
    for i, ln in enumerate(lines):
        if _get(ln, "rate") is not None and _key(ln)[0]:
            by.setdefault(_key(ln), []).append(i)
    return [ix for ix in by.values() if len({float(_get(lines[i], "rate")) for i in ix}) > 1]


def _label(text: str, start: int, prev_end: int) -> str:
    """What the sheet calls this quote: the last marker (a date, a quotation number, "REVISED", "Option 2") between the previous
    quote's item and this one's, else the nearest non-empty line above the item (a supplier's name)."""
    seg = text[max(prev_end, 0):start]
    found = list(MARKER.finditer(seg))
    if found:
        return re.sub(r"\s+", " ", found[-1].group()).strip(" :-")
    above = [x.strip() for x in seg.splitlines() if x.strip()]
    return above[-1][:60] if above else ""


def mark(lines: list, text: str) -> list:
    """Tag the lines of each competing group; returns `lines` (changed in place)."""
    for g, ix in enumerate(groups(lines), 1):
        ordered = sorted(ix, key=lambda i: ((_get(lines[i], "spans") or {}).get("raw_item") or {}).get("start", i))
        prev = 0
        for n, i in enumerate(ordered, 1):
            sp = (_get(lines[i], "spans") or {}).get("raw_item") or {}
            lab = _label(text, sp["start"], prev) if "start" in sp else ""
            prev = sp.get("end", prev)
            if isinstance(lines[i], dict):
                if not isinstance(lines[i].get("spans"), dict):
                    lines[i]["spans"] = {}
                spans = lines[i]["spans"]
            else:
                spans = lines[i].spans
            spans["_competing"] = {"group": g, "n": n, "of": len(ordered), "label": lab}
    return lines


_UNPLACED = {
    "en": "Your message also has {ps} that I could not match to an item. I read one quote{mine}. Is {ps} a second quote? Please tell me the item and rate.",
    "hinglish": "Aapke message mein {ps} bhi hai jo main kisi item se match nahi kar paya. Maine ek quote padha{mine}. Kya {ps} doosra quote hai? Kripya item aur rate batayein.",
    "hi": "आपके संदेश में {ps} भी है जिसे मैं किसी आइटम से नहीं मिला पाया। मैंने एक कोटेशन पढ़ा{mine}। क्या {ps} दूसरा कोटेशन है? कृपया आइटम और रेट बताइए।",
    "mr": "तुमच्या संदेशात {ps} असेही आहे, जे मला कोणत्याही आयटमशी जुळवता आले नाही. मी एक कोटेशन वाचले{mine}. {ps} हे दुसरे कोटेशन आहे का? कृपया आयटम आणि दर सांगा.",
}
_MINE = {"en": " for {item} at Rs {rate}", "hinglish": " ({item}, Rs {rate})", "hi": " ({item}, Rs {rate})", "mr": " ({item}, Rs {rate})"}
_SEVERAL = {
    "en": "Your message has {n} different rates for {item}: {parts}. Which one is your rate now?",
    "hinglish": "Aapke message mein {item} ke {n} alag rate hain: {parts}. Ab aapka rate kaunsa hai?",
    "hi": "आपके संदेश में {item} के {n} अलग रेट हैं: {parts}। अब आपका रेट कौन सा है?",
    "mr": "तुमच्या संदेशात {item} चे {n} वेगवेगळे दर आहेत: {parts}. आता तुमचा दर कोणता?",
}
_PER = {"en": "per", "hinglish": "per", "hi": "प्रति", "mr": "प्रति"}


def question(lines: list, lang: str = "en") -> str | None:
    """The one question that resolves a competing group, or None when there is none. In the thread's language
    (en, hinglish, hi, mr; anything else is English). The figures are the supplier's own, formatted by code."""
    lang = lang if lang in _UNPLACED else "en"
    for ln in lines:
        c = (_get(ln, "spans") or {}).get("_competing") or {}
        if c.get("unplaced"):
            ps = ", ".join(f"Rs {p:,.0f}" for p in c["unplaced"])
            have = _get(ln, "rate")
            mine = _MINE[lang].format(item=_get(ln, "raw_item"), rate=f"{float(have):,.0f}") if have is not None and _get(ln, "raw_item") else ""
            return _UNPLACED[lang].format(ps=ps, mine=mine)
    for ix in groups(lines):
        parts = []
        for i in ix:
            c = (_get(lines[i], "spans") or {}).get("_competing") or {}
            rate = _get(lines[i], "rate")
            unit = _get(lines[i], "rate_unit") or ""
            parts.append(f"Rs {float(rate):,.0f} {_PER[lang]} {unit}".strip() + (f" ({c['label']})" if c.get("label") else ""))
        item = _get(lines[ix[0]], "raw_item") or "this item"
        return _SEVERAL[lang].format(n=len(ix), item=item, parts="; ".join(parts))
    return None


def restore(out: list, rules: list) -> list:
    """The cascade answered with fewer distinct rates for an item than the rules reader found quoted for it (the model kept only
    the later of two quotes). Add the rules reader's lines for the missing rates; the rules lines carry their spans."""
    from dataclasses import asdict

    have = {(_key(ln)[0], float(_get(ln, "rate"))) for ln in out if _get(ln, "rate") is not None}
    add = []
    for ix in groups(rules):
        for i in ix:
            r = rules[i]
            if (_key(r)[0], float(_get(r, "rate"))) not in have:
                add.append(asdict(r) if not isinstance(r, dict) else dict(r))
    return [*out, *add]


def finish(out: list, rules: list | None, text: str) -> list:
    """The cascade's last step: restore a quote the model dropped, mark every competing group, copy the sheet's labels (a date, a
    "REVISED") from the rules lines, which know where each quote sits in the text."""
    if not rules:
        return flag_unplaced(mark(out, text), text)
    mark(rules, text)
    out = restore(out, rules)
    mark(out, text)
    label = {float(r.rate): r.spans["_competing"]["label"] for r in rules if "_competing" in r.spans and r.rate is not None}
    for ln in out:
        c = (ln.get("spans") or {}).get("_competing") if isinstance(ln, dict) else None
        if c and ln.get("rate") is not None and not c["label"]:
            c["label"] = label.get(float(ln["rate"]), "")
    return flag_unplaced(out, text, rules)  # a price the rules reader placed on a line is not unplaced


# ---- a price in the text that no line explains (the second quote of a two-quote sheet that an extractor did not return)

_PER_UNIT = re.compile(
    r"^\W{0,12}(?:per|प्रति|प्रती|/|@)\s*(?:1\s*)?(?:kg|ton|tonne|tons|mt|quintal|qtl|bag|bags|piece|pc|nos?|rod|bundle|brass|cft|litre|ltr|टन|किलो|क्विंटल|बॅग|बैग|नग|ब्रास)",
    re.IGNORECASE)
# a price per unit that is not a second quote of ours: another buyer's or a competitor's price, an old/reference price, the buyer's own
# offer quoted back or declined, a freight or loading charge per unit
_NOT_A_QUOTE = re.compile(
    r"ek aur (?:buyer|builder|customer|party)|another (?:buyer|builder|customer|supplier|vendor)|other (?:buyer|builder|customer)s?|"
    r"dusra|दुसरा|दूसरा|एक और|competitor|pichl[ae]|last (?:time|rate|price|month)|old (?:rate|price)|previous|earlier|purana|"
    r"freight|loading|unloading|cartage|transport|भाड़ा|भाडे|लोडिंग|extra at actual|"
    r"\baap(?:ka|ki|ke)?\b|\byour\b|\btum(?:ch[aeiy]|hara|hari)\b|आपका|आपकी|आपके|आप\b|तुमच[ाीे]|तुमचं|तुम्हारा|"
    r"खरीदार|खरेदीदार|दूसरे|दुसऱ्या|buyers?\s+(?:ka|ke|ki|wale|ne)|(?:wale|other)\s+buyers?|\btotal\b|एकूण|कुल|कमी आहे|खूप कमी|"
    r"offer|प्रस्ताव|ऑफर|counter|wala rate|वाला रेट|"
    r"cannot|can't|can not|unable|nahi\b|nahin|नहीं|नाही|kam hai|as low as|come close|de paa|not able|too low|thoda kam",
    re.IGNORECASE)
_RATE_WORD = re.compile(r"(?:rate|price|दर|रेट|भाव|rs\.?|inr|₹|rupees?|रुपये|रू\.?|@)\s*[:=\-]?\s*(?:rs\.?|₹|inr)?\s*$", re.IGNORECASE)
_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)"
_CURRENCY = re.compile(r"(?:rs\.?|₹|inr|रु\.?|रू\.?|रुपये|रुपए|rupees?)\s*" + _AMOUNT, re.IGNORECASE)
_UNIT = r"(?:kg|kgs|ton|tons|tonne|tonnes|mt|mts|quintal|qtl|bag|bags|piece|pcs?|nos?|rod|rods|bundle|brass|cft|litre|ltr|टन|किलो|क्विंटल|बॅग|बैग|नग|ब्रास)"
_PERUNIT = re.compile(_AMOUNT + r"\s*(?:/-)?\s*(?:(?:per|प्रति|प्रती|/|@)\s*(?:1\s*)?" + _UNIT + r"|p\.?\s?m\.?\s?t\b\.?|pmt\b)", re.IGNORECASE)
_USED = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")


def _written_prices(text: str):
    """(value, start, end) of every amount with a currency mark before it (Rs, Rs., ₹, INR, रु) or a per-unit word after it (per tonne,
    /MT, PMT, प्रति, /bag, p.m.t.). Both spellings with or without a space."""
    for rx in (_CURRENCY, _PERUNIT):
        for m in rx.finditer(text):
            raw = m.group(1).rstrip(",")
            try:
                v = float(raw.replace(",", ""))
            except ValueError:
                continue
            if rx is _PERUNIT and not re.search(r"(?i)(?:per|/|@|pmt|p\.?\s?m\.?\s?t|प्रति|प्रती)", m.group(0)):
                continue
            yield v, m.start(1), m.end(1)


_UNIT_FACTORS = (1.0, 1000.0, 1 / 1000.0, 10.0, 0.1, 100.0, 0.01)  # kg/tonne/quintal
_GST_FACTORS = (1.0, 1.05, 1.12, 1.18, 1.28, 1 / 1.05, 1 / 1.12, 1 / 1.18, 1 / 1.28)


def _same_price(v: float, rates: set[float]) -> bool:
    """v is a line's rate in another unit (kg, quintal, tonne) or with GST added or taken off, within rounding."""
    for r in rates:
        for u in _UNIT_FACTORS:
            for g in _GST_FACTORS:
                w = r * u * g
                if w and abs(v - w) <= max(1.0, 0.001 * w):
                    return True
    return False


def unplaced_prices(text: str, lines: list, known: list | None = None) -> list[float]:
    """Price-sized numbers (>= 100) in the text that no extracted line uses, outside specs (12 mm, Fe500, %), ids and phone numbers.
    Used only when there is at least one line: a text with nothing extracted already goes to the owner as unreadable."""
    from molbhav.intake.cascade import _SPEC
    from molbhav.intake.numbers import parse_numbers

    if not lines or not text:
        return []
    if any(_get(ln, "rate") is None for ln in lines):
        return []  # a line without a rate may own the price (the model missed it; the rules or the owner's ask fill it): not a second quote
    from molbhav.intake.junk import INJECTION

    if INJECTION.search(text):
        return []  # held by the upload checks, never read as a quote
    used = {float(v) for ln in [*lines, *(known or [])] for f in _USED if (v := _get(ln, f)) is not None}
    rates = {float(r) for ln in [*lines, *(known or [])] if (r := _get(ln, "rate")) is not None}
    rates |= {float(_get(ln, "rate")) * float(_get(ln, "qty")) for ln in [*lines, *(known or [])]
              if _get(ln, "rate") is not None and _get(ln, "qty")}  # the total (rate x quantity) is not a second quote
    for ln in lines:
        gr = _get(ln, "gst_rate")
        if gr:
            used.add(round(gr * 100, 2))
    out: list[float] = []
    for v, a, b in _written_prices(text):  # currency-marked or per-unit amounts, found by pattern whatever the number parser did
        if v < 100 or any(abs(v - u) < 1.0 for u in used) or _NOT_A_QUOTE.search(text[max(0, a - 55): b + 40]):
            continue
        if text[b: b + 1] == "%" or v in out or _same_price(v, rates):
            continue
        out.append(v)
    for n in parse_numbers(text):
        v = float(n.value)
        near = text[max(0, n.start - 10): n.end + 14]
        before = text[max(0, n.start - 2): n.start]
        if v < 100 or any(abs(v - u) < 1.0 for u in used) or _same_price(v, rates) or _SPEC.search(near):  # within a rupee: the same price, rounded in a table
            continue
        if not _PER_UNIT.search(text[n.end: n.end + 24]) and not _RATE_WORD.search(text[max(0, n.start - 24): n.start]):
            continue  # only a price per unit ("... per tonne", "/kg") can be a second quote's rate; freight, loading and advance are other fields
        if _NOT_A_QUOTE.search(text[max(0, n.start - 55): n.end + 40]):
            continue
        if re.search(r"[A-Za-z/#-]$", before) or (v >= 100000 and "," not in text[n.start:n.end]):
            continue  # an id such as Q-101 or a 6+ digit code (pin code, phone), not a price
        if v not in out:
            out.append(v)
    return out


def flag_unplaced(lines: list, text: str, known: list | None = None) -> list:
    """Tag every line `spans["_competing"]` with `unplaced=[...]` when the text carries prices no line explains: the sheet may hold a second
    quote the extractor did not return. Never leaves one unmarked line standing for a two-quote document."""
    prices = unplaced_prices(text, lines, known)
    if not prices:
        return lines
    for ln in lines:
        spans = ln.setdefault("spans", {}) if isinstance(ln, dict) else ln.spans
        if not isinstance(spans, dict):
            continue
        c = spans.setdefault("_competing", {"group": 0, "n": 1, "of": 1, "label": ""})
        c["unplaced"] = prices
    return lines
