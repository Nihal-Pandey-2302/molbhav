"""FA40: a delivery date in the past (the 2024 bug: "24 Dec" read with the wrong year) or after the owner's need-by is never
carried into a deal silently: asked once, then held for the owner with the reason."""

from test_fa34 import SKU, _world

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.engine import _accept, step
from molbhav.negotiate.state import Event


def _reply_dated(st, svc, date, rate=60000.0, n=1, intent="quote"):
    m = InboundMessage(f"m{st.step}-{n}", "r-s1", "s1", "2026-12-02T10:00:00", "text",
                       raw_text=f"rate {rate:.0f} per tonne, delivery {date}", text=f"rate {rate:.0f} per tonne, delivery 24 Dec",
                       intent=intent)
    line = QuoteLine(f"q{n}", "s1", "tmt", sku=SKU, qty=2, qty_unit="tonne", rate=rate, rate_unit="tonne",
                     gst_included=False, freight="included", delivery_date=date)
    return step(st, Event("reply", m, [line]), svc)


def test_a_past_year_delivery_date_is_asked_not_accepted():
    st, svc = _world()
    st, d, outs = _reply_dated(st, svc, "2024-12-24")
    th = st.threads["r-s1"]
    assert d.action == "ask" and "delivery_date_past" in d.rules
    assert th.status != "deal_ready" and not st.done and st.po_supplier is None
    assert outs and "delivery" in outs[0].text.lower()


def test_the_same_past_date_twice_goes_to_the_owner_with_the_reason():
    st, svc = _world()
    st, _d, _ = _reply_dated(st, svc, "2024-12-24")
    st, d2, outs = _reply_dated(st, svc, "2024-12-24", n=2)
    th = st.threads["r-s1"]
    assert d2.action == "hold" and th.status == "handed_to_owner" and not outs
    assert "delivery_date" in d2.reason and not st.done


def test_a_delivery_after_need_by_is_held_with_the_reason():
    st, svc = _world()
    late = "2099-01-01"
    st, d, _ = _reply_dated(st, svc, late)
    th = st.threads["r-s1"]
    assert d.action == "hold" and "need_by" in d.rules and th.status == "held"
    assert late in d.reason and st.po_supplier is None


def test_every_route_to_a_deal_checks_the_date():
    st, svc = _world()
    st, _d, _ = _reply_dated(st, svc, "2026-12-03")  # a fine date first: the thread has a priced quote
    th = st.threads["r-s1"]
    th.quote.delivery_date = "2024-12-24"  # the quote on record carries the bad date (e.g. a later owner accept)
    st, d, outs = _accept(st, th, svc, "owner accepted the last price")
    assert d.action == "hold" and th.status == "handed_to_owner" and not outs and st.po_supplier is None
    th.quote.delivery_date = "2026-12-03"
    st, d, _ = _accept(st, th, svc, "again, with a good date")
    assert d.action != "hold" and th.status == "deal_ready"


def test_a_good_delivery_date_is_priced_as_before():
    st, svc = _world()
    st, d, _ = _reply_dated(st, svc, "2026-12-03")
    assert d.action in ("counter", "accept_pending_approval") and "delivery_date_past" not in d.rules


def test_an_offer_with_a_bad_delivery_date_is_not_the_one_we_compare_against():
    from molbhav.negotiate.engine import _best_other

    st, svc = _world()
    st, _d, _ = _reply_dated(st, svc, "2026-12-03")
    other = next(iter(st.threads.values()))
    assert other is st.threads["r-s1"]
    # a second thread that quotes cheaper but with the 2024 date: never the benchmark
    import copy
    t2 = copy.deepcopy(other)
    t2.thread_id, t2.supplier_id = "r-s2", "s2"
    t2.quote.delivery_date = "2024-12-24"
    st.threads["r-s2"] = t2
    assert _best_other(st, other, svc) is None
    t2.quote.delivery_date = "2026-12-03"
    assert _best_other(st, other, svc) is t2


def test_the_acceptance_asks_the_supplier_to_confirm_delivery_by_need_by_and_passes_the_claim_check():  # FA40b
    st, svc = _world()
    st, _d, _ = _reply_dated(st, svc, None, rate=52000.0)
    th = st.threads["r-s1"]
    st, d, outs = _accept(st, th, svc, "test")
    assert d.action != "hold" and outs
    txt = outs[0].text
    need = st.requirement.need_by
    assert outs[0].claim_check_ok and str(int(need[-2:])) in txt and "confirm" in txt.lower()
    assert any(c.get("kind", getattr(c, "kind", None)) == "date" for c in outs[0].claims)


def test_no_delivery_ask_when_the_supplier_already_stated_a_date():  # FA40b
    st, svc = _world()
    st, _d, _ = _reply_dated(st, svc, "2026-12-03", rate=52000.0)
    th = st.threads["r-s1"]
    st, d, outs = _accept(st, th, svc, "test")
    assert d.action != "hold" and outs and "delivery by" not in outs[0].text.lower()


def test_delivery_status_for_the_approval_card():  # FA40b
    from molbhav.negotiate.run import delivery_status

    assert delivery_status(None, "2026-12-18", "2026-12-02")["confirmed_by_supplier"] == "not_yet_stated"
    ok = delivery_status("2026-12-10", "2026-12-18", "2026-12-02")
    assert ok["confirmed_by_supplier"] == "yes" and ok["stated"] == "2026-12-10"
    late = delivery_status("2026-12-24", "2026-12-18", "2026-12-02")
    assert late["confirmed_by_supplier"] == "they_said" and "2026-12-24" in late["text"]
    assert delivery_status("2024-12-24", "2026-12-18", "2026-12-02")["confirmed_by_supplier"] == "they_said"


def test_the_real_drafters_acceptance_template_carries_the_delivery_ask_in_every_language():  # FA40b
    from molbhav.negotiate.templates import compose

    for lang in ("en", "hinglish", "hi", "mr"):
        text, claims = compose("accept", lang, {"item": "TMT", "offer_text": "Rs 52,000 per tonne", "offer_value": 52000.0,
                                                 "deliver_by_text": "18 Dec", "deliver_by_iso": "2026-12-18"})
        assert "18" in text, lang
        date = [c for c in claims if c.kind == "date"]
        assert date and date[0].value == "2026-12-18"
    text, _c = compose("accept", "en", {"item": "TMT", "offer_text": "Rs 52,000 per tonne", "offer_value": 52000.0})
    assert "18" not in text  # nothing added when there is no need-by to state
