import pytest

from molbhav.contracts import Claim
from molbhav.negotiate.claims import check
from molbhav.negotiate.draft import HybridDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world
from molbhav.negotiate.templates import Q, render

FACTS = {"item": "TMT bar 12 mm Fe500D", "qty_text": "2 tonne", "qty_value": 2.0,
         "site": "Hadapsar site", "need_by": "2026-12-10"}


class CountingLLM:
    def __init__(self):
        self.calls = []

    def draft(self, purpose, lang, facts):
        self.calls.append(purpose)
        return "model text", []


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "mr"])
def test_enquiry_template_in_every_language_passes_the_claim_check(lang):
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req)
    text, claims = render("enquiry", lang, FACTS)
    assert "2 tonne" in text and "2026-12-10" in text
    sup = next(iter(world.suppliers))
    st, _, outs = start(st, Services(world, HybridDrafter(CountingLLM())))
    assert outs and all(o.claim_check_ok for o in outs)  # templated enquiry went through check
    assert [c.kind for c in claims] == ["quantity", "date"]
    assert sup


def test_ask_template_covers_each_known_field_in_each_language():
    for f, per_lang in Q.items():
        for lg in ("en", "hinglish", "hi", "mr"):
            assert per_lang[lg].strip(), (f, lg)
    t, c = render("ask", "mr", {"item": "X", "fields": ["gst_included", "freight_amount"]})
    assert "GST" in t and c == []
    t, _ = render("ask", "hi", {"item": "X", "fields": ["qty"], "written": True})
    assert "टेक्स्ट" in t


def test_unknown_fields_fall_back_to_the_model():
    assert render("ask", "en", {"item": "X", "fields": ["unit_conversion:bundle->tonne"]}) is None
    assert render("counter", "en", FACTS) is None


def test_hybrid_uses_the_model_only_for_negotiating_messages():
    llm = CountingLLM()
    h = HybridDrafter(llm)
    h.draft("enquiry", "en", FACTS)
    h.draft("ask", "hi", {"item": "X", "fields": ["rate"]})
    h.draft("counter", "en", {"item": "X", "offer_text": "Rs 1", "offer_value": 1.0})
    h.draft("accept", "en", {"item": "X"})
    assert llm.calls == ["counter", "accept"] and h.templated == 2


def test_engine_ask_is_templated_and_claim_checked():
    from molbhav.contracts import InboundMessage, QuoteLine

    world, req, _ = stub_world()
    llm = CountingLLM()
    svc = Services(world, HybridDrafter(llm))
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    line = QuoteLine("q", "s1", "tmt", sku=req.sku, qty=2, qty_unit="tonne", rate=60000.0,
                     rate_unit="tonne", gst_included=None, freight="included")
    m = InboundMessage("m", "r-s1", "s1", "t", "text", raw_text="rate 60000", text="rate 60000")
    st, d, outs = step(st, Event("reply", m, [line]), svc)
    assert d.action == "ask" and outs[0].claim_check_ok and llm.calls == []
    assert "GST" in outs[0].text


def test_claim_check_still_blocks_a_bad_template_number():
    world, req, _ = stub_world()
    st = State("r", "s", "2026-12-02", req)
    st, _, outs = start(st, Services(world, HybridDrafter(CountingLLM())))
    th = next(iter(st.threads.values()))
    bad = outs[0]
    bad.text += " Another buyer pays 62."
    assert not check(bad, th, st, world).ok
    assert Claim
