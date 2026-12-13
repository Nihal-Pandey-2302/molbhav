"""FA25: strategy=v2 (setting, off by default): offers climb 40% of the way to their price, never above walk-away,
the round budget is 4, and a supplier who stops moving gets accepted (inside walk-away)."""

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world

SKU = "TMT-12-FE500D"


def reply(st, svc, sid="s1", line=None):
    m = InboundMessage(f"m{st.step}", f"r-{sid}", sid, "t", "text", raw_text="", text="", intent="quote")
    return step(st, Event("reply", m, [line] if line else []), svc)


def ql(**kw):
    d = {"quote_line_id": f"q{kw.pop('n', 1)}", "supplier_id": "s1", "raw_item": "tmt", "sku": SKU,
         "qty": 2, "qty_unit": "tonne", "rate": 60000.0, "rate_unit": "tonne",
         "gst_included": False, "freight": "included"}
    d.update(kw)
    return QuoteLine(**d)


def _v2():
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req, settings={"strategy": "v2"})
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    return st, svc


def _offer_landed(st):
    return st.threads["r-s1"].offer.landed


def test_v1_is_untouched_without_the_setting():
    world, req, _ = stub_world()
    svc = Services(world, TemplateDrafter())
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    st, d, _ = reply(st, svc, line=ql(rate=64000.0))
    assert "of 3" in d.reason


def test_offers_rise_by_40_percent_of_the_gap_and_stay_under_their_price():
    st, svc = _v2()
    lim = svc.world.limits(SKU)
    st, d1, _ = reply(st, svc, line=ql(rate=64000.0, n=1))
    o1 = _offer_landed(st)
    assert d1.action == "counter" and "of 4" in d1.reason and lim.target * 0.96 - 118 <= o1 <= lim.target * 0.96
    their1 = st.threads["r-s1"].landed.total
    st, d2, _ = reply(st, svc, line=ql(rate=62000.0, n=2))  # they conceded 3%
    o2 = _offer_landed(st)
    their2 = st.threads["r-s1"].landed.total
    assert d2.action == "counter" and o1 < o2 < their2 < their1
    assert 0 <= (o1 + 0.4 * (their2 - o1)) - o2 < 118  # the 40% target, rounded down to the step
    assert o2 <= lim.walk_away


def test_a_supplier_who_does_not_move_is_accepted_inside_walk_away():
    st, svc = _v2()
    st, _, _ = reply(st, svc, line=ql(rate=58000.0, n=1))
    st, d, _ = reply(st, svc, line=ql(rate=58000.0, n=2))  # same price after our counter
    assert d.action in ("accept_pending_approval", "wait") and "did not move" in d.reason


def test_a_supplier_still_conceding_inside_target_is_pressed_once_more():
    st, svc = _v2()
    lim = svc.world.limits(SKU)
    st, _, _ = reply(st, svc, line=ql(rate=54000.0, n=1))
    first = st.threads["r-s1"].landed.total
    assert first <= lim.target
    st, d, _ = reply(st, svc, line=ql(rate=53000.0, n=2))  # a 1.9% drop: still moving
    assert d.action == "counter"


def test_a_competitor_is_cited_in_the_unit_of_the_supplier_we_are_writing_to():
    """One unit per message: 58,000 per tonne is cited to a per-kg supplier as Rs 58 per kg, claim-checked."""
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req)
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    m2 = InboundMessage("m-s2", "r-s2", "s2", "t", "text", raw_text="rate 58000 per tonne", text="rate 58000 per tonne",
                        intent="quote")
    st, _d, _o = step(st, Event("reply", m2, [ql(rate=58000.0, n=2, supplier_id="s2")]), svc)
    m1 = InboundMessage("m-s1", "r-s1", "s1", "t", "text", raw_text="rate 70 per kg", text="rate 70 per kg",
                        intent="quote")
    line = ql(rate=70.0, rate_unit="kg", n=1)
    st, d, outs = step(st, Event("reply", m1, [line]), svc)
    assert d.action == "counter" and outs, d
    assert "Rs 58 per kg" in outs[0].text and "per tonne" not in outs[0].text
