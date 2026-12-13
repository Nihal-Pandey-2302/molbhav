"""FA34: accept at their number; basis words only when settled."""

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world

SKU = "TMT-12-FE500D"


def _world():
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req, settings={})
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    return st, svc


def _reply(st, svc, text, rate=None, n=1, intent="quote", gst=False, freight="included"):
    m = InboundMessage(f"m{st.step}-{n}", "r-s1", "s1", "t", "text", raw_text=text, text=text, intent=intent)
    line = (QuoteLine(f"q{n}", "s1", "tmt", sku=SKU, qty=2, qty_unit="tonne", rate=rate, rate_unit="tonne",
                      gst_included=gst, freight=freight) if rate else None)
    return step(st, Event("reply", m, [line] if line else []), svc)


def test_a_reply_naming_a_lower_price_is_accepted_at_that_price_not_at_ours():
    st, svc = _world()
    st, d1, _ = _reply(st, svc, "rate 60000 per tonne", rate=60000.0)
    th = st.threads["r-s1"]
    assert d1.action == "counter" and th.offer is not None
    ours = th.offer.rate
    lower = ours - 1500.0
    st, d, outs = _reply(st, svc, f"ok done, {lower:.0f} per tonne final", rate=lower, n=2, intent="accept")
    th = st.threads["r-s1"]
    assert d.action == "accept_pending_approval" and not th.accepted_ours
    assert abs(th.quote.rate - lower) < 0.01 and abs(th.offer.rate - lower) < 0.01  # their number, not our own higher one
    assert outs and outs[0].claim_check_ok and f"{lower:,.0f}" in outs[0].text


def test_a_plain_yes_to_our_number_is_still_priced_at_our_number():
    st, svc = _world()
    st, _d, _ = _reply(st, svc, "rate 60000 per tonne", rate=60000.0)
    ours = st.threads["r-s1"].offer.rate
    st, d, _ = _reply(st, svc, "ok theek hai, deal", n=2, intent="accept")
    th = st.threads["r-s1"]
    assert d.action == "accept_pending_approval" and th.accepted_ours and abs(th.offer.rate - ours) < 0.01


def test_an_acceptance_price_must_be_supported_by_a_supplier_statement():
    from molbhav.contracts import Claim, OutboundMessage
    from molbhav.negotiate.claims import check

    st, svc = _world()
    st, _d, _ = _reply(st, svc, "rate 60000 per tonne", rate=60000.0)
    th = st.threads["r-s1"]
    th.offer = type(th.offer)(55000.0, "tonne", th.offer.landed, 1)
    msg = OutboundMessage("o", th.thread_id, "s1", "hinglish", "Hamein Rs 55,000 per tonne manzoor hai.", "accept",
                          claims=[Claim("Rs 55,000 per tonne", "own_offer", 55000.0, f"limit:{SKU}").__dict__])
    rep = check(msg, th, st, svc.world)
    assert not rep.ok and any("supplier statement" in f for f in rep.failures)


def test_a_basis_that_changes_is_asked_once_then_carried_as_not_firm_and_never_written_in_our_counter():
    st, svc = _world()
    m0 = InboundMessage("md", "r-s1", "s1", "t", "pdf", raw_text="quotation: 60000 per tonne plus GST, freight free",
                        text="quotation: 60000 per tonne plus GST, freight free", intent="quote")
    st, _d, _ = step(st, Event("reply", m0, [QuoteLine("q0", "s1", "tmt", sku=SKU, qty=2, qty_unit="tonne", rate=60000.0,
                                                        rate_unit="tonne", gst_included=False, freight="included")]), svc)
    # a chat reply then flips the GST basis: asked once, nothing priced on it
    st, d, outs = _reply(st, svc, "rate 60000 per tonne GST included", rate=60000.0, n=2, gst=True)
    assert d.action == "ask" and "basis_conflict" in d.rules and outs
    th = st.threads["r-s1"]
    assert th.quote.gst_included is False  # the unsettled value is not adopted
    # it flips again: the latest word stands, flagged not firm, and our counter writes no basis words
    st, d, outs = _reply(st, svc, "rate 60000 per tonne GST included", rate=60000.0, n=3, gst=True)
    th = st.threads["r-s1"]
    assert not th.basis_firm
    if d.action == "counter":
        assert "GST" not in outs[0].text and "freight" not in outs[0].text
