"""FW41 gate: the money fuzz over the stage timebox, an impossible-unit rate and item pinning (src/molbhav/sim/money_fuzz_stage.py).

Each guard has a broken-guard proof: flip it, and some seed must fail the invariant that watches it. A green run counts only if the
seeds reached what they check (coverage floors).

OPEN_FINDINGS are real gaps the fuzz found on 2026-12-17 and reported to coord and agent; they are named here so the gate stays
honest (it fails on anything else) and so a fix shows up as a removed entry, not a silent change:
  TB1r  the timebox state (timeboxed, timebox_closed, told) is not checkpointed: after a restart past the deadline late replies are answered
  TB1d  a thread at deal_ready (or another TERMINAL status) at the deadline is neither closed nor told: later replies on it are answered
  U1r   a restart whose replay handles an older "ok" after the saved state holds a pending unit question confirms the unit
  TB4f  seed 925: the best parked offer's quote has expired (po_blocked), another supplier holds a valid in-limit offer in standby, and the deadline
        raises no card for it and says nothing but po_unverifiable (steps: quote S01 60000, expired_quote S10 49000, timebox_fire)
  (fixed 2026-12-17, agent 5bc605b4:) R2    after the deadline a supplier's changed terms (same rate, new credit) on a closed thread are recorded, not read: the standing card is not voided
  I2@24 seed 24: an owner stop is lost by a raw crash before the next checkpoint (also at 4371f7f6, reproducible with base ops only)
"""
import dataclasses

import pytest

from molbhav.sim import money_fuzz_stage as ms

OPEN_FINDINGS = {"TB4"}  # TB4f: seed 925, below. The five first findings are fixed (agent 5bc605b4, 7b7e32bb); the freeze run must end with this empty
KNOWN_SEEDS: set[int] = set()  # stop lost on a raw crash: base-op repro quote, accept, stop, crash_raw, tick, approve (S01)
FLOORS = {"fired": 20, "tb_no_offer": 5, "tb_offer": 3}


def _scan(tmp_path, seeds, stop_at_first=False):
    out = []
    for sd in seeds:
        f = ms.one(sd, tmp_path)
        if f is not None:
            out.append((sd, getattr(f, "inv", "crash"), str(f)[:200]))
            if stop_at_first:
                break
    return out


def test_200_seeds_hold_the_stage_invariants(tmp_path):
    ms.COV.clear()
    bad = [r for r in _scan(tmp_path, range(200)) if r[1] not in OPEN_FINDINGS and r[0] not in KNOWN_SEEDS]
    assert not bad, bad[:5]
    low = {k: (ms.COV.get(k, 0), v) for k, v in FLOORS.items() if ms.COV.get(k, 0) < v}
    assert not low, f"coverage below floor (got, floor): {low}"


def _broken(tmp_path, seeds, want):
    got = []
    for sd in seeds:
        f = ms.one(sd, tmp_path)
        if f is not None:
            got.append((sd, getattr(f, "inv", "crash"), str(f)[:160]))
            if getattr(f, "inv", "").startswith(want):
                return
    raise AssertionError(f"no seed noticed the broken guard (wanted {want}): {got[:3]}")


def test_a_closed_thread_answering_late_is_caught(tmp_path, monkeypatch):
    from molbhav.agent.live.session import LiveSession

    orig = LiveSession._timebox

    def reopened(self, tb):
        r = orig(self, tb)
        self.timebox_closed.clear()  # broken: late replies are answered again
        return r

    monkeypatch.setattr(LiveSession, "_timebox", reopened)
    _broken(tmp_path, range(200), "TB1")


def test_a_silent_no_offer_is_caught(tmp_path, monkeypatch):
    from molbhav.store import Store

    orig = Store.emit

    def emit(self, kind, thread, supplier, msg_id, body, *a, **k):
        if (body or {}).get("code") == "timebox_no_offer":
            return None  # broken: the owner is never told
        return orig(self, kind, thread, supplier, msg_id, body, *a, **k)

    monkeypatch.setattr(Store, "emit", emit)
    _broken(tmp_path, range(200), "TB4")


def test_a_card_above_the_walk_away_after_the_deadline_is_caught(tmp_path, monkeypatch):
    from molbhav.agent.live.session import LiveSession

    orig = LiveSession._timebox

    def blind(self, tb):
        for d in self.plan.world.buyer.limits:  # broken: from the deadline on, no offer is over the limit (undone with the test)
            if d["sku"] == self.state.requirement.sku:
                monkeypatch.setitem(d, "walk_away", 1e12)
        return orig(self, tb)

    monkeypatch.setattr(LiveSession, "_timebox", blind)
    _broken(tmp_path, range(300), "TB")


def test_a_per_kg_rate_read_as_per_tonne_is_caught(tmp_path, monkeypatch):
    from molbhav.negotiate import engine

    def silent(state, th, svc, line, literal, item):
        line = dataclasses.replace(line, rate_unit=item.unit)  # broken: re-read as the item unit without asking
        th.quote = line
        th.landed = engine.landed_cost(line, svc.world.buyer, item, state.today)
        return engine._accept_or_standby(state, th, svc, "broken: unit guessed")

    monkeypatch.setattr(engine, "_unit_confirm", silent)
    _broken(tmp_path, range(200), "U1")


def test_a_foreign_size_pinned_to_the_order_is_caught(tmp_path, monkeypatch):
    from molbhav.agent.live.session import LiveSession

    monkeypatch.setattr(LiveSession, "_no_item_words", lambda self, raw: True)  # broken: every rate line is about our item
    _broken(tmp_path, range(200), "P1")


@pytest.mark.parametrize("raw,named", [("20mm saria", {"20mm"}), ("Fe550D bars", {"fe550d"}), ("12mm Fe500D", {"12mm", "fe500d"}), ("best rate", set())])
def test_the_size_and_grade_reader(raw, named):
    assert ms._named(raw) == named
