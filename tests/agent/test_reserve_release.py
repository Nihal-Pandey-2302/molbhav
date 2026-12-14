"""FA49: an in-limit offer held in reserve (cheaper_elsewhere) is not forgotten when the cheaper supplier walks, and the owner
summary never says "no offer inside your limits" while the ledger holds one."""
from datetime import UTC, datetime

from molbhav.agent import summary as sm
from molbhav.agent.live import plan as planmod
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.stubs import StubIntake

SKU = "TMT-12-FE500D"
REQ = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": "2026-12-24", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S01": "human", "S02": "human"},
       "settings": {"engine": "stub", "approve": "ask", "approval_timeout_s": 60}}


def _session(tmp_path):
    s = LiveSession(tmp_path / "fa49", REQ)
    s.plan = planmod.build(s.request, s.settings, "fa49")
    s.plan.intake = StubIntake({})
    s._prepare()
    return s


def _quote(s, sid, mid, rate):
    tid = f"{s.run_id}-{sid}"
    ln = QuoteLine(f"{mid}-q1", sid, "12 sutta saria", sku=SKU, qty=2.0, qty_unit="tonne", rate=rate, rate_unit="tonne",
                   gst_included=False, freight="included")
    s.plan.intake.registry[mid] = ([ln], None)
    s._handle(InboundMessage(mid, tid, sid, datetime.now(UTC).isoformat(), "text", raw_text=f"{rate} per tonne",
                             text=f"{rate} per tonne", intent="quote", read_by="as_is"))
    return s.state.threads[tid]


def test_the_reserved_offer_comes_back_when_the_cheaper_supplier_walks(tmp_path):
    s = _session(tmp_path)
    t1 = _quote(s, "S01", "m1", 57000.0)  # landed 67,260: inside the walk-away 68,800, above the target
    t1.status, t1.last_rules = "standby", ["cheaper_elsewhere"]  # what the engine did while S02 looked cheaper
    t2 = _quote(s, "S02", "m2", 56500.0)
    t2.status = "walked"  # S02 walked
    assert t1.thread_id not in s.pending
    s._release_reserves()
    assert t1.status == "deal_ready" and t1.thread_id in s.pending  # an acceptance waiting for the owner, not sent
    assert s._maybe_raise(force=True) and s.po_open["po"].supplier_id == "S01"
    assert not any(e["body"].get("status") == "sent" and e["body"].get("purpose") == "accept"
                   for e in s.store.events_since(0) if e["kind"] == "message_out")


def test_the_reserve_stays_while_a_cheaper_supplier_is_still_in_play(tmp_path):
    s = _session(tmp_path)
    t1 = _quote(s, "S01", "m1", 57000.0)
    t1.status, t1.last_rules = "standby", ["cheaper_elsewhere"]
    t2 = _quote(s, "S02", "m2", 52000.0)  # cheaper and still live
    t2.status = "countered"
    s._release_reserves()
    assert t1.status == "standby" and t1.thread_id not in s.pending


def test_an_offer_above_the_walk_away_or_a_switch_standby_is_never_released(tmp_path):
    s = _session(tmp_path)
    t1 = _quote(s, "S01", "m1", 61000.0)  # landed 71,980 > 68,800
    t1.status, t1.last_rules = "standby", ["cheaper_elsewhere"]
    s.state.threads[f"{s.run_id}-S02"].status = "walked"
    s._release_reserves()
    assert t1.status == "standby"
    t2 = _quote(s, "S02", "m2", 57000.0)
    t2.status, t2.last_rules = "standby", []  # parked by a switch, not by cheaper_elsewhere
    s._release_reserves()
    assert t2.status == "standby" and t2.thread_id not in s.pending


def test_the_summary_never_says_no_offer_inside_limits_while_the_ledger_has_one():
    facts = {"in_limit": [{"supplier": "Shree Ganesh Steel Traders", "landed": 67260.0, "status": "standby"}],
             "asked": ["Shree Ganesh Steel Traders", "Jagdamba Iron & Steel"], "answered": 2, "silent": [], "best": None,
             "held": [], "approval": None, "ordered": None, "open_questions": 1}
    lines = sm.render(facts, "en")
    assert not any("No supplier gave an offer" in ln for ln in lines)
    assert any("Shree Ganesh Steel Traders" in ln and "67,260" in ln for ln in lines) and not sm.numbers_ok(lines, facts)
    assert sm.statements_ok([sm.T["no_best"]["en"]], facts) == ["no_best"]
    assert sm.statements_ok([sm.T["no_best"]["en"]], {**facts, "in_limit": []}) == []


def _questions(s):
    return [(e["body"]["kind"], e["body"]["text"][:90]) for e in s.store.events_since(0) if e["kind"] == "owner_question"]


def test_a_walk_while_the_order_waits_offers_keep_or_switch_when_the_walked_price_is_cheaper(tmp_path):
    s = _session(tmp_path)
    t1 = _quote(s, "S01", "m1", 57000.0)
    t1.status = "deal_ready"
    s.pending[t1.thread_id] = None  # the acceptance waits for the owner
    s.pending.pop(t1.thread_id)
    s.state.threads  # noqa: B018
    t2 = _quote(s, "S02", "m2", 56000.0)
    t2.status = "walked"
    # S01's order is already waiting
    from molbhav.negotiate.engine import _accept
    s.state, _d, outs = _accept(s.state, t1, s.svc, "test")
    s.deliver(outs)
    assert s._maybe_raise(force=True) and s.po_open["po"].supplier_id == "S01"
    s._offer_last_price(t2.thread_id, "Jagdamba")
    assert [k for k, _ in _questions(s)] == ["switch_offer"], _questions(s)


def test_a_walk_with_a_reserve_asks_about_the_walked_price_and_the_reserve_is_raised_as_the_order(tmp_path):
    s = _session(tmp_path)
    t1 = _quote(s, "S01", "m1", 57000.0)
    t1.status, t1.last_rules = "standby", ["cheaper_elsewhere"]
    t2 = _quote(s, "S02", "m2", 56000.0)
    t2.status = "walked"
    s._release_reserves()  # the reserve comes back
    assert s._maybe_raise(force=True) and s.po_open["po"].supplier_id == "S01"
    s._offer_last_price(t2.thread_id, "Jagdamba")  # S02's last price is cheaper: keep or switch against S01's order
    assert [k for k, _ in _questions(s)] == ["switch_offer"], _questions(s)
