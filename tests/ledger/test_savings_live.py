from decimal import Decimal

from molbhav.ledger.savings import saved_so_far


def q(sid, rate, landed, unit="tonne"):
    return {"kind": "quote", "supplier_id": sid, "body": {"rate": rate, "rate_unit": unit, "landed_per_unit": landed}}


def test_saving_is_lowest_rate_suppliers_first_landed_minus_best_now():
    evs = [q("S01", 58000, 66000), q("S02", 60000, 64000), q("S01", 57000, 62500)]
    r = saved_so_far(evs, 2)
    assert r["lowest_rate_supplier"] == "S01" and r["best_supplier"] == "S01"
    assert Decimal(r["saved_inr"]) == Decimal("7000.00")  # (66000 - 62500) * 2
    assert r["trail"][-1].endswith("= 7000.00")


def test_nothing_saved_yet_with_one_quote_and_none_without_prices():
    assert Decimal(saved_so_far([q("S01", 58000, 66000)], 2)["saved_inr"]) == 0
    assert saved_so_far([], 2)["saved_inr"] is None
    assert saved_so_far([q("S01", 58000, None)], 2)["saved_inr"] is None


def test_rates_in_other_units_are_not_compared_and_ties_break_by_id():
    evs = [q("S02", 50, 70000, "kg"), q("S03", 58000, 66000), q("S01", 58000, 65000)]
    r = saved_so_far(evs, 1)
    assert r["lowest_rate_supplier"] == "S01"
    evs = [q("S01", 58000, 66000), q("S02", 58000, 65000)]
    assert saved_so_far(evs, 1)["lowest_rate_supplier"] == "S01"


def test_decimal_to_the_paisa():
    r = saved_so_far([q("S01", 1, 100.10), q("S02", 2, 99.95)], 3)
    assert r["saved_inr"] == "0.45"
