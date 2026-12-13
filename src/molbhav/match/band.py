"""Fair-price band per item and the anomaly check on a quote (FS11). Plain Python; no model does arithmetic here.

`build_band(item, history, current=())` takes the owner's past purchases of the item (ex-GST rate per the
item's own unit) and the other quotes of the same request, and returns a Band: median, spread and the range a
normal quote falls in. `check_quote(line, item, band)` converts the quote's rate to the item's unit and ex-GST;
a rate far outside the band is an `Anomaly` with the likeliest cause, found by trying what a misreading would give:
  unit_mismatch  the rate read in another unit of the item lands in the band ("58 per tonne" is 58 per kg)
  digit_swap     swapping 5 and 6 (ASCII or Devanagari) lands in the band (handwriting: ५५,८०० read as ६६,८००)
  unit_missing   the rate came with no unit (a slip lost it): ask "per <unit>?", with the unit that puts it in the band
  out_of_band    nothing explains it: ask, do not decide
The caller turns an Anomaly into a clarifying question (`ask`) and holds the line instead of negotiating on it.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from molbhav.contracts import Item, QuoteLine

MIN_TOL = 0.20  # a quote within 20% of the median is never an anomaly on its own (negotiation territory)
SOFT = 0.12  # beyond 12% off the median a quote is examined for a misreading...
TIGHT = 0.08  # ...and flagged only if the misreading's value lands within 8% of the median
MIN_POINTS = 3
# Digit swap (FS24). Market data (world/market/dispersion-2026-12.json, 11 TMT + 9 cement points): normal quotes sit up to 11% off the
# median, half within ~4-5%. A 5<->6 swap in the leading digit moves a price by at least 1/6 (16.7%: 5999 vs 6999), a swap in a later
# digit by a few percent at most. So a swap is only offered when the written price is clearly further than any normal quote
# (SWAP_FAR, between 11% and 16.7%) AND the swapped reading is as close as a typical normal quote (SWAP_NEAR).
SWAP_FAR = 0.15
SWAP_NEAR = 0.05


@dataclass
class Band:
    sku: str
    unit: str
    n: int
    median: float
    lo: float
    hi: float
    basis: list[str] = field(default_factory=list)  # where the points came from: order ids and "quote:<id>"


@dataclass
class Anomaly:
    kind: str  # unit_mismatch | digit_swap | unit_missing | out_of_band
    rate_ex_gst: float  # as quoted, in the item's unit, ex-GST
    band: Band
    suggested: float | None = None  # what the rate would be under the likeliest explanation
    suggested_unit: str | None = None
    suggested_text: str | None = None  # the rate as it would be written, e.g. "58 per kg"
    evidence: str = ""


def to_item_unit(rate: float, unit: str, item: Item) -> float | None:
    """Rate per `unit` -> rate per the item's own unit (rate / how many item units one `unit` is)."""
    if unit == item.unit:
        return rate
    f = item.to_unit.get(unit)
    return rate / f if f else None


def ex_gst(rate: float, included: bool | None, gst_rate: float | None, item: Item) -> float:
    g = gst_rate if gst_rate is not None else item.gst_rate
    return rate / (1 + g) if included and g else rate


def build_band(item: Item, history: list[dict], current: list[tuple[str, float]] = ()) -> Band | None:
    """history = world-style purchase rows ({order_id, lines: [{sku, rate_ex_gst, unit}]}); current = [(ref, ex-GST rate per item unit)]."""
    pts: list[tuple[str, float]] = []
    for o in history:
        for ln in o.get("lines", []):
            if ln.get("sku") == item.sku and ln.get("rate_ex_gst"):
                v = to_item_unit(float(ln["rate_ex_gst"]), ln.get("unit") or item.unit, item)
                if v:
                    pts.append((o.get("order_id", "?"), v))
    pts += list(current)
    if len(pts) < MIN_POINTS:
        return None
    vals = [v for _, v in pts]
    med = statistics.median(vals)
    mad = statistics.median(abs(v - med) for v in vals)
    tol = max(MIN_TOL, 3 * mad / med if med else MIN_TOL)
    return Band(item.sku, item.unit, len(vals), round(med, 2), round(med * (1 - tol), 2), round(med * (1 + tol), 2), [r for r, _ in pts])


def _swap56(s: str) -> str:
    return s.translate(str.maketrans("56५६", "65६५"))


def check_quote(line: QuoteLine, item: Item, band: Band | None, written: str | None = None) -> Anomaly | None:
    """None when the rate is in the band (or there is no band to judge by). `written` = the rate as it was written in the
    source, for the digit-swap test (default: the number formatted from line.rate)."""
    if band is None or line.rate is None:
        return None
    if not line.rate_unit:
        return _unit_missing(line, item, band)
    v = to_item_unit(float(line.rate), line.rate_unit, item)
    if v is None:
        return None
    x = ex_gst(v, line.gst_included, line.gst_rate, item)
    inside = band.lo <= x <= band.hi
    if inside and abs(x - band.median) <= SOFT * band.median:
        return None
    an = Anomaly("out_of_band", round(x, 2), band, evidence=f"{x:,.2f} per {item.unit} ex-GST vs band {band.lo:,.2f}-{band.hi:,.2f} (median {band.median:,.2f}, {band.n} points)")  # fmt: skip
    for u in [*item.to_unit, item.unit]:  # the rate in a different unit of the item
        if u == line.rate_unit:
            continue
        alt = to_item_unit(float(line.rate), u, item)
        if alt and _near(ex_gst(alt, line.gst_included, line.gst_rate, item), band, inside):
            an.kind, an.suggested, an.suggested_unit = "unit_mismatch", round(ex_gst(alt, line.gst_included, line.gst_rate, item), 2), u
            an.suggested_text = f"{line.rate:g} per {u}"
            an.evidence += f"; read per {u} instead of per {line.rate_unit} it is {an.suggested:,.2f} per {item.unit}"
            return an
    txt = written or f"{line.rate:g}"
    sw = _swap56(txt)
    if sw != txt:
        try:
            val = float(sw.translate(str.maketrans("०१२३४५६७८९", "0123456789")).replace(",", ""))
        except ValueError:
            val = None
        if val:
            alt = to_item_unit(val, line.rate_unit, item)
            far = abs(x - band.median) >= SWAP_FAR * band.median
            alt_x = ex_gst(alt, line.gst_included, line.gst_rate, item) if alt else None
            if alt_x and far and abs(alt_x - band.median) <= SWAP_NEAR * band.median:
                an.kind, an.suggested, an.suggested_unit, an.suggested_text = "digit_swap", val, line.rate_unit, f"{val:g} per {line.rate_unit}"
                an.evidence += f"; with 5 and 6 swapped the written {txt} is {sw}, near the median"
    return an if (an.kind != "out_of_band" or not inside) else None  # inside the band and no misreading found: a normal (if high) quote


def _unit_missing(line: QuoteLine, item: Item, band: Band) -> Anomaly | None:
    """A rate with no unit (a slip that says "55,400" and the unit was lost). The units of the item that put it inside the
    band are the likely reading: one fits -> ask "per <unit>?" with it; none or several -> ask which unit."""
    fits = []
    for u in dict.fromkeys([item.unit, *item.to_unit]):
        v = to_item_unit(float(line.rate), u, item)
        if v is not None and band.lo <= ex_gst(v, line.gst_included, line.gst_rate, item) <= band.hi:
            fits.append((u, ex_gst(v, line.gst_included, line.gst_rate, item)))
    x = ex_gst(float(line.rate), line.gst_included, line.gst_rate, item)
    an = Anomaly("unit_missing", round(x, 2), band, evidence=f"rate {line.rate:g} has no unit; band is {band.lo:,.2f}-{band.hi:,.2f} per {item.unit} ex-GST ({band.n} points)")  # fmt: skip
    if len(fits) == 1:
        u, v = fits[0]
        an.suggested, an.suggested_unit, an.suggested_text = round(v, 2), u, f"{line.rate:g} per {u}"
        an.evidence += f"; per {u} it is {v:,.2f} per {item.unit}, inside the band"
    return an


def _near(v: float, band: Band, was_inside: bool) -> bool:
    """A candidate reading explains the quote if it is in the band; for a quote that was inside the band
    already (just 12% or more off the median) it must be much closer to the median than the quote."""
    return abs(v - band.median) <= TIGHT * band.median if was_inside else band.lo <= v <= band.hi


_ASK = {
    "en": "Just to confirm the rate for {item}: do you mean Rs {sug} or Rs {q}?",
    "hinglish": "{item} ka rate confirm kar dijiye: Rs {sug} hai ya Rs {q}?",
    "hi": "{item} का रेट कन्फर्म कर दीजिए: Rs {sug} है या Rs {q}?",
    "mr": "{item} चा रेट कन्फर्म करा: Rs {sug} आहे की Rs {q}?",
}
_ASK_PLAIN = {
    "en": "Your rate for {item} (Rs {q}) is well outside what we usually pay (Rs {lo} to Rs {hi} per {unit}). Is it correct, and is it per {unit}?",
    "hinglish": "{item} ka rate Rs {q} hamare usual rate (Rs {lo} se Rs {hi} per {unit}) se kaafi alag hai. Kya ye sahi hai, aur kya ye per {unit} hai?",
    "hi": "{item} का रेट Rs {q} हमारे सामान्य रेट (Rs {lo} से Rs {hi} प्रति {unit}) से काफ़ी अलग है। क्या यह सही है, और क्या यह प्रति {unit} है?",
    "mr": "{item} चा रेट Rs {q} आमच्या नेहमीच्या रेटपेक्षा (Rs {lo} ते Rs {hi} प्रति {unit}) खूप वेगळा आहे. हे बरोबर आहे का, आणि हे प्रति {unit} आहे का?",
}


_ASK_UNIT = {
    "en": "For {item}: is Rs {rate} per {unit}?",
    "hinglish": "{item} ka Rs {rate} per {unit} hai na?",
    "hi": "{item} का Rs {rate} प्रति {unit} है न?",
    "mr": "{item} चा Rs {rate} प्रति {unit} आहे ना?",
}
_ASK_UNIT_WHICH = {
    "en": "For {item}: is Rs {rate} per {unit}, or per another unit? Please tell me the unit.",
    "hinglish": "{item} ka Rs {rate} kis unit ka hai? Per {unit} ya kuch aur? Unit bata dijiye.",
    "hi": "{item} का Rs {rate} किस यूनिट का है? प्रति {unit} या कुछ और? कृपया यूनिट बताइए।",
    "mr": "{item} चा Rs {rate} कोणत्या युनिटचा आहे? प्रति {unit} की दुसरे? कृपया युनिट सांगा.",
}


def ask(an: Anomaly, line: QuoteLine, item_name: str, lang: str = "en") -> str:
    """The clarifying question to send instead of negotiating. Every number is copied from the line or the band."""
    lang = lang if lang in _ASK else "en"
    if an.kind == "unit_missing":
        tbl = _ASK_UNIT if an.suggested_unit else _ASK_UNIT_WHICH
        return tbl[lang].format(item=item_name, rate=f"{line.rate:g}", unit=an.suggested_unit or an.band.unit)
    q = f"{line.rate:g} per {line.rate_unit}"
    if an.suggested_text:
        return _ASK[lang].format(item=item_name, sug=an.suggested_text, q=q)
    b = an.band
    return _ASK_PLAIN[lang].format(item=item_name, q=f"{an.rate_ex_gst:,.0f}", lo=f"{b.lo:,.0f}", hi=f"{b.hi:,.0f}", unit=b.unit)
