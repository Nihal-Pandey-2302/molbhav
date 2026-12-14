"""Hand-worked examples. Arithmetic in the comments is done by hand, not by the code."""

import pytest

from molbhav.contracts import Buyer, Item, QuoteLine
from molbhav.ledger import landed_cost, rate_for_landed

BUYER = Buyer("Test", "Pune", ["mr"], "Hadapsar", cost_of_money_pct_per_month=1.5)
TMT = Item("TMT-12", "TMT 12mm", "tonne", 0.18, to_unit={"kg": 0.001, "rod": 0.01066})


def ql(**kw):
    base = {"quote_line_id": "q1", "supplier_id": "s1", "raw_item": "x", "sku": "TMT-12", "qty": 2,
                "qty_unit": "tonne", "rate": 58000, "rate_unit": "tonne", "gst_included": False,
                "freight": "included"}
    base.update(kw)
    return QuoteLine(**base)


def test_per_tonne_gst_extra():
    # 58,000 + 18% (10,440) = 68,440
    r = landed_cost(ql(), BUYER, TMT)
    assert r.complete and (r.base, r.gst, r.total) == (58000.0, 10440.0, 68440.0)


def test_gst_included():
    # 68,440 incl: base 68,440/1.18 = 58,000, gst 10,440
    r = landed_cost(ql(rate=68440, gst_included=True), BUYER, TMT)
    assert (r.base, r.gst, r.total) == (58000.0, 10440.0, 68440.0)


def test_per_kg_rate_for_per_tonne_item_gst_included():
    # Rs 62/kg incl GST = 62,000/tonne incl. base 62,000/1.18 = 52,542.37, gst 9,457.63
    r = landed_cost(ql(rate=62, rate_unit="kg", gst_included=True, qty=2000, qty_unit="kg"),
                    BUYER, TMT)
    assert (r.base, r.gst, r.total) == (52542.37, 9457.63, 62000.0)


def test_per_rod_rate():
    # Rs 640 per rod / 0.01066 tonne = 60,037.52 per tonne (+18% = 10,806.75 -> 70,844.27)
    r = landed_cost(ql(rate=640, rate_unit="rod", qty=188, qty_unit="rod"), BUYER, TMT)
    assert r.base == 60037.52 and r.gst == 10806.75 and r.total == 70844.27


def test_freight_extra_fixed_spread_over_quantity():
    # Rs 6,000 freight over 2 tonnes = 3,000/tonne; 68,440 + 3,000 = 71,440
    r = landed_cost(ql(freight="extra_fixed", freight_amount=6000), BUYER, TMT)
    assert r.freight == 3000.0 and r.total == 71440.0


def test_freight_extra_as_actual_is_incomplete_not_zero():
    r = landed_cost(ql(freight="extra_actual"), BUYER, TMT)
    assert not r.complete and r.missing == ["freight_amount"]


def test_unknown_gst_flag_is_never_defaulted():
    r = landed_cost(ql(gst_included=None), BUYER, TMT)
    assert not r.complete and "gst_included" in r.missing


def test_unknown_freight_is_missing():
    r = landed_cost(ql(freight=None), BUYER, TMT)
    assert not r.complete and r.missing == ["freight"]


def test_loading_spread():
    # Rs 1,000 loading over 2 tonnes = 500/tonne
    r = landed_cost(ql(loading_amount=1000), BUYER, TMT)
    assert r.loading == 500.0 and r.total == 68940.0


def test_advance_cost_at_cost_of_money():
    # 30% advance, 10 days early, 1.5%/month: 68,440 x 0.30 x 0.015 x 10/30 = 102.66
    r = landed_cost(ql(advance_pct=30, delivery_date="2026-12-12"), BUYER, TMT, "2026-12-02")
    assert r.terms_adjustment == 102.66 and r.total == 68542.66


def test_advance_needs_delivery_date():
    r = landed_cost(ql(advance_pct=30), BUYER, TMT, "2026-12-02")
    assert not r.complete and r.missing == ["delivery_date"]


def test_credit_is_a_discount():
    # 30 days credit: 68,440 x 0.015 x 30/30 = 1,026.60 off -> 67,413.40
    r = landed_cost(ql(credit_days=30), BUYER, TMT)
    assert r.terms_adjustment == -1026.6 and r.total == 67413.4


def test_unknown_unit_conversion_is_missing():
    r = landed_cost(ql(rate=10, rate_unit="bundle"), BUYER, TMT)
    assert not r.complete and r.missing == ["unit_conversion:bundle->tonne"]


def test_trail_has_every_step():
    r = landed_cost(ql(freight="extra_fixed", freight_amount=6000, credit_days=30), BUYER, TMT)
    joined = " ".join(r.trail)
    assert "GST" in joined and "freight" in joined and "credit 30 days" in joined


@pytest.mark.parametrize("target", [60000.0, 70000.0, 66543.21])
def test_rate_for_landed_inverts(target):
    line = ql(freight="extra_fixed", freight_amount=6000, credit_days=15)
    rate = rate_for_landed(line, BUYER, TMT, target)
    line.rate = rate
    assert abs(landed_cost(line, BUYER, TMT).total - target) < 1.5


def test_rate_for_landed_never_exceeds_the_target():
    line = ql(freight="extra_fixed", freight_amount=6000, credit_days=15)
    for target in (64200.0, 66543.21, 70000.0):
        line.rate = rate_for_landed(line, BUYER, TMT, target)
        assert landed_cost(line, BUYER, TMT).total <= target


def test_freight_at_actual_can_be_excluded_as_a_flagged_lower_bound():
    line = ql(freight="extra_actual")
    assert not landed_cost(line, BUYER, TMT).complete  # default: never guess
    r = landed_cost(line, BUYER, TMT, allow_actual_freight=True)
    assert r.complete and r.freight == 0.0 and r.total == 68440.0
    assert any("lower bound" in t for t in r.trail)
    assert r.lower_bound is True  # the flag, not the trail wording
    assert landed_cost(ql(freight="included"), BUYER, TMT).lower_bound is False
    assert landed_cost(ql(freight="extra_fixed", freight_amount=6000), BUYER, TMT).lower_bound is False


def test_a_unit_conversion_reads_as_multiplication_when_it_is_a_whole_number():
    # 59 per kg x 1,000 kg per tonne = 59,000 per tonne (not "/ 0.001")
    r = landed_cost(ql(rate=59, rate_unit="kg", qty=2000, qty_unit="kg"), BUYER, TMT)
    line = next(t for t in r.trail if t.startswith("rate ₹59"))
    assert line == "rate ₹59 per kg x 1,000 kg per tonne = ₹59,000 per tonne"
    assert "/ 0.001" not in " ".join(r.trail)
    # a factor that is not a whole number keeps the division
    r2 = landed_cost(ql(rate=700, rate_unit="rod", qty=100, qty_unit="rod"), BUYER, TMT)
    assert any("/ 0.01066" in t for t in r2.trail)


def test_the_trail_writes_money_as_rupees_with_separators_and_no_shouting():
    r = landed_cost(ql(rate=66375, freight="extra_actual"), BUYER, TMT, allow_actual_freight=True)
    t = " | ".join(r.trail)
    assert "rate ₹66,375 per tonne" in t and "66375.00" not in t
    assert "EXCLUDED" not in t and "left out" in t and "lower bound" in t
    assert r.trail[-1].startswith("landed = ₹")
