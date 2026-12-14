"""FW40 b8/b9: the basket fuzz's B1 compares the merged card's figures with the item orders' (a card whose lines were altered but still
sum right is caught), and an approved card's licence ends when one of its orders is voided."""
from types import SimpleNamespace

from molbhav.agent.live import basket as bk
from molbhav.sim import money_fuzz_basket as mb


def test_b1_catches_a_card_whose_line_figures_differ_but_sum_to_the_total(tmp_path, monkeypatch):
    real = bk.BasketSession._merge

    def skewed(self):
        out = real(self)
        for e in out:
            lines = [dict(ln) for ln in e["po"]["lines"]]
            if len(lines) >= 2:  # move 500 from one line to another: the total is unchanged, the figures are wrong
                lines[0]["landed_total"] = round(float(lines[0]["landed_total"]) + 500.0, 2)
                lines[1]["landed_total"] = round(float(lines[1]["landed_total"]) - 500.0, 2)
                e["po"]["lines"] = lines
        return out

    monkeypatch.setattr(bk.BasketSession, "_merge", skewed)
    found = [(s, f) for s in range(120) if (f := mb.one(s, tmp_path)) is not None and getattr(f, "inv", None) == "B1"]
    assert found, "no seed noticed a merged card whose lines are not the item orders' lines"


def test_a_voided_order_ends_the_card_licence():
    dec = [{"action": "po_superseded", "po_id": "o2"}]
    rig = SimpleNamespace(events=lambda kind: dec if kind == "decision" else [])
    b = SimpleNamespace(rigs=[rig], approved_cards=[{"r1": "o1", "r2": "o2"}, {"r1": "o9"}])
    mb.shrink_licences(b)
    assert b.approved_cards == [{"r1": "o9"}]
