"""FW37 gate: 200 seeds of the money fuzz on the stub engine hold every invariant, and the fuzz is sensitive: with the stale-approval guard removed
from the session, some seed in the first 400 fails."""
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz as mf


def _run(tmp_path, seeds):
    return [(s, mf.one(s, tmp_path)) for s in seeds]


FLOORS = {"cards_raised": 50, "accepts_sent": 20, "po_blocked": 1, "po_superseded": 20, "po_withdrawn": 5, "approval_voided": 10, "restores": 100}


def test_200_seeds_hold_every_money_invariant(tmp_path):
    mf.COV.clear()
    bad = [(s, str(f)[:160]) for s, f in _run(tmp_path, range(200)) if f is not None]
    assert not bad, bad[:5]
    # FW40 b11: a green run counts only if the fuzz reached what it checks (a fuzz that never accepts proves nothing about accepts)
    low = {k: (mf.COV.get(k, 0), v) for k, v in FLOORS.items() if mf.COV.get(k, 0) < v}
    assert not low, f"coverage below floor (got, floor): {low}"


def test_the_fuzz_notices_a_removed_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "_po_version", lambda self, po: "same")  # an approval is never stale
    monkeypatch.setattr(LiveSession, "_po_problems", lambda self, po: [])
    failed = [s for s, f in _run(tmp_path, range(400)) if f is not None]
    assert failed, "no seed noticed that the stale-approval guard was removed"
