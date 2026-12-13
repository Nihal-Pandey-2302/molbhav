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
    def __init__(self, greeting="", closing=""):
        self.calls, self.greeting, self.closing = [], greeting, closing

    def draft(self, purpose, lang, facts):
        self.calls.append(purpose)
        return "model text", []

    def wording(self, purpose, lang, facts):
        self.calls.append(purpose)
        return self.greeting, self.closing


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
    h.draft("counter", "en", COUNTER_FACTS)
    h.draft("accept", "en", {"item": "X", "offer_text": "Rs 1.00 per bag", "offer_value": 1.0})
    assert llm.calls == ["counter", "accept"] and h.templated == 4  # model only words greetings


COUNTER_FACTS = {"item": "Cement PPC bag", "offer_text": "Rs 396.47 per bag", "offer_value": 396.47,
                 "offer_record": "limit:X", "their_text": "Rs 422.00 per bag",
                 "their_value": 422.0, "their_record": "q-s1"}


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



from molbhav.negotiate.templates import compose, has_number


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "mr"])
def test_our_offer_is_worded_as_ours_in_every_language(lang):
    """stress-04 / stress-11: our offer was worded as 'your rate'. The template cannot do that."""
    text, claims = compose("counter", lang, COUNTER_FACTS)
    assert "Rs 396.47 per bag" in text and "422" not in text  # their quote is not restated
    assert {c.text: c.kind for c in claims} == {"Rs 396.47 per bag": "own_offer"}
    for wrong in ("your rate", "your quote", "aapka rate", "aapka quote", "तुमचा दर", "आपका"):
        assert wrong not in text.lower()


def test_competitor_sentence_attribution_and_accept_and_decline():
    f = dict(COUNTER_FACTS, competitor_text="Rs 356.00 per bag, plus GST, plus loading",
             competitor_value=356.0, competitor_record="q-s2")
    text, claims = compose("counter", "en", f)
    assert "Another supplier has quoted Rs 356.00 per bag, plus GST, plus loading." in text
    assert [c.kind for c in claims] == ["own_offer", "competing_price"]
    t, c = compose("accept", "mr", COUNTER_FACTS)
    assert "Rs 396.47 per bag" in t and [x.kind for x in c] == ["own_offer"]
    t, c = compose("decline", "hi", COUNTER_FACTS)
    assert not any(ch.isdigit() for ch in t.replace("Fe500D", "")) and c == []


def test_any_digit_or_number_word_in_the_models_wording_blocks_the_message():
    for bad in ("Your rate is 396.47", "सर 5 मिनट", "aapka rate teen sau hai", "two minutes",
                "दो मिनट", "५०"):
        assert has_number(bad), bad
    for ok in ("Namaste ji,", "Thank you for the quick reply.", "कृपया कळवा", "Dhanyavaad"):
        assert not has_number(ok), ok
    h = HybridDrafter(CountingLLM(greeting="Hello, your rate is 396.47 per bag"))
    with pytest.raises(ValueError):
        h.draft("counter", "en", COUNTER_FACTS)  # attempt 1: blocked, engine redrafts
    text, _ = h.draft("counter", "en", dict(COUNTER_FACTS, attempt=3))  # last try: no model words
    assert text.startswith("Hello,") and "your rate is" not in text


def test_engine_counter_with_a_lying_model_wording_never_reaches_the_supplier():
    from molbhav.contracts import InboundMessage, QuoteLine

    world, req, _ = stub_world()
    llm = CountingLLM(greeting="Aapka rate Rs 396.47 per tonne hai,")  # stress-04 style
    svc = Services(world, HybridDrafter(llm))
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    line = QuoteLine("q1", "s1", "tmt", sku=req.sku, qty=2, qty_unit="tonne", rate=62000.0,
                     rate_unit="tonne", gst_included=False, freight="included")
    m = InboundMessage("m", "r-s1", "s1", "t", "text", raw_text="62000", text="62000")
    st, d, outs = step(st, Event("reply", m, [line]), svc)
    assert d.action == "counter" and outs and outs[0].claim_check_ok
    text = outs[0].text
    assert "396.47" not in text and "Aapka rate" not in text  # model words dropped on the last try
    assert "hamara offer" in text and "62,000.00" not in text
    assert len(st.blocked) >= 2 and "contains a digit" in st.blocked[0]["failures"][0]


def test_claim_check_blocks_a_wrong_figure_for_the_suppliers_own_quote():
    from molbhav.contracts import OutboundMessage

    world, req, _ = stub_world()
    svc = Services(world, HybridDrafter(CountingLLM()))
    st = State("r", "s", "2026-12-02", req)
    st, _, _ = start(st, svc)
    from molbhav.contracts import InboundMessage, QuoteLine

    line = QuoteLine("q1", "s1", "tmt", sku=req.sku, qty=2, qty_unit="tonne", rate=62000.0,
                     rate_unit="tonne", gst_included=False, freight="included")
    m = InboundMessage("m", "r-s1", "s1", "t", "text", raw_text="x", text="x")
    st, _, _ = step(st, Event("reply", m, [line]), svc)
    th = st.threads["r-s1"]
    bad = OutboundMessage("o", th.thread_id, "s1", "en", "Your quote is Rs 55,000.00 per tonne.",
                          "counter", claims=[Claim("Rs 55,000.00 per tonne", "other", 55000.0,
                                                   "q1").__dict__])
    assert not check(bad, th, st, world).ok


def test_live_wording_prompt_leaves_out_the_item_name_and_the_measured_prompt_is_unchanged():
    from molbhav.negotiate import draft as dr

    seen = {}

    class B:
        def complete(self, system, messages):
            from molbhav.agent.llm import Reply
            seen["system"], seen["user"] = system, messages[0]["content"]
            return Reply('{"greeting": "Namaste,", "closing": ""}', 1, 1)

    d = dr.LLMDrafter(B())
    d.wording("counter", "hinglish", {"item": "TMT bar 12 mm Fe500D"})
    assert seen["system"] == dr.WORDING_SYSTEM and "TMT bar 12 mm" in seen["user"]  # as measured
    d.live_wording = True
    d.wording("counter", "hinglish", {"item": "TMT bar 12 mm Fe500D"})
    assert seen["system"] == dr.WORDING_SYSTEM_LIVE and "12" not in seen["user"]
    assert "NO digits" in dr.WORDING_SYSTEM_LIVE and "NO digits" not in dr.WORDING_SYSTEM
