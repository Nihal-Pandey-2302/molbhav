"""FA43: a relative delivery date in a supplier's message ("agle mahine ki 10 tak") reaches the delivery-date check."""
from molbhav.agent.live import plan as planmod
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine

REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S10": "human"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _session(tmp_path):
    s = LiveSession(tmp_path / "fa43", REQ)
    s.plan = planmod.build(s.request, s.settings, "fa43")
    s._prepare()
    return s


def _msg(s, text):
    tid = next(iter(s.state.threads))
    return InboundMessage("m1", tid, "S10", "2026-12-14T10:00:00+00:00", "text", raw_text=text, text=text)


def _line(date=None):
    return QuoteLine("q1", "S10", "tmt 12", sku="TMT-12-FE500D", qty=2.0, qty_unit="tonne", rate=60000.0, rate_unit="tonne",
                     gst_included=False, freight="included", delivery_date=date)


def test_a_relative_date_is_set_on_a_line_the_reader_left_without_one(tmp_path):
    s = _session(tmp_path)
    ln = _line()
    s._date_phrase([ln], _msg(s, "60000 per tonne, agle mahine ki 10 tak delivery"))
    assert ln.delivery_date == "2027-01-10"  # after the need-by of 2026-12-18: FA40 asks once, then holds
    assert any(r[1] == "delivery_date_phrase" or "delivery_date_phrase" in str(r) for r in s.store.db.execute(
        "select * from audit").fetchall())


def test_a_date_the_reader_found_is_never_overwritten(tmp_path):
    s = _session(tmp_path)
    ln = _line("2026-12-16")
    s._date_phrase([ln], _msg(s, "60000 per tonne, do hafte baad delivery"))
    assert ln.delivery_date == "2026-12-16"


def test_a_credit_term_is_not_a_delivery_date(tmp_path):
    s = _session(tmp_path)
    ln = _line()
    s._date_phrase([ln], _msg(s, "60000 per tonne, payment 15 din mein"))
    assert ln.delivery_date is None


