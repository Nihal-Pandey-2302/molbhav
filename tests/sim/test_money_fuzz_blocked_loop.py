"""FA55: a blocked raise reached through the real loop. One supplier's order is blocked (its records disagree): the owner is told, and a
second supplier's clean deal is still raised and the run goes on to it."""
from molbhav.sim import money_fuzz as mf


def test_a_blocked_order_is_told_to_the_owner_and_not_silently_dropped(tmp_path):
    r = mf.blocked_loop(tmp_path, two=False)
    assert r["blocked"] and not r["cards"]
    assert "po_unverifiable" in r["notices"], r  # the run must not end with no order and no word to the owner


def test_one_supplier_blocked_the_other_is_still_raised(tmp_path):
    r = mf.blocked_loop(tmp_path, two=True)
    assert r["blocked"] and r["cards"] == ["S01"], r
    assert "po_unverifiable" in r["notices"], r
