"""FA63: `trail_rows`, the structured twin of LandedCost.trail: one row per trail line, same order, the ledger's own Decimals."""
from decimal import Decimal

import pytest

from molbhav.contracts import Buyer, Item, QuoteLine
from molbhav.ledger import landed_cost

BUYER = Buyer("Test", "Pune", ["mr"], "Hadapsar", cost_of_money_pct_per_month=1.5)
TMT = Item("TMT-12", "TMT 12mm", "tonne", 0.18, to_unit={"kg": 0.001})
KEYS = {"step", "label", "detail", "amount", "op", "unit"}


def ql(**kw):
    base = {"quote_line_id": "q1", "supplier_id": "s1", "raw_item": "x", "sku": "TMT-12", "qty": 2, "qty_unit": "tonne",
            "rate": 58000, "rate_unit": "tonne", "gst_included": False, "freight": "included"}
    base.update(kw)
    return QuoteLine(**base)


CASES = [
    ql(),
    ql(rate=68440, gst_included=True),
    ql(rate=62, rate_unit="kg", gst_included=True, qty=2000, qty_unit="kg"),
    ql(freight="extra_fixed", freight_amount=6000, credit_days=30),
    ql(loading_amount=1000, advance_pct=20, delivery_date="2026-12-20"),
    ql(gst_included=None),  # cannot price
]


@pytest.mark.parametrize("line", CASES)
def test_one_row_per_trail_line_in_order_with_the_same_text(line):
    r = landed_cost(line, BUYER, TMT, today="2026-12-10")
    assert len(r.trail_rows) == len(r.trail)
    assert [x["detail"] for x in r.trail_rows] == r.trail
    assert all(set(x) == KEYS for x in r.trail_rows)


def test_amounts_are_the_ledgers_own_decimals_and_ops_say_how_they_enter():
    r = landed_cost(ql(freight="extra_fixed", freight_amount=6000, credit_days=30), BUYER, TMT)
    by = {x["step"]: x for x in r.trail_rows}
    assert by["rate"]["amount"] == "58000.00" and by["rate"]["unit"] == "tonne"
    assert by["gst"]["amount"] == "10440.00" and by["gst"]["op"] == "+"
    assert by["freight"]["amount"] == "3000.00" and by["freight"]["op"] == "+"
    assert by["credit"]["op"] == "-" and Decimal(by["credit"]["amount"]) > 0
    assert by["landed"]["op"] == "=" and by["landed"]["amount"] == f"{r.total:.2f}"
    assert by["subtotal"]["op"] == "="


def test_notes_carry_no_amount_and_the_failed_line_still_has_rows():
    r = landed_cost(ql(), BUYER, TMT)
    note = next(x for x in r.trail_rows if x["step"] == "loading")
    assert note["amount"] is None and note["op"] is None and note["unit"] is None
    bad = landed_cost(ql(gst_included=None), BUYER, TMT)
    assert not bad.complete and bad.trail_rows[0]["step"] == "note" and bad.trail_rows[0]["amount"] is None


@pytest.mark.parametrize("line", CASES)
def test_every_rows_amount_is_the_figure_its_trail_line_prints(line):
    from molbhav.ledger.landed import _m

    r = landed_cost(line, BUYER, TMT, today="2026-12-10")
    for row, text in zip(r.trail_rows, r.trail, strict=True):
        if row["amount"] is None:
            continue
        a = row["amount"]
        assert a.replace(".", "", 1).isdigit()  # a plain decimal string: no sign, rupee mark or commas
        assert _m(Decimal(a)) in text, (a, text)
