"""FA30: counters that read like a person. Everything here is plain code: the human step of a counter, the words
for a rate in the supplier's script, one terms line, and the supplier's register. No model, no arithmetic on money
beyond rounding down to a step."""

from __future__ import annotations

import math
import re

# a person says "52,400 a tonne", never "52,413": steps per unit of the supplier's own rate
STEP = {"tonne": 100.0, "quintal": 10.0, "kg": 0.25, "bag": 5.0, "bundle": 10.0, "brass": 50.0, "rod": 1.0,
        "piece": 1.0, "cft": 1.0, "litre": 1.0}


def step_for(unit: str | None) -> float | None:
    return STEP.get((unit or "").lower())


def round_down(rate: float, unit: str | None) -> tuple[float, float | None]:
    """(rate rounded down to the human step, the step). Down: in the buyer's favour, so no limit can be passed."""
    st = step_for(unit)
    if not st:
        return rate, None
    return round(math.floor(rate / st + 1e-9) * st, 2), st


_UNIT = {"hi": {"tonne": "टन", "kg": "किलो", "bag": "बैग", "quintal": "क्विंटल", "brass": "ब्रास", "piece": "नग",
                "rod": "रॉड", "bundle": "बंडल", "cft": "सीएफटी", "litre": "लीटर"},
         "mr": {"tonne": "टन", "kg": "किलो", "bag": "गोणी", "quintal": "क्विंटल", "brass": "ब्रास", "piece": "नग",
                "rod": "रॉड", "bundle": "बंडल", "cft": "सीएफटी", "litre": "लिटर"}}
_BASIS = {
    "en": {"gst_in": "GST included", "gst_out": "plus GST", "fr_in": "freight included", "fr_out": "plus freight",
           "pickup": "ex-godown", "load": "plus loading"},
    "hinglish": {"gst_in": "GST included", "gst_out": "GST alag", "fr_in": "freight included", "fr_out": "freight alag",
                 "pickup": "godown se", "load": "loading alag"},
    "hi": {"gst_in": "जीएसटी सहित", "gst_out": "जीएसटी अलग", "fr_in": "भाड़ा सहित", "fr_out": "भाड़ा अलग",
           "pickup": "गोदाम से", "load": "लोडिंग अलग"},
    "mr": {"gst_in": "जीएसटी सह", "gst_out": "जीएसटी वेगळा", "fr_in": "भाडे सह", "fr_out": "भाडे वेगळे",
           "pickup": "गोदामातून", "load": "लोडिंग वेगळे"}}
_MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hinglish": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"]}


def lg(lang: str) -> str:
    return lang if lang in _BASIS else "en"


def _num(v: float) -> str:
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}"  # same grouping as our other messages


def rate_text(rate: float, unit: str, lang: str) -> str:
    """"Rs 52,400 per tonne" / "रु. 52,400 प्रति टन": one script per message."""
    L = lg(lang)
    if L in ("hi", "mr"):
        return f"रु. {_num(rate)} प्रति {_UNIT[L].get(unit, unit)}"
    return f"Rs {_num(rate)} per {unit}"


def basis_text(q, lang: str) -> str:
    b, bits = _BASIS[lg(lang)], []
    if q.gst_included is True:
        bits.append(b["gst_in"])
    elif q.gst_included is False:
        bits.append(b["gst_out"])
    if q.freight == "included":
        bits.append(b["fr_in"])
    elif q.freight in ("extra_fixed", "extra_actual"):
        bits.append(b["fr_out"])
    elif q.freight == "buyer_pickup":
        bits.append(b["pickup"])
    if q.loading_amount:
        bits.append(b["load"])
    return ", ".join(bits)


def qty_text(qty: float, unit: str, lang: str) -> str:
    L = lg(lang)
    u = _UNIT[L].get(unit, unit) if L in ("hi", "mr") else unit
    return f"{qty:g} {u}"


def date_text(iso: str, lang: str) -> str | None:
    m = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", iso or "")
    if not m or not 1 <= int(m.group(1)) <= 12:
        return None
    return f"{int(m.group(2))} {_MONTHS[lg(lang)][int(m.group(1)) - 1]}"


def terms_line(qty_t: str, date_t: str | None, lang: str) -> str:
    L = lg(lang)
    if not date_t:
        return qty_t
    return {"en": f"{qty_t}, delivery by {date_t}", "hinglish": f"{qty_t}, {date_t} tak delivery",
            "hi": f"{qty_t}, {date_t} तक डिलीवरी", "mr": f"{qty_t}, {date_t} पर्यंत डिलिव्हरी"}[L]


_DEV = re.compile(r"[ऀ-ॿ]")
_LAT = re.compile(r"[A-Za-z]")


def script_ok(text: str, lang: str) -> bool:
    """A greeting or closing in the message's own script: Devanagari for hi/mr, Latin for en/hinglish."""
    if not text:
        return True
    return not _LAT.search(text) if lg(lang) in ("hi", "mr") else not _DEV.search(text)


_FORMAL = re.compile(r"\b(please|kindly|sir|regards|thank you|ji)\b|कृपया|धन्यवाद|आभार|साहेब|श्रीमान|महोदय|कृपा", re.IGNORECASE)


def register(their_text: str | None) -> str:
    """"short" when they write tersely and plainly, "formal" when they write in full courtesy."""
    t = (their_text or "").strip()
    if not t:
        return "formal"
    return "short" if len(t.split()) <= 14 and not _FORMAL.search(t) else "formal"
