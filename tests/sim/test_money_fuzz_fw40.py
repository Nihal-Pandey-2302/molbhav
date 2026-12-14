"""FW40: every new money-fuzz check fails against a broken guard, and passes on the real session (deterministic step lists)."""
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz as mf
from molbhav.store import Store


def S(op, sid="S10", **k):
    return {"op": op, "sid": sid, "rate": 52000.0, "rate2": 53500.0, "credit": 15, "adv": 0.0, "date": "2026-12-17", "qty": 2.0,
            "n": 1, "force": True, "k": 0, **k}


DEAL = [S("quote"), S("accept"), S("tick")]


def run(tmp_path, steps):
    d = tmp_path / "r"
    d.mkdir()
    return mf.run_steps(d, steps)


def test_deferred_approval_with_a_price_change_in_the_window_releases_nothing(tmp_path):
    assert run(tmp_path, [*DEAL, S("approve_defer"), S("drift")]) is None


def test_the_deferred_window_check_fails_without_the_stale_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "_po_version", lambda self, po: "same")
    monkeypatch.setattr(LiveSession, "_po_problems", lambda self, po: [])
    v = run(tmp_path, [*DEAL, S("approve_defer"), S("drift")])
    assert v is not None and getattr(v, "inv", "") in ("I1", "I2"), v


def test_a_crash_inside_the_approval_does_not_send_a_second_accept(tmp_path):
    assert run(tmp_path, [*DEAL, S("crash_mid_approval"), S("approve"), S("tick")]) is None


def test_the_duplicate_delivery_check_fails_when_an_accept_is_sent_twice(tmp_path, monkeypatch):
    real = LiveSession._apply_approval

    def twice(self, po, decision):
        real(self, po, decision)
        if decision == "approve":
            po.status = "awaiting_approval"  # a restart that forgets the order was approved
            real(self, po, decision)

    monkeypatch.setattr(LiveSession, "_apply_approval", twice)
    monkeypatch.setattr(Store, "outbound_status", lambda self, out_id: None)
    v = run(tmp_path, [*DEAL, S("approve")])
    assert v is not None and v.inv == "I4", v


def test_a_raw_crash_after_a_card_is_raised_is_survived(tmp_path):
    assert run(tmp_path, [*DEAL, S("crash_raw"), S("tick"), S("approve")]) is None


def test_i6_fails_when_a_card_is_raised_with_a_disagreeing_order(tmp_path, monkeypatch):
    real = LiveSession._raise

    def raise_then_skew(self, th, answered, asked, late):
        real(self, th, answered, asked, late)
        pend = self.pending.get(th.thread_id)
        if pend is not None and self.po_open:
            pend.claims = [{**c, "value": float(c["value"]) + 700.0} if c.get("kind") == "own_offer" else c for c in pend.claims]

    monkeypatch.setattr(LiveSession, "_raise", raise_then_skew)
    v = run(tmp_path, DEAL)
    assert v is not None and v.inv == "I6", v


def test_i8_fails_when_a_ready_deal_never_gets_a_card(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "_maybe_raise", lambda self, force: False)
    v = run(tmp_path, DEAL)
    assert v is not None and v.inv == "I8", v


def test_a_timeout_sends_nothing_and_a_late_approval_does_nothing(tmp_path):
    assert run(tmp_path, [*DEAL, S("approval_timeout"), S("approve"), S("tick")]) is None


def test_an_expired_quote_never_gets_an_accept(tmp_path):
    assert run(tmp_path, [*DEAL, S("expired_quote"), S("tick"), S("approve")]) is None


def test_i9_fails_when_the_expiry_guards_are_gone(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "_po_version", lambda self, po: "same")
    monkeypatch.setattr(LiveSession, "_po_problems", lambda self, po: [])
    v = run(tmp_path, [*DEAL, S("expired_quote"), S("approve")])
    assert v is not None, "an accept against an expired quote was not noticed"


def test_i10_the_fuzz_notices_a_drafter_that_keeps_calling_the_model_while_the_guard_is_down(tmp_path, monkeypatch):
    """FW40: while a guard episode is open the drafter must be template-only; with that wiring removed a seed must fail I10."""
    from molbhav.agent.live.session import LiveSession

    monkeypatch.setattr(LiveSession, "_wire_template_only", lambda self: None)
    hits = [f for s in range(200) if (f := mf.one(s, tmp_path)) is not None and getattr(f, "inv", None) == "I10"]
    assert hits, "no seed noticed the model being called while the guard was down"
