import json
from pathlib import Path

from molbhav.contracts import OutboundMessage
from molbhav.world.runtime import load_basket

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "world/scenarios/basket-dev"


def test_ten_baskets_two_items_each_with_ledger_expectations(monkeypatch):
    monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    ids = sorted(p.name for p in D.iterdir())
    assert len(ids) == 10
    langs = set()
    for sid in ids:
        sc = json.loads((D / sid / "scenario.json").read_text())
        lines = sc["requirement"]["lines"]
        assert len(lines) == 2 and len({ln["sku"] for ln in lines}) == 2
        langs.add(sc["requirement"]["lang"])
        h = json.loads((ROOT / "world/sim/expected" / f"{sid}.json").read_text())
        for ln in lines:  # an item nobody may sell under the owner's rules is declared, not silently missing
            assert h["cheapest_eligible_per_item"][ln["sku"]] or ln["sku"] in h["items_without_eligible_supplier"]
        stocked = {sku for s in h["suppliers"].values() for sku in s}
        assert stocked == {ln["sku"] for ln in lines}  # every item has a supplier
        assert 3 <= len(h["suppliers"]) <= 4 or len(h["suppliers"]) == 2
        for items in h["suppliers"].values():
            for e in items.values():
                assert e["complete"] and e["landed_per_owner_unit"] > 0
        blob = json.dumps(sc)
        assert "split_saves" not in blob and "landed_per" not in blob
    assert langs == {"en", "hinglish", "hi", "mr"}


def test_load_basket_gives_first_replies_and_per_item_sims_without_leaks(monkeypatch):
    monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    b = load_basket("basket-01-steel-cement")
    assert set(b["first_replies"]) == set(b["requirement"]["supplier_ids"])
    assert any(len([k for k in b["sims"] if k[0] == s]) == 2 for s in b["first_replies"])  # a supplier stocking both items
    sid, sku = next(iter(b["sims"]))
    m = b["sims"][(sid, sku)].reply(OutboundMessage(out_id="o", thread_id="T", supplier_id=sid, lang="en",
                                                    text="rate please", purpose="enquiry"), "2026-12-02T10:00:00+05:30")
    assert m.thread_id == "T" and m.kind in ("text", "pdf", "photo", "voice")
    visible = json.dumps({"requirement": b["requirement"], "first_replies": {k: str(v) for k, v in b["first_replies"].items()}},
                         ensure_ascii=False)
    import re

    wh = json.loads((ROOT / "world/sim/wide_hidden.json").read_text())
    base = json.loads((ROOT / "world/sim/suppliers_hidden.json").read_text())
    quotes = [q for h in list(base.values()) + list(wh["new_suppliers"].values()) for q in h["skus"].values()]
    floors = {f"{q['floor']:g}" for q in quotes if q["floor"] >= 1000}
    assert "persona" not in visible and "market_mid" not in visible
    for f in floors:
        assert not re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d])", visible), f
