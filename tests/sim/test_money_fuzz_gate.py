"""FW37 gate: 200 seeds of the money fuzz on the stub engine hold every invariant, and the fuzz is sensitive: with the stale-approval guard removed
from the session, some seed in the first 400 fails."""
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz as mf


def _run(tmp_path, seeds):
    return [(s, mf.one(s, tmp_path)) for s in seeds]


def test_200_seeds_hold_every_money_invariant(tmp_path):
    bad = [(s, str(f)[:160]) for s, f in _run(tmp_path, range(200)) if f is not None]
    assert not bad, bad[:5]


def test_the_fuzz_notices_a_removed_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(LiveSession, "_po_version", lambda self, po: "same")  # an approval is never stale
    monkeypatch.setattr(LiveSession, "_po_problems", lambda self, po: [])
    failed = [s for s, f in _run(tmp_path, range(400)) if f is not None]
    assert failed, "no seed noticed that the stale-approval guard was removed"
