"""FA28 crash resume: a simulated supplier keeps its thread across a restart when given a persist_dir."""
from types import SimpleNamespace

from molbhav.world.runtime import live_sims


def _out(text, sid="S01"):
    return SimpleNamespace(text=text, thread_id=f"T-{sid}", supplier_id=sid)


def _run(persist, counters):
    r = live_sims("TMT-12-FE500D", backend="scripted", supplier_ids=["S01"], run_id="resume-test", persist_dir=persist,
                  out_dir=persist / "media" if persist else None)
    sim = r["sims"]["S01"]
    return [sim.reply(_out(c), "2026-12-14T10:00:00+05:30").text for c in counters]


ENQ = "Need 2 tonne 12 mm TMT, rate please"
OFFERS = [ENQ, "our offer is 51000 per tonne", "our offer is 52500 per tonne", "our offer is 53500 per tonne"]


def test_resumed_supplier_continues_its_concession_path(tmp_path):
    whole = _run(None, OFFERS)  # one process, no restart
    first = _run(tmp_path, OFFERS[:2])  # process 1 dies after two replies
    rest = _run(tmp_path, OFFERS[2:])  # process 2 picks the thread up
    assert first + rest == whole
    assert (tmp_path / "sim-S01-TMT-12-FE500D.json").exists()


def test_without_persist_a_restart_forgets(tmp_path):
    whole = _run(None, OFFERS)
    assert _run(None, OFFERS[2:])[0] != whole[2]  # a fresh supplier answers the 3rd counter as its first reply


def test_damaged_state_starts_fresh_and_does_not_fail(tmp_path):
    (tmp_path / "sim-S01-TMT-12-FE500D.json").write_text("{not json")
    assert _run(tmp_path, [ENQ])
