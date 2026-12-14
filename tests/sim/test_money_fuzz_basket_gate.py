"""FW37b gate: 100 seeds of the basket money fuzz hold every invariant; with the merged-card guard and the item guards removed,
a seed in the first 150 fails."""
import sqlite3

from molbhav.agent.live import basket as bk
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz_basket as mb

FLOORS = {"merged_cards": 50, "cards_approved_live": 50, "cards_voided": 50, "accepts_sent": 30, "partial_release_seeds": 1}


def test_100_basket_seeds_hold_every_money_invariant(tmp_path):
    mb.COV.clear()
    bad = [(s, str(f)[:160]) for s in range(100) if (f := mb.one(s, tmp_path)) is not None]
    assert not bad, bad[:5]
    low = {k: (mb.COV.get(k, 0), v) for k, v in FLOORS.items() if mb.COV.get(k, 0) < v}  # FW40 b11
    assert not low, f"coverage below floor (got, floor): {low}"


def test_the_basket_fuzz_notices_removed_guards(tmp_path, monkeypatch):
    def lax(self, entry, decision):  # the merged card releases every item order, matching or not
        for ch in entry["children"]:
            if ch["po"]:
                c = sqlite3.connect(str(ch["dir"] / "run.db"), timeout=30)
                with c:
                    c.execute("insert or ignore into approvals values(?,?,?,?,?,?)", (ch["run_id"], ch["po"]["po_id"], "po", decision, "t", "human"))
                c.close()
        return True

    monkeypatch.setattr(bk.BasketSession, "_decide_children", lax)
    monkeypatch.setattr(LiveSession, "_po_version", lambda self, po: "same")
    monkeypatch.setattr(LiveSession, "_po_problems", lambda self, po: [])
    assert any(mb.one(s, tmp_path) is not None for s in range(150)), "no seed noticed the removed guards"


def test_a_basket_with_the_same_sku_twice_can_be_approved_and_sends_both_accepts(tmp_path):
    d = tmp_path / "same"
    d.mkdir()
    b = mb.BRig(d, [2.0, 3.0], [mb.SKUS[0], mb.SKUS[0]])
    for r in b.rigs:
        r.feed("S10", [r.line("S10", 52000.0)], "52000 per tonne")
        r.feed("S10", [], "ok done", intent="accept")
        r.s._maybe_raise(force=True)
        b.pump()
    entry = next(iter(b.parent.merged.values()))
    b.parent.store.db.execute("insert or ignore into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                              (b.parent.run_id, entry["po"]["po_id"], "po", "approve", "t"))
    b.parent.store.db.commit()
    b.pump()
    mb.release_children(b, [{} for _ in b.rigs])
    sent = [x for r in b.rigs for x in r.s.store.messages_in_order() if x["direction"] == "out" and x["body"].get("purpose") == "accept"]
    assert len(sent) == 2
