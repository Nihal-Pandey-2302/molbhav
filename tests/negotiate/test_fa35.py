"""FA35: a lower-bound landed price (freight at actual, unknown) is accepted only if it stays inside walk-away
with a recorded freight allowance from history; otherwise it is held for the owner with the numbers."""

from test_fa34 import _reply, _world

from molbhav.negotiate.engine import _accept, freight_allowance


def _lower_bound_thread(rate, history):
    st, svc = _world()
    svc.world.history = history
    st.threads["r-s1"].asked["freight_amount"] = 1
    st, _d, _ = _reply(st, svc, f"rate {rate:.0f} per tonne freight extra at actual", rate=rate, freight="extra_actual")
    th = st.threads["r-s1"]
    assert th.lower_bound
    return st, svc, th


def _orders(*freights, sid="S01", qty=2.0):
    return [{"supplier_id": sid, "freight": f * qty, "lines": [{"sku": "TMT-12-FE500D", "qty": qty, "unit": "tonne"}]}
            for f in freights]


def test_the_allowance_is_the_75th_percentile_per_unit_of_this_suppliers_orders_else_everyones():
    _st, svc = _world()
    item = svc.world.catalogue["TMT-12-FE500D"]
    svc.world.history = _orders(1000, 2000, 3000, 4000, sid="s1") + _orders(9000, sid="S09")
    v, why = freight_allowance(svc.world, item, "s1")
    assert v == 3000.0 and "s1" in why  # this supplier has 4 orders
    v2, why2 = freight_allowance(svc.world, item, "S77")
    assert v2 == 4000.0 and "all past orders" in why2  # no history of its own: everyone's (1000..4000, 9000)
    svc.world.history = []
    assert freight_allowance(svc.world, item, "s1")[0] is None


def test_a_lower_bound_inside_walk_away_with_the_allowance_is_accepted_and_the_allowance_recorded():
    st, svc, th = _lower_bound_thread(60000.0, _orders(500, 600, 700, sid="s1"))
    lim = svc.world.limits("TMT-12-FE500D")
    assert th.landed.total + 700 <= lim.walk_away
    st, d, outs = _accept(st, th, svc, "test")
    assert d.action == "accept_pending_approval" and th.freight_allowance == 700.0 and outs
    assert any("freight allowance" in e["reason"] for e in st.log if e.get("action") == "freight_allowance")


def test_a_lower_bound_that_goes_over_walk_away_with_the_allowance_is_held_with_the_numbers():
    st, svc, th = _lower_bound_thread(60000.0, [])
    lim = svc.world.limits("TMT-12-FE500D")
    svc.world.history = _orders(*([(lim.walk_away - th.landed.total) / 2 + 900] * 3), sid="s1")
    st, d, outs = _accept(st, th, svc, "test")
    assert d.action == "hold" and "lower_bound_over_walk_away" in d.rules and not outs
    assert "over walk-away" in d.reason and th.status == "handed_to_owner"


def test_a_lower_bound_with_no_freight_history_is_held_not_accepted():
    st, svc, th = _lower_bound_thread(60000.0, [])
    st, d, outs = _accept(st, th, svc, "test")
    assert d.action == "hold" and "lower_bound_no_freight_history" in d.rules and not outs
