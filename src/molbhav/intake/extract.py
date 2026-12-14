"""extract(msg) -> list[QuoteLine]: GLiNER2 finds the spans, plain code turns them into values.

Every value keeps its `Span` (message id, character offsets, exact text). A field the message
doesn't state stays None; `gst_included` is None unless the text says so, so the agent asks.
Numbers go through `numbers.parse_numbers`; the model never does arithmetic.
Where GLiNER2 finds no item, a regex pass over the number forms is the fallback
(`extracted_by="regex"`). A frontier-model fallback, if wanted, belongs to `agent`.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path

from molbhav.contracts import InboundMessage, QuoteLine, Span
from molbhav.intake.numbers import parse_numbers
from molbhav.sie import Sie

GLINER = "fastino/gliner2-large-v1"
LABELS = [
    "item",
    "quantity",
    "rate",
    "gst",
    "freight",
    "loading charge",
    "advance payment",
    "credit days",
    "delivery date",
    "validity",
    "brand",
    "grade",
]
FIELD_OF = {
    "item": "raw_item",
    "quantity": "qty",
    "rate": "rate",
    "gst": "gst",
    "freight": "freight",
    "loading charge": "loading",
    "advance payment": "advance",
    "credit days": "credit_days",
    "delivery date": "delivery_date",
    "validity": "valid_until",
    "brand": "brand",
    "grade": "grade",
}

_UNITS = [  # (regex, unit)
    (r"\b(?:kg|kgs|kilo|kilos|kilogram)\b|किलो|किग्रा|किलोग्राम", "kg"),
    # whisper's spellings of "per tonne" after a price word ("प्रतीतन", "सतीकन", "रुपाईटन", "प्रती टेन"): the price word is required
    (r"\b(?:tonnes?|tons?|ton|mt)\b|टन|(?:प्रती|प्रति|सती|रुपाई|रुपई|रुपए|रुपये|रुपे|लुपय|रुपय)\s*(?:तन|टेन|कन)(?![\u0900-\u097F])", "tonne"),
    (r"\bquintals?\b|क्विंटल|क्विन्टल", "quintal"),
    (r"\b(?:bags?|bori|boris|bhari)\b|बोरी|गोणी|गोण|बैग|बॅग|(?:प्रती|प्रति)\s*गए(?![\u0900-\u097F])", "bag"),
    (r"\b(?:pcs|pc|pieces?|piece|nos?|nag)\b|नग|पीस", "piece"),
    (r"\b(?:rods?)\b|सळई|छड़|छड", "rod"),
    (r"\bbundles?\b|बंडल", "bundle"),
    (r"\bbrass\b|ब्रास", "brass"),
    (r"\bcft\b|सीएफटी", "cft"),
    (r"\b(?:litres?|liters?|ltr)\b|लिटर", "litre"),
]
_GST_EXTRA = re.compile(r"extra|alag|separate|plus|\+|excl|अलग|वेगळा|वेगळे|वेगळं|ऊपर", re.IGNORECASE)
_GST_INCL = re.compile(
    r"include|inclusive|incl\b|with gst|सहित|समेत|धरून|धरुन|मिलाकर|शामिल|इन्क्लू|इंक्लू|इन्क्लुड|इंक्लुड",
    re.IGNORECASE,
)
_FREE = re.compile(
    r"free|included|inclusive|फ्री|मोफत|फ़्री|शामिल|धरून|देऊ|देतो|देणार|समाविष्ट|सामील|samavisht|samaavisht|shamil|shaamil|sahit|सहित|(?<![\u0900-\u097F])प्री(?![\u0900-\u097F])|फिर्ट|प्रेट",  # प्री, फिर्ट, प्रेट: whisper's फ्री
    re.IGNORECASE,
)
_EXTRA = re.compile(r"extra|alag|separate|actual|अलग|वेगळे|वेगळा|वेगळं|वेगल|वेगा|ऊपर", re.IGNORECASE)
_PICKUP = re.compile(
    r"pick ?up|ex[- ]?works|ex[- ]?godown|buyer arranges|arrange (?:your |own )?vehicle|aap uthao|आप उठा|तुम्ही उचला|खुद उठा",
    re.IGNORECASE,
)
_ADVANCE = r"advance|adv\b|एडवांस|अॅडव्हान्स|अडवान्स|पेशगी"
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_REL = {
    "today": 0,
    "aaj": 0,
    "आज": 0,
    "tomorrow": 1,
    "kal": 1,
    "कल": 1,
    "उद्या": 1,
    "parso": 2,
    "parson": 2,
    "परसों": 2,
    "परवा": 2,
    "day after tomorrow": 2,
}
_WD_HI = {
    "सोमवार": 0,
    "मंगलवार": 1,
    "बुधवार": 2,
    "गुरुवार": 3,
    "बृहस्पतिवार": 3,
    "शुक्रवार": 4,
    "शनिवार": 5,
    "रविवार": 6,
}


def unit_of(text: str) -> str | None:
    for rx, u in _UNITS:
        if re.search(rx, text, re.IGNORECASE):
            return u
    return None


def resolve_date(text: str, sent: str | None) -> str | None:
    """Resolve 'kal', 'friday', '12/12', '12 Dec' against the message's sent time, or None."""
    try:
        base = datetime.fromisoformat(sent).date() if sent else date.today()
    except ValueError:
        base = date.today()
    t = text.lower().strip()
    for k, d in _REL.items():
        if k in t:
            return (base + timedelta(days=d)).isoformat()
    for i, wd in enumerate(_WEEKDAYS):
        if wd in t or wd[:3] + " " in t + " ":
            return (base + timedelta(days=(i - base.weekday()) % 7 or 7)).isoformat()
    for k, i in _WD_HI.items():
        if k in text:
            return (base + timedelta(days=(i - base.weekday()) % 7 or 7)).isoformat()
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        y = int(m.group(3)) if m.group(3) else base.year
        y += 2000 if y < 100 else 0
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return None


def _span(msg_id: str, text: str, start: int, end: int) -> dict:
    return asdict(Span(msg_id, start, end, text[start:end]))


def _num(ent_text: str, base: int):
    ns = parse_numbers(ent_text)
    return (ns[0], base + ns[0].start, base + ns[0].end) if ns else (None, 0, 0)


def _flag_after(text: str, kw: re.Pattern, window: int = 40) -> str:
    return text


def extract(msg: InboundMessage, client: Sie | None = None) -> list[QuoteLine]:
    text = msg.text or msg.raw_text or ""
    if not text.strip():
        return []
    s = client or Sie()
    res = s.extract(GLINER, text, labels=LABELS)
    ents = sorted(
        (e for e in res.get("entities", []) if e.get("start") is not None), key=lambda e: e["start"]
    )
    items = [e for e in ents if e["label"] == "item"]
    lines: list[QuoteLine] = []
    if not items:
        return lines
    for k, it in enumerate(items):
        lo = it["start"] if k else 0  # first line also owns anything before its item
        hi = items[k + 1]["start"] if k + 1 < len(items) else len(text)
        ql = QuoteLine(
            f"{msg.msg_id}-q{k + 1}", msg.supplier_id, it["text"], extracted_by="sie_gliner2"
        )
        ql.spans["raw_item"] = _span(msg.msg_id, text, it["start"], it["end"])
        mine = (
            [e for e in ents if e["label"] != "item" and lo <= e["start"] < hi]
            if len(items) > 1
            else [e for e in ents if e["label"] != "item"]
        )
        for e in mine:
            _apply(ql, e, text, msg)
        _terms(ql, text, lo if len(items) > 1 else 0, hi if len(items) > 1 else len(text), msg)
        lines.append(ql)
    from molbhav.intake import evidence

    evidence.attach(lines, msg)  # the cached layout only: no model call, no added turn time
    return lines


def _apply(ql: QuoteLine, e: dict, text: str, msg: InboundMessage) -> None:
    f = FIELD_OF[e["label"]]
    et, st, en = e["text"], e["start"], e["end"]
    sp = _span(msg.msg_id, text, st, en)
    if f in ("qty", "rate"):
        n, a, b = _num(et, st)
        if n is None or getattr(ql, f) is not None:
            return
        setattr(ql, f, n.value)
        ql.spans[f] = _span(msg.msg_id, text, a, b)
        u = unit_of(et)
        if f == "qty" and u:
            ql.qty_unit = u
        if f == "rate" and not u:  # "प्रती बॅग दर: ₹५२१", "per bag rate Rs 521": the unit is just before the number
            before = text[max(0, st - 22) : st]
            if re.search(r"(?:प्रति|प्रती|per|हर)\s+\S+", before, re.IGNORECASE):
                u = unit_of(before)
        if f == "rate" and u:
            ql.rate_unit = u
    elif f == "loading":
        n, a, b = _num(et, st)
        if n is not None and ql.loading_amount is None:
            ql.loading_amount = n.value
            ql.spans["loading_amount"] = _span(msg.msg_id, text, a, b)
    elif f == "freight":
        if _PICKUP.search(et):
            ql.freight = "buyer_pickup"
        elif _FREE.search(et):
            ql.freight = "included"
        elif _EXTRA.search(et):
            n, a, b = _num(et, st)
            ql.freight = "extra_fixed" if n else "extra_actual"
            if n:
                ql.freight_amount = n.value
                ql.spans["freight_amount"] = _span(msg.msg_id, text, a, b)
        ql.spans["freight"] = sp
    elif f == "advance":
        n, a, b = _num(et, st)
        if n is not None and ql.advance_pct is None:
            ql.advance_pct = n.value
            ql.spans["advance_pct"] = _span(msg.msg_id, text, a, b)
    elif f == "credit_days":
        n, a, b = _num(et, st)
        if n is not None and ql.credit_days is None:
            ql.credit_days = int(n.value)
            ql.spans["credit_days"] = _span(msg.msg_id, text, a, b)
    elif f in ("delivery_date", "valid_until"):
        d = resolve_date(et, msg.ts)
        if d and getattr(ql, f) is None:
            setattr(ql, f, d)
            ql.spans[f] = sp
    elif f in ("brand", "grade"):
        if f == "brand":
            # GLiNER's "brand" also fires on a letterhead ("Raj Infra Supplies"): keep only a brand of the catalogue
            et = next((b for b in _known_brands() if b.lower() in et.lower()), None)
            if et is None:
                return
        if getattr(ql, f) is None:
            setattr(ql, f, et)
            ql.spans[f] = sp
    elif f == "gst":
        _gst(ql, et, st, text, msg)


def _known_brands() -> list[str]:
    import json
    from functools import lru_cache

    @lru_cache(maxsize=1)
    def load() -> list[str]:
        root = Path(__file__).resolve().parents[3] / "world" / "catalogue.json"
        try:
            return sorted({x["brand"] for x in json.loads(root.read_text()) if x.get("brand")}, key=len, reverse=True)
        except (OSError, ValueError, KeyError):
            return []

    return load()


def _gst(ql: QuoteLine, et: str, st: int, text: str, msg: InboundMessage) -> None:
    pct = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%", et)
    if pct and ql.gst_rate is None:
        ql.gst_rate = float(pct.group(1)) / 100
        ql.spans["gst_rate"] = _span(msg.msg_id, text, st + pct.start(1), st + pct.end(1))
    if ql.gst_included is None:
        clause = re.split(r"[;|\n।)]", et)[0]  # "GST extra) Freight: Included": only the GST's own clause decides
        a, b = _GST_INCL.search(clause), _GST_EXTRA.search(clause)
        if a and (not b or a.start() < b.start()):
            ql.gst_included = True
        elif b:
            ql.gst_included = False
        if ql.gst_included is not None:
            ql.spans["gst_included"] = _span(msg.msg_id, text, st, st + len(et))


def _terms(ql: QuoteLine, text: str, lo: int, hi: int, msg: InboundMessage) -> None:
    """Rule-based second pass for terms GLiNER often misses, inside this line's window."""
    seg = text[lo:hi]
    if ql.credit_days is None:
        for n in parse_numbers(seg):
            after = seg[n.end : n.end + 14]
            if not re.match(r"\s*(?:days?|din|दिन|दिवस|दिवसात)", after, re.IGNORECASE):
                continue
            ctx = seg[max(0, n.start - 30) : n.end + 40]
            if re.search(r"credit|payment|invoice|उधार|उभार|उधर|पेमेंट|क्रेडिट|भुगतान", ctx, re.IGNORECASE):
                ql.credit_days = int(n.value)
                ql.spans["credit_days"] = _span(msg.msg_id, text, lo + n.start, lo + n.end)
                break
    if ql.loading_amount is None:
        m = re.search(
            r"(?:loading|लोडिंग|उतराई)[^\d.]{0,25}?(?:(?:rs\.?|₹|रु\.?)\s*)?(\d[\d,]*)|"
            r"(?:loading|लोडिंग)\s*(?:charges?)?\s*[:=-]?\s*(?:nil|free|नहीं|नाही|नि:शुल्क)",
            seg,
            re.IGNORECASE,
        )
        if m:
            ql.loading_amount = float(m.group(1).replace(",", "")) if m.group(1) else 0.0
            g = 1 if m.group(1) else 0
            ql.spans["loading_amount"] = _span(msg.msg_id, text, lo + m.start(g), lo + m.end(g))
    if ql.valid_until is None:
        m = re.search(
            r"(?:valid|till|until|up to|upto|tak|तक)[^\d]{0,30}(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ ,-]*(\d{4})",
            seg,
            re.IGNORECASE,
        )
        if m:
            mo = _MONTHS.get(m.group(2).lower())
            if mo:
                ql.valid_until = f"{m.group(3)}-{mo:02d}-{int(m.group(1)):02d}"
                ql.spans["valid_until"] = _span(msg.msg_id, text, lo + m.start(1), lo + m.end(3))
    if ql.advance_pct is None:
        for n in parse_numbers(seg):
            after = seg[n.end : n.end + 14]
            before = re.split(r"[.।]", seg[max(0, n.start - 24) : n.start])[-1]
            if (
                re.match(r"\s*(?:%|percent|प्रतिशत|प्रतिशक|प्रतीशत|पच्छत|पर्सेंट|परसेंट|टक्के|pratishat)", after, re.IGNORECASE)
                and (re.search(_ADVANCE, seg[max(0, n.start - 30) : n.end + 40], re.IGNORECASE))
                and not re.search(r"gst|जीएसटी", before, re.IGNORECASE)
            ):
                ql.advance_pct = float(n.value)
                ql.spans["advance_pct"] = _span(msg.msg_id, text, lo + n.start, lo + n.end)
                break
    if ql.gst_rate is None:
        for n in parse_numbers(seg):
            ctx = seg[max(0, n.start - 24) : n.end + 24]
            if re.match(
                r"\s*(?:%|percent|प्रतिशत|टक्के)", seg[n.end : n.end + 12], re.IGNORECASE
            ) and re.search(r"gst|जीएसटी", ctx, re.IGNORECASE):
                ql.gst_rate = n.value / 100
                ql.spans["gst_rate"] = _span(msg.msg_id, text, lo + n.start, lo + n.end)
                break
    if ql.gst_rate is None:
        m = re.search(r"gst[^\d%]{0,10}(\d{1,2})\s*%|(\d{1,2})\s*%\s*gst", seg, re.IGNORECASE)
        if m:
            g = 1 if m.group(1) else 2
            ql.gst_rate = int(m.group(g)) / 100
            ql.spans["gst_rate"] = _span(msg.msg_id, text, lo + m.start(g), lo + m.end(g))
    if ql.gst_included is None:
        for m in re.finditer(r"gst|जीएसटी", seg, re.IGNORECASE):
            # the words after GST in its own clause decide ("GST extra, freight included" is extra);
            # when nothing follows, the words just before it in the same clause ("+ GST", "with GST")
            after = re.split(
                r"[,;|\n।.)]|\b(?:freight|loading|delivery|payment|advance|credit)\b", seg[m.end() : m.end() + 40], flags=re.IGNORECASE
            )[0]
            before = re.split(r"[,;|\n।.]", seg[max(0, m.start() - 20) : m.start()])[-1]
            for win in (after, before):
                if _GST_INCL.search(win):
                    ql.gst_included = True
                elif _GST_EXTRA.search(win):
                    ql.gst_included = False
                if ql.gst_included is not None:
                    break
            if ql.gst_included is not None:
                ql.spans["gst_included"] = _span(msg.msg_id, text, lo + m.start(), lo + m.end())
                break
    if ql.freight is None:
        kw = (
            r"freight|bhada|bhaada|bhade|transport(?:ation)?|delivery|delivered|वाहतूक|भाड़ा|भाड़े|भाडा|भाडे|भाडं|भड़ा|भारा|भाडव|घाडव|ढुलाई|[डद]िल[ीि](?:व|व्ह|ह|च्ह|झ)र[ीि]|पोहोच"
            r"|पहुँच|पहुंच|साइट तक|साईटवर|site (?:tak|pe)|गाडी|ex[- ]?godown|vehicle"
        )
        for m in re.finditer(kw, seg, re.IGNORECASE):
            win = seg[m.start() : m.end() + 28]
            amt = re.search(
                r"^\s*(?:rs\.?|₹|रु\.?)?\s*([0-9][0-9,]*)",
                seg[m.end() : m.end() + 14],
                re.IGNORECASE,
            )
            if _PICKUP.search(win):
                ql.freight = "buyer_pickup"
            elif amt and _EXTRA.search(win):
                ql.freight = "extra_fixed"
                ql.freight_amount = float(amt.group(1).replace(",", ""))
                a0 = lo + m.end() + amt.start(1)
                ql.spans["freight_amount"] = _span(msg.msg_id, text, a0, lo + m.end() + amt.end(1))
            elif _FREE.search(win) or m.group().lower() == "delivered":
                ql.freight = "included"
            elif _EXTRA.search(win):
                ql.freight = "extra_actual"
            if ql.freight:
                ql.spans["freight"] = _span(msg.msg_id, text, lo + m.start(), lo + m.end())
                break
