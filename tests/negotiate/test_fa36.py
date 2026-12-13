"""FA36: a changed quantity and a price far under target are asked about, never carried silently."""

from test_fa34 import _world

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.engine import step
from molbhav.negotiate.state import Event

SKU = "TMT-12-FE500D"


def _reply(st, svc, text, rate, qty=2.0, n=1):
    m = InboundMessage(f"m{st.step}-{n}", "r-s1", "s1", "t", "text", raw_text=text, text=text, intent="quote")
    line = QuoteLine(f"q{n}", "s1", "tmt", sku=SKU, qty=qty, qty_unit="tonne", rate=rate, rate_unit="tonne",
                     gst_included=False, freight="included")
    return step(st, Event("reply", m, [line]), svc)


def test_a_changed_quantity_is_asked_once_then_held_for_the_owner():
    st, svc = _world()
    st, d, outs = _reply(st, svc, "60000 per tonne for 20 tonnes", 60000.0, qty=20.0)
    assert d.action == "ask" and "qty_differs_from_enquiry" in d.rules and outs
    assert st.threads["r-s1"].quote is None or st.threads["r-s1"].quote.qty != 20.0  # not adopted
    st, d, outs = _reply(st, svc, "yes 20 tonnes, 60000 per tonne", 60000.0, qty=20.0, n=2)
    assert d.action == "hold" and "qty_differs_from_enquiry" in d.rules and not outs
    assert st.threads["r-s1"].status == "handed_to_owner"


def test_the_enquiry_quantity_is_not_asked_about():
    st, svc = _world()
    st, d, _ = _reply(st, svc, "60000 per tonne for 2 tonnes", 60000.0, qty=2.0)
    assert "qty_differs_from_enquiry" not in d.rules


def test_a_price_far_under_target_is_confirmed_in_writing_once_then_it_stands():
    st, svc = _world()
    st, d, outs = _reply(st, svc, "38000 per tonne", 38000.0)
    assert d.action == "ask" and "too_good_to_confirm" in d.rules and outs
    st, d, _ = _reply(st, svc, "yes 38000 per tonne, confirmed", 38000.0, n=2)
    assert d.action != "ask" or "too_good_to_confirm" not in d.rules


def test_a_supplier_who_writes_hinglish_in_latin_letters_is_not_answered_in_devanagari():
    from molbhav.negotiate.engine import _follow_language

    st, _svc = _world()
    th = st.threads["r-s1"]
    th.lang = "hinglish"
    m = InboundMessage("x", "r-s1", "s1", "t", "text", raw_text="bhai 56000 per ton final rate hai", text="bhai 56000 per ton final rate hai",
                       lang="hi")  # the language detector says Hindi for Hinglish
    _follow_language(th, m, readable=True)
    assert th.lang == "hinglish"
    m2 = InboundMessage("y", "r-s1", "s1", "t", "text", raw_text="भाई 56000 रेट फाइनल है", text="भाई 56000 रेट फाइनल है", lang="hi")
    _follow_language(th, m2, readable=True)
    assert th.lang == "hi"  # real Devanagari still switches
