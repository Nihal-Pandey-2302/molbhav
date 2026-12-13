"""FA30: 10 before/after counters per language, built by the real templates from fixed inputs (no model, no network).
`uv run python dev/fa30/examples.py` -> dev/fa30/examples.md"""
from pathlib import Path

from molbhav.contracts import QuoteLine
from molbhav.negotiate import human
from molbhav.negotiate import templates as T

ITEMS = {"tonne": "TMT bar 12 mm Fe500D", "bag": "UltraTech PPC cement 50 kg", "kg": "Binding wire 18 gauge"}
CASES = [  # (unit, our raw rate, their rate, gst_included, freight, competitor rate or None, their text, qty, need_by)
    ("tonne", 52413.0, 57600.0, False, "included", 56500.0, "rate 57600 per tonne plus gst, freight free", 2, "2026-12-18"),
    ("tonne", 52319.4, 56700.0, False, "included", None, "aaj ka rate 56,700 per tonne hai", 2, "2026-12-18"),
    ("tonne", 54817.0, 58200.0, True, "included", 56500.0, "Dear sir, kindly find our best rate 58,200 per tonne GST included. Thank you.", 5, "2026-12-20"),
    ("tonne", 51233.7, 55400.0, False, "extra_fixed", None, "55400 + freight", 3, "2026-12-17"),
    ("bag", 371.4, 402.0, False, "included", 395.0, "402 per bag", 100, "2026-12-16"),
    ("bag", 366.9, 398.0, True, "included", None, "Sir our rate for cement is 398 per bag including GST, regards", 200, "2026-12-19"),
    ("bag", 380.2, 410.0, False, "buyer_pickup", None, "410 bag godown se", 50, "2026-12-15"),
    ("kg", 57.31, 61.0, False, "included", 59.5, "61 kg", 500, "2026-12-18"),
    ("kg", 55.12, 60.0, True, "included", None, "Please note our rate is 60 per kg with GST. Kindly confirm.", 300, "2026-12-21"),
    ("tonne", 53100.9, 57000.0, False, "included", 55900.0, "57000 tonne", 4, "2026-12-22"),
]
OLD_BASIS = {"gst_in": "GST included", "gst_out": "plus GST", "fr_in": "freight included", "fr_out": "plus freight",
             "pickup": "ex-godown"}
OLD_GREET = {"en": "Hello,", "hinglish": "Namaste,", "hi": "Namaste,", "mr": "Namaste,"}  # the model's own pick, unchecked
OLD_CLOSE = {"en": "Thanks.", "hinglish": "Dhanyavaad.", "hi": "Dhanyavaad.", "mr": "Dhanyavaad."}


def old_basis(q):
    b = []
    b.append(OLD_BASIS["gst_in"] if q.gst_included else OLD_BASIS["gst_out"])
    b.append({"included": OLD_BASIS["fr_in"], "extra_fixed": OLD_BASIS["fr_out"], "buyer_pickup": OLD_BASIS["pickup"]}[q.freight])
    return ", ".join(b)


def before(lang, c):
    unit, raw, theirs, gi, fr, comp, _tx, _qty, _nb = c
    q = QuoteLine("q", "S", "x", rate=theirs, rate_unit=unit, gst_included=gi, freight=fr)
    rate = f"{raw:,.0f}" if raw >= 100 else f"{raw:,.2f}"
    offer = f"Rs {rate} per {unit}, {old_basis(q)}"
    lg = T._lang(lang)
    body = T.COUNTER[lg].format(item=ITEMS[unit], offer=offer)
    if comp:
        body += " " + T.COMPETITOR[lg].format(comp=f"Rs {comp:,.0f} per {unit}, plus GST, freight included")
    return f"{OLD_GREET[lang]} {body} {T.CLOSING[lg]}"


def after(lang, c):
    unit, raw, theirs, gi, fr, comp, tx, qty, nb = c
    q = QuoteLine("q", "S", "x", rate=theirs, rate_unit=unit, gst_included=gi, freight=fr)
    rate, _ = human.round_down(raw, unit)
    basis = human.basis_text(q, lang)
    qt, dt = human.qty_text(qty, unit, lang), human.date_text(nb, lang)
    facts = {"item": ITEMS[unit], "offer_text": human.rate_text(rate, unit, lang) + (f", {basis}" if basis else ""),
             "offer_value": rate, "terms_text": human.terms_line(qt, dt, lang), "terms_qty": qt, "terms_qty_value": qty,
             "terms_date": dt, "terms_date_iso": nb, "register": human.register(tx)}
    if comp:
        facts.update(competitor_text=human.rate_text(comp, unit, lang) + ", " + human.basis_text(
            QuoteLine("q", "S", "x", gst_included=False, freight="included"), lang), competitor_value=comp,
            competitor_record="q")
    return T.compose("counter", lang, facts)[0]


def main():
    out = ["# FA30: counters before and after (templates only, fixed inputs)\n"]
    for lang in ("en", "hinglish", "hi", "mr"):
        out.append(f"\n## {lang}\n")
        for i, c in enumerate(CASES, 1):
            out.append(f"{i}. their text: `{c[6]}`\n   - before: {before(lang, c)}\n   - after: {after(lang, c)}\n")
    p = Path(__file__).with_name("examples.md")
    p.write_text("\n".join(out))
    print(p)


if __name__ == "__main__":
    main()
