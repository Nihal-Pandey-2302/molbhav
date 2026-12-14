"""FW39 gate: 200 seeds of the limits-and-pressure money fuzz hold L1-L5 (and I1-I4); with the owner-change re-check removed, a seed in
the first 300 fails; seed 425 (a crash in `_release_reserves` after a walk) is a strict xfail until agent fixes it."""
import pytest

from molbhav.agent.live import changes
from molbhav.sim import money_fuzz_limits as ml


def test_200_seeds_hold_the_limit_and_bluff_invariants(tmp_path):
    bad = [(s, str(f)[:160]) for s in range(200) if (f := ml.one(s, tmp_path)) is not None]
    assert not bad, bad[:5]


def test_the_fuzz_notices_a_removed_recheck(tmp_path, monkeypatch):
    monkeypatch.setattr(changes, "_recheck", lambda s, changed: [])
    assert any(ml.one(s, tmp_path) is not None for s in range(300)), "no seed noticed that a lowered walk-away is not re-checked"


@pytest.mark.xfail(strict=True, reason="seed 425: a walk with a reserve crashes `_release_reserves` (deliver(None))")
def test_seed_425_does_not_crash(tmp_path):
    assert ml.one(425, tmp_path) is None
