"""FA17: a quote outside the fair-price band (unit mismatch, 5/6 swap, plain outlier) is asked about, in
the supplier's language, before any counter or accept; the band and reason are in the decision."""

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.draft import TemplateDrafter
from molbhav.negotiate.engine import Services, start, step
from molbhav.negotiate.state import Event, State
from molbhav.negotiate.stubs import stub_world

SKU = "TMT-12-FE500D"


def _setup(on=True, lang=None):
    world, req, _ = stub_world()
    world.history = [{"order_id": f"H{i}", "date": "2026-10-01", "supplier_id": "s9",
                      "lines": [{"sku": SKU, "unit": "tonne", "rate_ex_gst": r, "gst_rate": 0.18}]}
                     for i, r in enumerate((54000.0, 55500.0, 56000.0, 55000.0))]
    st = State("r", "s", "2026-12-02", req, settings={"price_band": on})
    svc = Services(world, TemplateDrafter())
    st, _, _ = start(st, svc)
    if lang:
        for t in st.threads.values():
            t.lang = lang
    return st, svc


def _line(rate, unit="tonne", **kw):
    d = {"quote_line_id": "q1", "supplier_id": "s1", "raw_item": "tmt", "sku": SKU, "qty": 2,
         "qty_unit": "tonne", "rate": rate, "rate_unit": unit, "gst_included": False,
         "freight": "included"}
    d.update(kw)
    return QuoteLine(**d)


def _reply(st, svc, line, text="rate"):
    m = InboundMessage(f"m{st.step}", "r-s1", "s1", "t", "text", raw_text=text, text=text, intent="quote")
    return step(st, Event("reply", m, [line]), svc)


def test_unit_mismatch_is_asked_not_countered():
    st, svc = _setup()
    st, d, outs = _reply(st, svc, _line(55.0))  # 55 per tonne: it is per kg
    assert d.action == "ask" and "price_band" in d.rules and "unit_mismatch" in d.rules
    assert outs and outs[0].purpose == "ask" and "55 per kg" in outs[0].text and outs[0].claim_check_ok
    assert not any(o.purpose in ("counter", "accept") for o in outs)
    assert st.threads["r-s1"].band["numbers"]


def test_outlier_is_asked_in_the_suppliers_language():
    st, svc = _setup(lang="hi")
    st, d, outs = _reply(st, svc, _line(170000.0))
    assert d.action == "ask" and "out_of_band" in d.rules
    assert any("ऀ" <= c <= "ॿ" for c in outs[0].text)  # Devanagari


def test_normal_quote_and_setting_off_go_on_to_negotiation():
    st, svc = _setup()
    st, d, _ = _reply(st, svc, _line(60000.0))
    assert "price_band" not in d.rules
    st, svc = _setup(on=False)
    st, d, _ = _reply(st, svc, _line(55.0))
    assert "price_band" not in d.rules


def test_asked_once_then_their_repeat_stands():
    st, svc = _setup()
    st, d, _ = _reply(st, svc, _line(170000.0))
    assert d.action == "ask"
    st, d2, outs = _reply(st, svc, _line(170000.0, quote_line_id="q2"))
    assert "price_band" not in d2.rules
    assert not (outs and outs[0].text == st.threads["r-s1"].band["text"])
