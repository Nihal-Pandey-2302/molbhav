"""FA45 (sie FS41 marks) and FA44: two rates for one item are asked about; a priced message with no readable line is asked
about, never treated as 'no quote'."""
from datetime import UTC, datetime

from molbhav.agent.live import plan as planmod
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.stubs import StubIntake

SKU = "TMT-12-FE500D"
REQ = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S10": "human"},
       "settings": {"engine": "stub", "approve": "auto-deny"}}


def _session(tmp_path):
    s = LiveSession(tmp_path / "fa45", REQ)
    s.plan = planmod.build(s.request, s.settings, "fa45")
    s.plan.intake = StubIntake({})
    s._prepare()
    return s


def _line(mid, rate, comp=None, n=1):
    sp = {"_competing": {"group": 1, "n": n, "of": 2, "label": comp}} if comp is not None else {}
    return QuoteLine(f"{mid}-q{n}", "S10", "12 sutta saria", sku=SKU, qty=2.0, qty_unit="tonne", rate=rate, rate_unit="tonne",
                     gst_included=False, freight="included", spans=sp)


def _feed(s, mid, text, lines, intent="quote"):
    tid = next(iter(s.state.threads))
    s.plan.intake.registry[mid] = (lines, None)
    now = datetime.now(UTC).isoformat()
    s._handle(InboundMessage(mid, tid, "S10", now, "text", raw_text=text, text=text, lang=None, intent=intent, read_by="as_is"))
    return tid


def _out(s):
    return [e["body"] for e in s.store.events_since(0) if e["kind"] == "message_out"]


def test_competing_rates_are_asked_once_and_kept_out_of_the_comparison(tmp_path):
    s = _session(tmp_path)
    ls = [_line("m1", 61000.0, "quote dated 10-12-2026", 1), _line("m1", 59000.0, "REVISED", 2)]
    tid = _feed(s, "m1", "Quote 61000 per tonne dated 10-12-2026. REVISED 59000 per tonne", ls)  # the dates in the question are in their text (rule 4)
    asks = [o for o in _out(s) if o.get("status") == "sent" and "different rates" in o["text"]]
    assert len(asks) == 1 and "61,000" in asks[0]["text"] and "59,000" in asks[0]["text"]
    th = s.state.threads[tid]
    assert th.quote is None and th.landed is None and th.status == "asked"
    assert not s.store.db.execute("select 1 from quote_lines where thread_id=?", (tid,)).fetchall()  # nothing compared
    assert not any(o.get("purpose") == "accept" for o in _out(s)) and s.state.po_supplier is None
    # the same two rates again: not asked a second time
    _feed(s, "m2", "Quote 61000 per tonne. REVISED 59000 per tonne",
          [_line("m2", 61000.0, "quote dated 10-12-2026", 1), _line("m2", 59000.0, "REVISED", 2)])
    assert len([o for o in _out(s) if "different rates" in o["text"] and o.get("status") == "sent"]) == 1


def test_the_supplier_answering_with_one_rate_is_priced_as_usual(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "61000 and 59000", [_line("m1", 61000.0, "a", 1), _line("m1", 59000.0, "b", 2)])
    tid = _feed(s, "m2", "59000 per tonne is my rate", [_line("m2", 59000.0)])
    th = s.state.threads[tid]
    assert th.quote is not None and th.quote.rate == 59000.0


def test_an_open_order_for_a_supplier_who_then_sends_competing_rates_is_withdrawn(tmp_path):
    s = _session(tmp_path)
    tid = _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])  # an order-worthy rate
    s.state.po_supplier = None
    _feed(s, "m2", "52000 or 50000", [_line("m2", 52000.0, "a", 1), _line("m2", 50000.0, "b", 2)])
    assert s.state.threads[tid].quote is None and s.po_open is None


def test_a_message_with_prices_but_no_readable_line_is_asked_about_not_ignored(tmp_path):  # FA44
    s = _session(tmp_path)
    tid = _feed(s, "m1", "Sir 12 mm ka rate 59500 per tonne, GST alag", [])
    th = s.state.threads[tid]
    sent = [o for o in _out(s) if o.get("status") == "sent" and o.get("purpose") == "ask"]
    assert sent, "the supplier must be asked, not left as having no quote"
    assert th.status in ("asked", "handed_to_owner", "held")
    ds = [e["body"]["action"] for e in s.store.events_since(0) if e["kind"] == "decision"]
    assert ds and ds[-1] in ("ask", "hold")
    # asked once: the same unreadable message again is held for the owner, not asked a second time
    _feed(s, "m2", "Sir 12 mm ka rate 59500 per tonne, GST alag", [])
    assert len([o for o in _out(s) if o.get("status") == "sent" and o.get("purpose") == "ask"]) == len(sent)


def test_an_ask_the_guard_blocks_is_audited_and_the_thread_is_held_not_left_asked(tmp_path):  # ship's tunnel trial
    s = _session(tmp_path)
    s.svc.guard = lambda text, lang: ("test-guard", "block", 0.9)
    ls = [_line("m1", 61000.0, "a", 1), _line("m1", 59000.0, "b", 2)]
    tid = _feed(s, "m1", "61000 or 59000", ls)
    assert s.state.threads[tid].status == "held"
    assert not [o for o in _out(s) if o.get("status") == "sent" and "different rates" in o["text"]]
    tools = [e["tool"] for e in s.store.audit_rows()] if hasattr(s.store, "audit_rows") else []
    notes = [e["body"].get("code") for e in s.store.events_since(0) if e["kind"] == "notice"]
    assert "ask_not_sent" in notes and (not tools or "say_dropped" in tools)
