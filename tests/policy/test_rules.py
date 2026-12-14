from molbhav.contracts import Buyer, Item, QuoteLine, Supplier
from molbhav.ledger import landed_cost
from molbhav.policy import evaluate

BUYER = Buyer("T", "Pune", ["mr"], "site", max_advance_pct=30, min_history_orders_for_large=2,
              large_order_rupees=200000)
ITEM = Item("TMT", "TMT 12", "tonne", 0.18)
LIM = __import__("molbhav.contracts", fromlist=["Limits"]).Limits("TMT", 66000, 72000)


def line(**kw):
    d = {"quote_line_id": "q", "supplier_id": "s", "raw_item": "x", "sku": "TMT", "qty": 5, "qty_unit": "tonne",
             "rate": 58000, "rate_unit": "tonne", "gst_included": False, "freight": "included"}
    d.update(kw)
    return QuoteLine(**d)


def ev(l, past=5, need_by=None, today="2026-12-02"):
    lc = landed_cost(l, BUYER, ITEM, today) if l.sku else None
    sup = Supplier("s", "S", "en", "Pune", past_orders=past)
    return {h.id: h for h in evaluate(l, lc, BUYER, ITEM, LIM, sup, 5, need_by, today)}


def test_clean_quote_no_hits():
    assert ev(line()) == {}


def test_max_advance_holds():
    h = ev(line(advance_pct=100, delivery_date="2026-12-09"))
    assert h["max_advance"].effect == "hold" and "30%" in h["max_advance"].text


def test_new_supplier_large_order_held_but_known_supplier_ok():
    assert ev(line(), past=0)["min_history_large_order"].effect == "hold"
    assert "min_history_large_order" not in ev(line(), past=2)


def test_small_order_from_stranger_is_fine():
    l = line(rate=10000)  # 5 t * 11,800 = 59,000 < 2 lakh
    assert "min_history_large_order" not in ev(l, past=0)


def test_unknown_gst_asks():
    h = ev(line(gst_included=None))
    assert h["unknown_field"].effect == "ask" and "gst_included" in h["unknown_field"].fields


def test_unmatched_item_asks():
    assert ev(line(sku=None))["unmatched_item"].effect == "ask"


def test_expired_quote_asks_refresh():
    assert ev(line(valid_until="2026-12-01"))["quote_expired"].effect == "ask"


def test_need_by_holds_late_delivery():
    assert ev(line(delivery_date="2026-12-12"), need_by="2026-12-10")["need_by"].effect == "hold"
    assert "need_by" not in ev(line(delivery_date="2026-12-10"), need_by="2026-12-10")


def test_above_walk_away_noted():
    assert ev(line(rate=70000))["above_walk_away"].effect == "note"


def test_a_delivery_date_before_today_is_asked_not_passed():  # FH35 run 3: "24 Dec" read as 2024-12-24
    h = ev(line(delivery_date="2024-12-24"))
    assert h["delivery_date_past"].effect == "ask" and "delivery_date" in h["delivery_date_past"].fields
    assert "delivery_date_past" not in ev(line(delivery_date="2099-01-01"))
