"""FA19: the purchase order document. Built from the ledger in code (no model), rendered as one self-contained
HTML page (A4 print CSS) that ship shows and prints to PDF.

    doc = build_doc(po, buyer, supplier, catalogue, agreed_on="2026-12-14", message_ids=[...], site=..., lang="mr")
    html = render_html(doc)

Every amount on the page is `molbhav.ledger.landed_cost` for the quote line the supplier gave, times the quantity,
rounded to paise per component; the PO total is the sum of the line totals. The ledger's `terms_adjustment` (what an
advance or credit days are worth to the owner) is the owner's own number, not an amount on the invoice, so it is not in
the payable total. Buyer and supplier details are the demo world's; no real GSTIN or phone appears.
"""

from __future__ import annotations

import html as _html
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from molbhav.contracts import QuoteLine
from molbhav.ledger import landed_cost

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

TITLE = {  # the line at the top, in the supplier's language
    "en": "Purchase Order", "hinglish": "Kharid Order (Purchase Order)",
    "hi": "क्रय आदेश (Purchase Order)", "mr": "खरेदी आदेश (Purchase Order)",
}
AGREED = {
    "en": "Agreed in conversation on {date} (messages {ids}).",
    "hinglish": "{date} ko baatcheet mein tay hua (messages {ids}).",
    "hi": "{date} को बातचीत में तय हुआ (संदेश {ids}).",
    "mr": "{date} रोजी बोलणीत ठरले (संदेश {ids}).",
}


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    return (_ONES[h] + " Hundred" + (" " if r else "") if h else "") + (_two(r) if r else "")


def words_inr(amount: float) -> str:
    """Rupees in words with Indian grouping (crore, lakh, thousand): 'Rupees One Lakh Twenty Three Thousand ... only'."""
    d = Decimal(str(amount)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    rupees, paise = int(d), int((d - int(d)) * 100)
    if rupees == 0 and paise == 0:
        return "Rupees Zero only"
    parts = []
    for div, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        q, rupees = divmod(rupees, div)
        if q:
            parts.append(_two(q) if q < 100 else _three(q))
            parts[-1] += " " + name
    if rupees:
        parts.append(_three(rupees))
    out = "Rupees " + " ".join(parts) if parts else "Rupees"
    if paise:
        out += f" and {_two(paise)} Paise"
    return out + " only"


def inr(v: float) -> str:
    """Indian digit grouping with two decimals: 1,23,456.00."""
    s = f"{Decimal(str(v)).quantize(Decimal('0.01'), ROUND_HALF_UP):,.2f}"
    whole, frac = s.replace(",", "").split(".")
    neg = whole.startswith("-")
    whole = whole.lstrip("-")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return ("-" if neg else "") + whole + "." + frac


def _r2(x: float | Decimal) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _msg_id(quote_line_id: str | None) -> str | None:
    return re.sub(r"-q\d+$", "", quote_line_id) if quote_line_id else None


def build_doc(po: dict, buyer, supplier: dict, catalogue: dict, agreed_on: str, today: str | None = None,
              message_ids: list[str] | None = None, site: str | None = None, need_by: str | None = None,
              lang: str | None = None) -> dict:
    """The document as data. `po` is the PurchaseOrder dict (lines carry the quote the order was priced from)."""
    lang = lang or supplier.get("lang") or "en"
    lines, ids = [], list(message_ids or [])
    for ln in po["lines"]:
        item = catalogue[ln["sku"]]
        q = QuoteLine(**{k: v for k, v in (ln.get("quote") or {}).items() if k in QuoteLine.__dataclass_fields__})
        lc = landed_cost(q, buyer, item, today or agreed_on, allow_actual_freight=bool(ln.get("lower_bound")))
        qty = Decimal(str(ln["qty"])) * (1 if ln["unit"] == item.unit else Decimal(str(item.to_unit[ln["unit"]])))
        base, gst = _r2(Decimal(str(lc.base)) * qty), _r2(Decimal(str(lc.gst)) * qty)
        freight, loading = _r2(Decimal(str(lc.freight)) * qty), _r2(Decimal(str(lc.loading)) * qty)
        total = base + gst + freight + loading
        lines.append({
            "sku": ln["sku"], "name": item.name, "qty": ln["qty"], "unit": ln["unit"],
            "supplier_rate": ln.get("supplier_rate"), "rate_unit": ln.get("rate_unit"),
            "gst_included": q.gst_included, "gst_pct": round((q.gst_rate if q.gst_rate is not None else item.gst_rate) * 100, 2),
            "base": float(base), "gst": float(gst), "freight": float(freight), "loading": float(loading),
            "total": float(total), "freight_at_actual": bool(ln.get("lower_bound")),
            "terms_adjustment": float(_r2(Decimal(str(lc.terms_adjustment)) * qty)),
            "ledger_landed_total": ln.get("landed_total"), "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []),
        })
        mid = _msg_id(q.quote_line_id)
        if mid and mid not in ids:
            ids.append(mid)
    total = sum((Decimal(str(x["total"])) for x in lines), Decimal(0))
    adv, cd = po.get("advance_pct") or 0.0, po.get("credit_days")
    terms = ("Payment on delivery" if not adv and not cd else
             ", ".join(x for x in ((f"{adv:g}% advance" if adv else ""), (f"{cd} days credit" if cd else "")) if x))
    return {
        "po_id": po["po_id"], "date": agreed_on, "lang": lang, "title": TITLE.get(lang, TITLE["en"]),
        "buyer": {"name": buyer.name, "gstin": buyer.gstin, "city": buyer.city, "address": buyer.site_address},
        "supplier": {"id": supplier.get("supplier_id"), "name": supplier.get("name"), "gstin": supplier.get("gstin"),
                     "city": supplier.get("city")},
        "lines": lines, "total": float(total), "total_words": words_inr(float(total)),
        "delivery_site": site or buyer.site_address, "delivery_date": po.get("delivery_date") or need_by,
        "deliver_by": need_by or ((po.get("lines") or [{}])[0].get("deliver_by")), "delivery_confirm": _confirm_line(po),
        "payment_terms": terms, "message_ids": ids,
        "agreed_line": AGREED.get(lang, AGREED["en"]).format(date=agreed_on, ids=", ".join(ids) or "-"),
        "demo": "Demo values (fictional GSTIN, no phone). Not a tax invoice.",
    }


def _pretty_date(iso: str | None) -> str | None:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return None
    return f"{d.day} {d.strftime('%b %Y')}"


def _confirm_line(po: dict) -> str:
    """FA40b: what the supplier has confirmed about delivery, from the line's `delivery` record (never a guess)."""
    dv = ((po.get("lines") or [{}])[0] or {}).get("delivery") or {}
    st, stated = dv.get("confirmed_by_supplier"), _pretty_date(dv.get("stated"))
    if st == "yes" and stated:
        return f"Confirmed by the supplier: {stated}"
    if st == "they_said" and stated:
        return f"The supplier said {stated}"
    return "Not yet confirmed by the supplier"


CSS = """
@page { size: A4; margin: 14mm }
body { font: 13px/1.45 'Noto Sans','Noto Sans Devanagari',system-ui,sans-serif; color:#1b1b1b; margin:0; }
.po { max-width: 780px; margin: 0 auto; padding: 24px }
h1 { font-size: 20px; margin: 0 0 2px } .sub { color:#555; margin-bottom:14px }
.row { display:flex; gap:24px; margin: 12px 0 } .box { flex:1; border:1px solid #bbb; padding:8px 10px; border-radius:4px }
.box b { display:block; font-size:11px; letter-spacing:.04em; text-transform:uppercase; color:#555; margin-bottom:3px }
table { width:100%; border-collapse:collapse; margin-top:10px } th,td { border:1px solid #bbb; padding:5px 7px; text-align:right }
th { background:#f1f1f1; font-weight:600 } td.l, th.l { text-align:left }
tfoot td { font-weight:700 } .note { color:#555; font-size:11px; margin-top:10px }
.flag { color:#8a4b00 } .words { margin:8px 0; font-weight:600 }
"""


def render_html(doc: dict) -> str:
    e = _html.escape
    rows = []
    for i, ln in enumerate(doc["lines"], 1):
        rate = f"Rs {inr(ln['supplier_rate'])} per {e(str(ln['rate_unit']))}" + (" (GST incl.)" if ln["gst_included"] else " + GST") \
            if ln["supplier_rate"] is not None else ""
        fr = inr(ln["freight"]) + ('<br><span class="flag">freight at actual: not included</span>' if ln["freight_at_actual"] else "")
        rows.append(f"<tr><td>{i}</td><td class='l'>{e(ln['name'])}<br><small>{e(ln['sku'])}</small></td>"
                    f"<td>{ln['qty']:g} {e(ln['unit'])}</td><td>{rate}</td><td>{inr(ln['base'])}</td>"
                    f"<td>{ln['gst_pct']:g}%<br>{inr(ln['gst'])}</td><td>{fr}</td><td>{inr(ln['loading'])}</td>"
                    f"<td><b>{inr(ln['total'])}</b></td></tr>")
    b, s = doc["buyer"], doc["supplier"]
    lb = " + freight at actual" if any(ln["freight_at_actual"] for ln in doc["lines"]) else ""
    return f"""<!doctype html><html lang="{e(doc['lang'])}"><head><meta charset="utf-8"><title>{e(doc['po_id'])}</title>
<style>{CSS}</style></head><body><div class="po">
<h1>{e(doc['title'])}</h1><div class="sub">PO {e(doc['po_id'])} &middot; {e(doc['date'])}</div>
<div class="row"><div class="box"><b>Buyer</b>{e(b['name'])}<br>GSTIN {e(str(b['gstin']))}<br>{e(b['address'])}</div>
<div class="box"><b>Supplier</b>{e(str(s['name']))}<br>GSTIN {e(str(s['gstin']))}<br>{e(str(s['city']))}</div></div>
<table><thead><tr><th>#</th><th class="l">Item</th><th>Qty</th><th>Rate</th><th>Amount (ex GST)</th><th>GST</th>
<th>Freight</th><th>Loading</th><th>Line total (Rs)</th></tr></thead><tbody>{''.join(rows)}</tbody>
<tfoot><tr><td colspan="8" class="l">Total (Rs)</td><td>{inr(doc['total'])}{lb}</td></tr></tfoot></table>
<div class="words">{e(doc['total_words'])}</div>
<div class="row"><div class="box"><b>Deliver to</b>{e(str(doc['delivery_site']))}<br><b>Deliver by</b> {e(_pretty_date(doc['deliver_by']) or 'as agreed')}{('<br>' + e(doc['delivery_confirm'])) if doc['deliver_by'] else ''}</div>
<div class="box"><b>Payment terms</b>{e(doc['payment_terms'])}</div></div>
<div>{e(doc['agreed_line'])}</div>
<div class="note">{e(doc['demo'])} Amounts are computed by the ledger from the supplier's quote; the owner's approval is on record.</div>
</div></body></html>"""
