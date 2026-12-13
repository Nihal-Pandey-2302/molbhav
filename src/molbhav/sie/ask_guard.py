"""What the Ask answer must resolve in code before it shows a figure: supplier names written in Devanagari, month
phrases, future cues. An unresolved scope (a supplier or a time phrase we could not pin down) is a decline, never a
wider answer. Plain Python; no model."""

from __future__ import annotations

import itertools
import re
from datetime import date, timedelta

_DEV = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n", "च": "c", "छ": "c", "ज": "j", "झ": "j", "ञ": "n", "ट": "t", "ठ": "t",
    "ड": "d", "ढ": "d", "ण": "n", "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n", "प": "p", "फ": "f", "ब": "b", "भ": "b",
    "म": "m", "र": "r", "ल": "l", "व": "v", "श": "s", "ष": "s", "स": "s", "ळ": "l", "ज़": "j", "फ़": "f", "ड़": "d",
}  # fmt: skip
_WORD = re.compile(r"[A-Za-zऀ-ॿ]+")


def skel(word: str) -> str:
    """A rough consonant skeleton shared by a Latin spelling and a Devanagari one: Patil / पाटील -> ptl, Sharma / शर्मा -> srm,
    brick / ब्रिक -> brk. Vowels, matras, h, y and doubled letters are dropped."""
    w = "".join(_DEV.get(c, c) if "ऀ" <= c <= "ॿ" else c.lower() for c in word)
    for a, b in (("sh", "s"), ("ch", "c"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("kh", "k"), ("gh", "g"), ("ph", "f"), ("ck", "k"), ("x", "ks")):
        w = w.replace(a, b)
    w = w.replace("q", "k").replace("w", "v")
    w = re.sub(r"c(?![ei])", "k", w)
    w = re.sub(r"[^a-z]", "", w)
    w = re.sub(r"[aeiouyh]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


def words(text: str) -> list[str]:
    return _WORD.findall(text)


def supplier_by_skeleton(text: str, orders: list[dict]) -> str | None:
    """A supplier named in Devanagari (or spelt loosely): two consecutive words of its name, or one distinctive word
    (4+ letters, not a product or business word), match the question's words by consonant skeleton."""
    from molbhav.sie.ask_facts import SUPPLIER_STOP

    qw = [skel(w) for w in words(text)]
    for sid, name in sorted({(r["supplier_id"], r["supplier"]) for r in orders}):
        nt = [t for t in re.split(r"\W+", name.lower()) if t]
        ns = [skel(t) for t in nt]
        for i in range(len(nt) - 1):
            if len(ns[i]) + len(ns[i + 1]) >= 3 and ns[i] and ns[i + 1] and any(qw[j] == ns[i] and qw[j + 1] == ns[i + 1] for j in range(len(qw) - 1)):  # fmt: skip
                return sid
        for t, k in zip(nt, ns, strict=True):
            if len(t) >= 4 and t not in SUPPLIER_STOP and len(k) >= 3 and k in qw:
                return sid
    return None


def strip_supplier_words(q: str, orders: list[dict], sup: str) -> str:
    """The question with the supplier's name removed, so a product word inside it ("Sai Brick & Block Works") is not
    taken as the item: the name's own words next to a matched distinctive word are blanked, in any script."""
    from molbhav.sie.ask_facts import SUPPLIER_STOP

    name = next((r["supplier"] for r in orders if r["supplier_id"] == sup), "")
    q = re.sub(re.escape(name), " ", q, flags=re.IGNORECASE)
    nt = [t for t in re.split(r"\W+", name.lower()) if t]
    distinct = {skel(t) for t in nt if t not in SUPPLIER_STOP and len(skel(t)) >= 2}
    product = {skel(t) for t in nt if t in SUPPLIER_STOP and len(skel(t)) >= 2}
    ms = list(_WORD.finditer(q))
    ks = [skel(m.group()) for m in ms]
    hit = [i for i, k in enumerate(ks) if k in distinct]
    # "Sai" is 3 letters and "Sai Brick" a bigram of the name: a name word next to a product word of the same name counts
    bi = {(skel(a), skel(b)) for a, b in itertools.pairwise(nt)}
    drop = set()
    for i, k in enumerate(ks):
        if k in product and any(abs(i - j) <= 2 for j in hit):
            drop.add(i)
        if i + 1 < len(ks) and (k, ks[i + 1]) in bi:
            drop.update({i, i + 1})
    out = list(q)
    for i in drop:
        out[ms[i].start() : ms[i].end()] = " " * (ms[i].end() - ms[i].start())
    return "".join(out)


# ---------------------------------------------------------------- time
_MONTHS = {
    1: r"jan(uary)?|जनवरी|जानेवारी", 2: r"feb(ruary)?|फरवरी|फेब्रुवारी", 3: r"march|मार्च", 4: r"apr(il)?|अप्रैल|एप्रिल|अप्रिल",
    5: r"may(?=\s+(mein|me|ka|ki|ke|महिन|का|की))|(?<=\bin )may|(?<=\bof )may|(?<=\bfor )may|मई|मे(?=\s*(महिन्यात|महिने|महीने))",
    6: r"june?|जून", 7: r"july?|जुलाई|जुलै", 8: r"aug(ust)?|अगस्त|ऑगस्ट", 9: r"sep(t(ember)?)?|सितंबर|सितम्बर|सप्टेंबर",
    10: r"oct(ober)?|अक्टूबर|ऑक्टोबर", 11: r"nov(ember)?|नवंबर|नवम्बर|नोव्हेंबर", 12: r"dec(ember)?|दिसंबर|दिसम्बर|डिसेंबर",
}  # fmt: skip
_UNRESOLVED = re.compile(r"\bq[1-4]\b|\bquarter|\bfortnight|तिमाही|\bhalf[- ]year|\bsemester", re.IGNORECASE)


def _month_range(y: int, m: int, today: date) -> tuple[str, str]:
    start = date(y, m, 1)
    end = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
    return start.isoformat(), min(end, today).isoformat()


def parse_period(q: str, today: date) -> tuple[tuple[str, str] | None, str | None]:
    """(range, None) when the question names a period we can resolve in code; (None, None) when it names none;
    (None, phrase) when it names a time we cannot resolve (a quarter, ...): the caller declines instead of widening."""
    low = q.lower()
    if m := _UNRESOLVED.search(low):
        return None, m.group()
    ym = re.search(r"\b(20\d\d)\b", low)
    for n, pat in _MONTHS.items():
        if re.search(rf"(?<![a-z]){pat}(?![a-z])", low):
            y = int(ym.group(1)) if ym else (today.year if n <= today.month else today.year - 1)
            if date(y, n, 1) > today:
                return None, "a month in the future"
            return _month_range(y, n, today), None
    if re.search(r"last year|pichle saal|पिछले साल|मागच्या वर्षी|गेल्या वर्षी", low):
        return f"{today.year - 1}-01-01", f"{today.year - 1}-12-31"
    if ym:
        return f"{ym.group(1)}-01-01", min(date(int(ym.group(1)), 12, 31), today).isoformat()
    if re.search(r"last week|pichle hafte|पिछले हफ्ते|मागच्या आठवड्यात", low):
        mon = today - timedelta(days=today.weekday() + 7)
        return mon.isoformat(), (mon + timedelta(days=6)).isoformat()
    if re.search(r"this week|is hafte|इस हफ्ते|या आठवड्यात", low):
        return (today - timedelta(days=today.weekday())).isoformat(), today.isoformat()
    if n := re.search(r"(?:last|past|pichle|पिछले)\s+(\d+)\s+(day|days|week|weeks|month|months|din|हफ्ते|महीने)", low):
        k = int(n.group(1)) * {"d": 1, "w": 7, "h": 7, "m": 30}.get(n.group(2)[0] if n.group(2) != "din" else "d", 1)
        return (today - timedelta(days=k)).isoformat(), today.isoformat()
    return None, None


FUTURE = re.compile(
    r"\bwill\b|\bgoing to\b|\bexpect|\bforecast|\bpredict|\bnext (month|week|year|quarter|time|order)\b|\bhoga\b|\bhogi\b|\bhoge\b|\bpadega\b|\blagega\b|"
    r"होगा|होगी|होंगे|पड़ेगा|लगेगा|आगे|अगले|होईल|पडेल|लागेल|येणार|पुढील|पुढच्या|आगामी",
    re.IGNORECASE,
)


def future_cue(q: str) -> bool:
    return bool(FUTURE.search(q))
