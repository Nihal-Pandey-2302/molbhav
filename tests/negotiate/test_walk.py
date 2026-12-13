"""FA26: a supplier who walks away or says the rate is final."""

import pytest

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world
from molbhav.negotiate.walk import owner_line, walk_signal

SKU = "TMT-12-FE500D"
WALKS = {
    "en": "Sorry sir, cannot do it at that. The rate is final, not interested to go further.",
    "hinglish": "Sorry sir, is rate pe nahi ho paega. Rate final hai, aage baat nahi kar sakte.",
    "hi": "माफ़ कीजिए सर, इस भाव पर नहीं हो पाएगा। भाव आख़िरी है, आगे बात नहीं कर सकते।",
    "mr": "माफ करा साहेब, या रेटला जमणार नाही. रेट शेवटचा आहे, पुढे बोलणं शक्य नाही.",
}
FINALS = ["Rate final hai, 58000 per tonne", "This is my last price, 58,000", "अब आख़िरी भाव 58000 है",
          "रेट शेवटचा आहे 58000", "final 58000, take it"]


@pytest.mark.parametrize("lang", list(WALKS))
def test_a_walk_in_every_language_is_a_walk_only_without_a_price(lang):
    assert walk_signal(WALKS[lang], has_price=False) == "walked"
    assert walk_signal(WALKS[lang], has_price=True) == "final"  # a closing line that carries a price is a final quote


@pytest.mark.parametrize("text", FINALS)
def test_a_final_price_is_final(text):
    assert walk_signal(text, has_price=True) == "final"


def test_ordinary_quotes_are_neither():
    for t in ("Namaste, 12 mm TMT 58000 per tonne GST extra", "रेट 58000 प्रति टन, GST अलग", "ok, will check and tell you"):
        assert walk_signal(t, has_price=True) is None


def _world(settings=None):
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req, settings=settings or {})
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    return st, svc


def _reply(st, svc, text, rate=None, sid="s1", n=1, intent="quote"):
    m = InboundMessage(f"m{st.step}", f"r-{sid}", sid, "t", "text", raw_text=text, text=text, intent=intent)
    line = (QuoteLine(f"q{n}", sid, "tmt", sku=SKU, qty=2, qty_unit="tonne", rate=rate, rate_unit="tonne",
                      gst_included=False, freight="included") if rate else None)
    return step(st, Event("reply", m, [line] if line else []), svc)


@pytest.mark.parametrize("strategy", [None, "v2"])
def test_a_walk_stops_the_thread_and_nothing_more_is_sent(strategy):
    st, svc = _world({"strategy": strategy} if strategy else {})
    st, _d, _ = _reply(st, svc, "Rate 62000 per tonne", rate=62000.0)
    st, d, outs = _reply(st, svc, WALKS["hinglish"], n=2)
    th = st.threads["r-s1"]
    assert th.status == "walked" and d.action == "decline" and "supplier_walked" in d.rules and outs == []
    assert "their last rate" in d.reason
    st, d2, outs2 = _reply(st, svc, "Okay sir, 60000 final", rate=60000.0, n=3)  # a later message: ignored
    assert th.status == "walked" and d2.action == "wait" and outs2 == []


def test_an_intent_refuse_is_a_walk_too():
    st, svc = _world()
    st, d, outs = _reply(st, svc, "no stock", intent="refuse")
    assert st.threads["r-s1"].status == "walked" and "walk_refuse" in d.rules and outs == []


def test_v1_does_not_treat_a_final_price_specially():
    st, svc = _world()
    st, d, _ = _reply(st, svc, "Rate final hai, 64000", rate=64000.0)
    assert "supplier_final" not in d.rules


def test_v2_final_over_walk_away_is_declined():
    st, svc = _world({"strategy": "v2"})
    lim = svc.world.limits(SKU)
    rate = (lim.walk_away / 1.18) * 1.05
    st, d, outs = _reply(st, svc, f"Final rate {rate:.0f}", rate=rate)
    assert d.action == "decline" and "supplier_final" in d.rules and "final-rate" in d.reason and outs == []


def test_v2_final_inside_target_is_accepted():
    st, svc = _world({"strategy": "v2"})
    lim = svc.world.limits(SKU)
    rate = (lim.target / 1.18) * 0.97
    st, d, _ = _reply(st, svc, f"Final rate {rate:.0f}", rate=rate)
    assert d.action in ("accept_pending_approval", "wait") and "final-rate" in d.reason and "at or under target" in d.reason


def test_v2_final_between_target_and_walk_away_gets_one_last_counter_then_is_accepted():
    st, svc = _world({"strategy": "v2"})
    lim = svc.world.limits(SKU)
    rate = (lim.target / 1.18) * 1.04
    st, d1, outs = _reply(st, svc, f"Final rate {rate:.0f}", rate=rate)
    assert d1.action == "counter" and "last_counter" in d1.rules and outs
    st, d2, _ = _reply(st, svc, f"Final rate {rate:.0f}", rate=rate, n=2)  # still final after our last counter
    assert d2.action in ("accept_pending_approval", "wait") and "our last counter is already made" in d2.reason


def test_the_owner_line_names_the_supplier_in_the_owners_language():
    assert owner_line("Shree Steel", "walked", "en").startswith("Shree Steel walked away")
    assert "Shree Steel" in owner_line("Shree Steel", "refuse", "mr")


def test_accepting_our_own_number_is_an_acceptance_in_every_language():
    from molbhav.negotiate.walk import accepts_offer

    assert accepts_offer("नमस्ते सर, आपका ऑफर ₹427 प्रति bag (GST सहित) स्वीकार है।", 427)
    assert accepts_offer("Aapka offer 427 per bag, GST sahit, bhada actual alag ... sweekar hai", 427.0)
    assert accepts_offer("Ok sir, 55,000 per tonne agreed", 55000)
    assert accepts_offer("तुमचा 427 रुपयांचा ऑफर मान्य आहे", 427)
    assert not accepts_offer("Aapka offer 427 hai lekin hamara rate 441 hai", 427)  # no acceptance word
    assert not accepts_offer("ok, our rate is 441 per bag", 427)  # their own price, not ours


def test_a_supplier_accepting_our_offer_in_words_is_priced_as_our_offer():
    st, svc = _world()
    st, d1, _ = _reply(st, svc, "Rate 62000 per tonne", rate=62000.0)
    assert d1.action == "counter"
    ours = st.threads["r-s1"].offer.rate
    st, d2, _o = _reply(st, svc, f"Ji, aapka offer {ours:.0f} per tonne sweekar hai", n=2)
    assert d2.action in ("accept_pending_approval", "wait") and "accepted our offer" in d2.reason
