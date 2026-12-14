"""FA52: sie's four FA51 review gaps. A bad order is blocked at raise (no card, no loop); the approval version covers the live
quote; an accept with no own_offer claim fails the check; a dropped accept stays dropped after a restart."""
from test_po_equals_accept_fa51 import _accepts, _events, _feed, _line, _order, _session


def test_an_order_that_fails_its_check_is_blocked_at_raise_with_no_card_and_no_loop(tmp_path):
    s = _session(tmp_path)
    _feed(s, "m1", "52000 per tonne", [_line("m1", 52000.0)])
    _feed(s, "m2", "ok done", [], intent="accept")
    s._po_problems = lambda po: ["order rate 1 is not the supplier's current rate 2"]
    for _ in range(3):
        s._maybe_raise(force=True)
    assert s.po_open is None and not _events(s, "approval_needed")
    blocked = [b for b in _events(s, "decision") if b.get("action") == "po_blocked"]
    assert blocked and blocked[0]["reason"] and blocked[0]["po_id"]
    assert any(p.get("status") == "blocked" for p in s.state.pos)
    assert [e for e in s.store.events_since(0) if e["kind"] == "notice" and e["body"].get("code") == "po_unverifiable"]


def test_a_changed_credit_term_makes_an_approval_stale(tmp_path):
    s = _session(tmp_path)
    po = _order(s)
    th = next(iter(s.state.threads.values()))
    th.quote.credit_days = 45  # not part of rate or landed: only the live-quote hash sees it
    s.store.db.execute("insert into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                       (s.run_id, po.po_id, "po", "approve", "t"))
    assert s._poll_approval() is False
    assert po.status != "approved" and not any(b.get("status") == "sent" for b in _accepts(s))


def test_an_accept_with_no_own_offer_claim_fails_the_check(tmp_path):
    s = _session(tmp_path)
    po = _order(s)
    tid = next(iter(s.state.threads))
    assert s._po_problems(po) == []
    s.pending[tid].claims = []
    assert any("no own_offer claim" in p for p in s._po_problems(po))


def test_an_order_quantity_that_is_not_the_requested_one_fails_the_check(tmp_path):
    s = _session(tmp_path)
    po = _order(s)
    po.lines[0]["qty"] = 5
    assert any("quantity" in p for p in s._po_problems(po))


def test_a_dropped_accept_is_not_restored_after_a_restart(tmp_path):
    s = _session(tmp_path)
    _order(s)
    tid = next(iter(s.state.threads))
    out_id = s.pending[tid].out_id
    assert any(r["out_id"] == out_id for r in s.store.outbound_rows("awaiting_approval"))
    s._drop_pending(tid)
    assert not any(r["out_id"] == out_id for r in s.store.outbound_rows("awaiting_approval"))


def test_a_date_in_the_accept_that_is_not_the_orders_delivery_or_the_need_fails_the_check(tmp_path):
    s = _session(tmp_path)
    po = _order(s)
    tid = next(iter(s.state.threads))
    assert s._po_problems(po) == []
    s.pending[tid].claims = [*s.pending[tid].claims, {"kind": "date", "value": "2026-12-31", "text": "31 Dec"}]
    assert any("date" in p for p in s._po_problems(po))
    s.pending[tid].claims = [c for c in s.pending[tid].claims if c.get("kind") != "date"]
    s.pending[tid].text += " Delivery by 2026-12-28."
    assert any("date" in p for p in s._po_problems(po))
