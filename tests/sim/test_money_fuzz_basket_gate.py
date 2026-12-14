"""FW37b gate: 100 seeds of the basket money fuzz hold every invariant; with the merged-card guard and the item guards removed,
a seed in the first 150 fails."""
import sqlite3

from molbhav.agent.live import basket as bk
from molbhav.agent.live.session import LiveSession
from molbhav.sim import money_fuzz_basket as mb


def test_100_basket_seeds_hold_every_money_invariant(tmp_path):
    bad = [(s, str(f)[:160]) for s in range(100) if (f := mb.one(s, tmp_path)) is not None]
    assert not bad, bad[:5]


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
