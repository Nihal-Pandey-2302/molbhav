"""FA43: a delivery date the supplier wrote as a relative phrase ("agle mahine ki 10 tak", "do hafte baad", "next month 10th",
"पुढच्या आठवड्यात", "3 din mein"), resolved against the message's own date. The reader (SIE) leaves delivery_date empty for these,
so a later date slipped past the FA40 check. This is plain code: a phrase it does not know gives None, never a guess."""

from __future__ import annotations

import re
from datetime import date, timedelta

_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "dus": 10,
        "don": 2, "tin": 3, "chaar ": 4, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10,
        "एक": 1, "दो": 2, "दोन": 2, "तीन": 3, "चार": 4, "पाच": 5, "पांच": 5, "सात": 7, "दस": 10, "दहा": 10}
_I = re.IGNORECASE
_N = r"(\d{1,2}|" + "|".join(sorted((re.escape(k.strip()) for k in _NUM), key=len, reverse=True)) + r")"

_NEXT_MONTH = r"(?:next\s+month|agle\s+(?:mahine|mahina|maheene)|agla\s+(?:mahina|mahine)|pudh?chya\s+mahin\S*|pudhil\s+mahin\S*|अगले\s+महीने|अगले\s+माह|पुढच्या\s+महिन्य\S*|पुढील\s+महिन्य\S*)"
_DAYNUM = r"(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:tarikh|tareekh|tarikhela|tak|ko|ki|ke|तारीख|तारखे\S*|तक|को)?"
_WEEKS = r"(?:hafte?|haphte?|hafta|week|weeks|हफ्ते?|हफ़्ते?|आठवड\S*|saptah|सप्ताह)"
_DAYS = r"(?:din|dinon|days?|divas|दिन|दिवस\S*|दिवसा\S*|दिनों)"
_AFTER = r"(?:baad|bad|mein|me|later|after|nantar|नंतर|बाद|में|मध्ये|दिवसांनी|हफ्तों\s*में)"


_PAYMENT = re.compile(r"credit|payment|paisa|paise|udhar|udhaar|advance|pay\b|bhugtan|उधार|क्रेडिट|पेमेंट|पैसे|पेमेंट", re.IGNORECASE)


def _num(tok: str) -> int | None:
    t = tok.translate(_DEV).strip().lower()
    return int(t) if t.isdigit() else _NUM.get(t)


def _month_day(ref: date, months: int, day: int) -> date | None:
    y, m = ref.year, ref.month + months
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    try:
        return date(y, m, day)
    except ValueError:
        return None


def resolve(text: str, ref: date) -> str | None:
    """ISO date a relative phrase in `text` stands for, counted from `ref` (the message date); None when there is none."""
    t = (text or "").translate(_DEV)
    # "next month 10th", "agle mahine ki 10 tak", "पुढच्या महिन्यात १० तारखेला"
    m = re.search(_NEXT_MONTH + r"[^\d]{0,14}" + _DAYNUM, t, _I) or re.search(r"\b" + _DAYNUM + r"\s*(?:of\s+)?" + _NEXT_MONTH, t, _I)
    if m:
        d = _month_day(ref, 1, int(m.group(1)))
        return d.isoformat() if d else None
    if re.search(_NEXT_MONTH, t, _I):  # a month with no day: the first of it is the earliest it can be, asked rather than guessed
        d = _month_day(ref, 1, 1)
        return d.isoformat() if d else None
    # "do hafte baad", "in 2 weeks", "2 आठवड्यांनंतर", "3 दिवसांनी", "5 din mein": never a payment term
    for unit, kw in ((_WEEKS, "weeks"), (_DAYS, "days")):
        m = re.search(r"(?:in\s+)?" + _N + r"\s*" + unit + r"\S*\s*(?:" + _AFTER + r")?", t, _I)
        if not m or not _num(m.group(1)) or _PAYMENT.search(t[max(0, m.start() - 20):m.end() + 25]):
            continue
        if (re.search(r"\bin\s+" + _N + r"\s*" + unit, t, _I) or re.search(unit + r"\S*\s*" + _AFTER, t, _I)
                or "दिवसांनी" in t or "आठवड्यांनी" in t):
            return (ref + timedelta(**{kw: _num(m.group(1))})).isoformat()
    if re.search(r"\b(?:next\s+week|agle\s+hafte|agla\s+hafta|agle\s+saptah|pudh?chya\s+(?:aathvdya|athvdya)\S*)\b|अगले\s+(?:हफ्ते|हफ़्ते|सप्ताह)|पुढच्या\s+आठवड्य\S*|पुढील\s+आठवड्य\S*", t, _I):
        return (ref + timedelta(days=7)).isoformat()
    if re.search(r"\b(?:parso|parson|day\s+after\s+tomorrow)\b|परसों|परवा", t, _I):
        return (ref + timedelta(days=2)).isoformat()
    return None
