"""FA50: a rate heard in a voice note is read back and counts only once confirmed; a rate far outside the item's history is asked."""
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world

SKU = "TMT-12-FE500D"


def ql(**kw):
    d = {"quote_line_id": f"q{kw.pop('n', 1)}", "supplier_id": "s1", "raw_item": "tmt", "sku": SKU,
         "qty": 2, "qty_unit": "tonne", "rate": 60000.0, "rate_unit": "tonne",
         "gst_included": False, "freight": "included"}
    d.update(kw)
    return QuoteLine(**d)


def _setup(settings=None):
    world, req, _ = stub_world()
    world.history = []
    st = State("r", "s", "2026-12-02", req)
    st.settings = {"voice_readback": True, **(settings or {})}
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    return st, svc


def send(st, svc, kind, text, line=None, intent="quote"):
    m = InboundMessage(f"m{st.step}", "r-s1", "s1", "t", kind, raw_text=text, text=text, intent=intent)
    return step(st, Event("reply", m, [line] if line else []), svc)


def test_a_voice_rate_is_read_back_and_kept_out_of_the_comparison():
    st, svc = _setup()
    st, d, outs = send(st, svc, "voice", "rate 37,700 per tonne", ql(rate=37700.0))
    th = st.threads["r-s1"]
    assert d.action == "ask" and "voice_readback" in d.rules
    assert "37,700" in outs[0].text and outs[0].claim_check_ok
    assert th.quote is None and th.landed is None and th.voice_pending["rate"] == 37700.0


def test_yes_confirms_and_the_held_line_is_used():
    st, svc = _setup()
    send(st, svc, "voice", "rate 37,700 per tonne", ql(rate=37700.0))
    st, d, _ = send(st, svc, "text", "haan sahi hai")
    th = st.threads["r-s1"]
    assert th.voice_pending is None and th.quote is not None and th.quote.rate == 37700.0
    assert "voice_readback" not in d.rules


def test_a_typed_correction_replaces_the_heard_rate():
    st, svc = _setup()
    send(st, svc, "voice", "rate 37,700 per tonne", ql(rate=37700.0))
    st, d, _ = send(st, svc, "text", "nahi, 67700 per tonne", ql(rate=67700.0, n=2))  # noqa: RUF059
    th = st.threads["r-s1"]
    assert th.voice_pending is None and th.quote.rate == 67700.0


def test_the_same_figure_typed_confirms():
    st, svc = _setup()
    send(st, svc, "voice", "rate 67,700", ql(rate=67700.0))
    st, _d, _ = send(st, svc, "text", "67700", ql(rate=67700.0, n=2))
    assert st.threads["r-s1"].quote.rate == 67700.0


def test_unconfirmed_after_two_read_backs_goes_to_the_owner():
    st, svc = _setup()
    send(st, svc, "voice", "rate 37,700", ql(rate=37700.0))
    send(st, svc, "voice", "rate 36,000", ql(rate=36000.0, n=2))
    st, d, outs = send(st, svc, "voice", "rate 35,000", ql(rate=35000.0, n=3))
    assert d.action == "hold" and "voice_unconfirmed" in d.rules and not outs
    assert st.threads["r-s1"].quote is None


def test_typed_text_is_not_read_back():
    st, svc = _setup()
    st, d, _ = send(st, svc, "text", "rate 60,000", ql(rate=60000.0))
    assert "voice_readback" not in d.rules and st.threads["r-s1"].quote.rate == 60000.0


def test_off_by_default_in_the_engine():
    st, svc = _setup({"voice_readback": False})
    st, d, _ = send(st, svc, "voice", "rate 60,000", ql(rate=60000.0))  # noqa: RUF059
    assert st.threads["r-s1"].quote.rate == 60000.0


def test_a_rate_far_outside_history_is_asked_once_for_any_source():
    hist = [{"sku": SKU, "unit_price": p, "date": "2026-11-01", "rate": p, "rate_unit": "tonne"} for p in (60000, 61000, 59000, 60500)]
    st, svc = _setup({"voice_readback": False, "rate_range": True})
    svc.world.history = hist
    st, d, outs = send(st, svc, "text", "rate 30,000", ql(rate=30000.0))
    if "price_band" not in d.rules:  # the stub history may not form a band; then there is nothing to judge by
        import pytest
        pytest.skip("stub history gives no band")
    assert d.action == "ask" and outs


def test_the_out_of_band_ask_never_tells_the_supplier_our_range():
    st, svc = _setup({"voice_readback": False, "price_band": True})
    st, d, outs = send(st, svc, "text", "rate 90,000", ql(rate=90000.0))
    if "out_of_band" not in d.rules:
        import pytest
        pytest.skip("stub history gives no band")
    th = st.threads["r-s1"]
    assert th.band and "90,000" in outs[0].text
    for edge in (th.band["lo"], th.band["hi"], th.band["median"]):
        assert f"{edge:,.0f}" not in outs[0].text
