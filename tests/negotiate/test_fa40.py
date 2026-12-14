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
