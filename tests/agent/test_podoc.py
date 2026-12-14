"""FA19: the purchase order document: words, grouping, and totals against the ledger."""

from dataclasses import asdict

from molbhav.agent.podoc import build_doc, inr, render_html, words_inr
from molbhav.contracts import QuoteLine
from molbhav.ledger import landed_cost
from molbhav.world.loaders import load_buyer, load_catalogue, load_suppliers

CAT = {i.sku: i for i in load_catalogue()}
SUP = {s.supplier_id: s for s in load_suppliers()}
BUYER = load_buyer()


def test_words_in_indian_numbering():
    assert words_inr(0) == "Rupees Zero only"
    assert words_inr(125000) == "Rupees One Lakh Twenty Five Thousand only"
    assert words_inr(12345678.5) == "Rupees One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight and Fifty Paise only"
    assert words_inr(100) == "Rupees One Hundred only"
    assert words_inr(1999.99) == "Rupees One Thousand Nine Hundred Ninety Nine and Ninety Nine Paise only"


def test_indian_digit_grouping():
    assert inr(1234567.5) == "12,34,567.50" and inr(999) == "999.00" and inr(100000) == "1,00,000.00"


def _po(freight="extra_fixed", fa=3000.0, adv=None, credit=None):
    q = QuoteLine("S04-m1-q1", "S04", "tmt", sku="TMT-12-FE500D", qty=3, qty_unit="tonne", rate=64000.0,
                  rate_unit="tonne", gst_included=False, gst_rate=0.18, freight=freight, freight_amount=fa,
                  advance_pct=adv, credit_days=credit, delivery_date="2026-12-20")
    lc = landed_cost(q, BUYER, CAT["TMT-12-FE500D"], "2026-12-14")
    return {"po_id": "r-po1", "supplier_id": "S04", "total": round(lc.total * 3, 2), "advance_pct": adv or 0.0,
            "credit_days": credit, "delivery_date": "2026-12-20", "status": "approved",
            "lines": [{"sku": "TMT-12-FE500D", "qty": 3, "unit": "tonne", "rate": lc.base, "supplier_rate": 64000.0,
                       "rate_unit": "tonne", "landed_per_unit": lc.total, "landed_total": round(lc.total * 3, 2),
                       "lower_bound": False, "quote": asdict(q)}]}, lc


def test_the_document_total_is_the_ledger_total_without_the_terms_value():
    for kw in ({}, {"adv": 20.0, "credit": 15}):
        po, lc = _po(**kw)
        doc = build_doc(po, BUYER, asdict(SUP["S04"]), CAT, "2026-12-14", today="2026-12-14")
        ln = doc["lines"][0]
        assert abs(ln["base"] - lc.base * 3) < 0.02 and abs(ln["gst"] - lc.gst * 3) < 0.02
        assert abs(ln["freight"] - lc.freight * 3) < 0.02
        assert abs(doc["total"] - (lc.total - lc.terms_adjustment) * 3) < 0.05
        assert abs(sum(x["total"] for x in doc["lines"]) - doc["total"]) < 0.001
        assert words_inr(doc["total"]) == doc["total_words"]


def test_the_page_carries_the_numbers_and_the_supplier_language_title():
    po, _ = _po()
    doc = build_doc(po, BUYER, asdict(SUP["S02"]), CAT, "2026-12-14", today="2026-12-14", message_ids=["m-out-1"])
    page = render_html(doc)
    assert "खरेदी आदेश" in page and inr(doc["total"]) in page and doc["total_words"] in page
    assert "m-out-1" in page and "S04-m1" in page and "Demo values" in page


def test_the_page_prints_the_buyers_deliver_by_term_not_the_suppliers_date():  # FA40b: run 3 printed "By 2024-12-24"
    po, _ = _po()
    po["delivery_date"] = "2024-12-24"
    po["lines"][0]["delivery"] = {"confirmed_by_supplier": "not_yet_stated", "stated": None, "need_by": "2026-12-18"}
    doc = build_doc(po, BUYER, asdict(SUP["S04"]), CAT, "2026-12-14", today="2026-12-14", need_by="2026-12-18")
    page = render_html(doc)
    assert "Deliver by" in page and "18 Dec 2026" in page and "Not yet confirmed by the supplier" in page
    assert "2024" not in page.split("Deliver to")[1].split("Payment terms")[0]
    po["lines"][0]["delivery"] = {"confirmed_by_supplier": "yes", "stated": "2026-12-16", "need_by": "2026-12-18"}
    page = render_html(build_doc(po, BUYER, asdict(SUP["S04"]), CAT, "2026-12-14", today="2026-12-14", need_by="2026-12-18"))
    assert "Confirmed by the supplier: 16 Dec 2026" in page
    po["lines"][0]["delivery"] = {"confirmed_by_supplier": "they_said", "stated": "2026-12-24", "need_by": "2026-12-18"}
    page = render_html(build_doc(po, BUYER, asdict(SUP["S04"]), CAT, "2026-12-14", today="2026-12-14", need_by="2026-12-18"))
    assert "The supplier said 24 Dec 2026" in page
    page = render_html(build_doc(po, BUYER, asdict(SUP["S04"]), CAT, "2026-12-14", today="2026-12-14"))
    assert "as agreed" in page  # no need-by: nothing invented
