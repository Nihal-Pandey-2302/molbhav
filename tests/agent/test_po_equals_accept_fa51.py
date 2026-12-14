"""FA51: what the owner approves, the order and the accept sent are the same price. A newer accept voids the older order;
an approval for a stale version is not applied; the order's evidence follows the current quote line."""
from datetime import UTC, datetime

from molbhav.agent.live import plan as planmod
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.stubs import StubIntake

SKU = "TMT-12-FE500D"
REQ = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 70200}, "suppliers": {"S10": "human"},
       "settings": {"engine": "stub", "approve": "ask", "approval_timeout_s": 900}}


def _session(tmp_path):
    s = LiveSession(tmp_path / "fa51", REQ)
    s.plan = planmod.build(s.request, s.settings, "fa51")
    s.plan.intake = StubIntake({})
    s._prepare()
    return s


def _line(mid, rate, **kw):
    return QuoteLine(f"{mid}-q", "S10", "12 sutta saria", sku=SKU, qty=2.0, qty_unit="tonne", rate=rate, rate_unit="tonne",
                     gst_included=False, freight="included", credit_days=15, **kw)


def _feed(s, mid, text, lines, intent="quote"):
    tid = next(iter(s.state.threads))
    s.plan.intake.registry[mid] = (lines, None)
    s._handle(InboundMessage(mid, tid, "S10", datetime.now(UTC).isoformat(), "text", raw_text=text, text=text,
                             lang=None, intent=intent, read_by="as_is"))
    return tid


def _order(s):
    """A supplier quotes, we counter, they accept our number: an order waits for the owner."""
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    _feed(s, "m2", "ok done", [], intent="accept")
    s._maybe_raise(force=True)
    return s.po_open["po"]


def _events(s, kind):
    return [e["body"] for e in s.store.events_since(0) if e["kind"] == kind]


def _accepts(s):
    return [b for b in _events(s, "message_out") if b.get("purpose") == "accept"]


def test_a_newer_accept_voids_the_older_order_and_a_new_card_carries_the_new_price(tmp_path):
    s = _session(tmp_path)
    first = _order(s)
    assert first.status == "awaiting_approval" and abs(s._po_figures(first)[0] - 49900.0) < 0.01
    _feed(s, "m3", "48000 per tonne", [_line("m3", 48000.0)])  # a newer, lower price: a newer pending accept
    assert s.po_open is None  # the old order is voided at once
    s._maybe_raise(force=True)
    cur = s.po_open["po"] if s.po_open else None
    assert cur is not None and cur.po_id != first.po_id
    assert abs(s._po_figures(cur)[0] - 48000.0) < 0.01
    assert first.status != "awaiting_approval"
    assert any(b.get("action") == "po_superseded" for b in _events(s, "decision"))
    assert s._po_problems(cur) == []
    card = _events(s, "approval_needed")[-1]
    assert card["supersedes"] == [first.po_id] and card["accept"]["rate"] == 48000.0


def test_an_approval_of_a_stale_version_is_not_applied_and_sends_nothing(tmp_path):
    s = _session(tmp_path)
    po = _order(s)
    th = next(iter(s.state.threads.values()))
    th.quote.rate = 48000.0  # the records moved on after the card was shown
    s.store.db.execute("insert into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                       (s.run_id, po.po_id, "po", "approve", "t"))
    assert s._poll_approval() is False
    assert not any(b.get("status") == "sent" for b in _accepts(s))
    assert po.status != "approved"
    assert any(e["body"].get("code") == "approval_voided" for e in s.store.events_since(0) if e["kind"] == "notice")


def test_the_orders_rate_evidence_follows_the_current_quote_line():
    from molbhav.negotiate.engine import _merge

    prev = _line("r1", 59000.0)
    prev.spans = {"rate": {"msg_id": "r1", "text": "59,800"}, "credit_days": {"msg_id": "r1", "text": "15"}}
    new = _line("r4", 52000.0)
    new.spans = {"rate": {"msg_id": "r4", "text": "58,950"}}
    new.credit_days = None
    m = _merge(prev, new)
    assert m.spans["rate"]["msg_id"] == "r4" and m.spans["credit_days"]["msg_id"] == "r1"  # untouched field keeps its own
    new2 = _line("r5", 51500.0)
    new2.spans = {}
    m2 = _merge(prev, new2)
    assert "rate" not in m2.spans  # no stale pointer to r1's 59,800
