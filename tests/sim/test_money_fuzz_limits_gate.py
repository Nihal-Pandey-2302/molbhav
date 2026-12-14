"""FW39 gate: 200 seeds of the limits-and-pressure money fuzz hold L1-L5 (and I1-I4); with the owner-change re-check removed, a seed in
the first 300 fails; seed 425 (a crash in `_release_reserves` after a walk, fixed in FA54) must not crash."""
from molbhav.agent.live import changes
from molbhav.sim import money_fuzz_limits as ml

FLOORS = {"limit_changes": 100, "accepts_sent": 10, "cards": 50, "withdrawn_orders": 10, "owner_questions": 50, "competing_claims": 10,
          "messages_out": 500}


def test_200_seeds_hold_the_limit_and_bluff_invariants(tmp_path):
    ml.COV.clear()
    bad = [(s, str(f)[:160]) for s in range(200) if (f := ml.one(s, tmp_path)) is not None]
    assert not bad, bad[:5]
    low = {k: (ml.COV.get(k, 0), v) for k, v in FLOORS.items() if ml.COV.get(k, 0) < v}  # FW40 b11
    assert not low, f"coverage below floor (got, floor): {low}"


def test_the_fuzz_notices_a_removed_recheck(tmp_path, monkeypatch):
    monkeypatch.setattr(changes, "_recheck", lambda s, changed: [])
    assert any(ml.one(s, tmp_path) is not None for s in range(300)), "no seed noticed that a lowered walk-away is not re-checked"


def test_seed_425_does_not_crash(tmp_path):
    assert ml.one(425, tmp_path) is None
