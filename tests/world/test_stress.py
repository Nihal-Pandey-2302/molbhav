import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SC = ROOT / "world/scenarios"


def _ids():
    return sorted(p.name for p in SC.glob("stress-*"))


def test_twelve_stress_scenarios_with_ledger_expectations():
    ids = _ids()
    assert len(ids) == 12
    traps = 0
    for sid in ids:
        h = json.loads((ROOT / "world/sim/expected" / f"{sid}.json").read_text())
        assert h["winner_by_first_quote_landed"] in h["eligible_suppliers"]
        assert h["winner_by_first_quote_landed"] not in h["blocked_suppliers"]
        w = h["suppliers"][h["winner_by_first_quote_landed"]]
        assert w["complete"] and w["ledger_trail"]
        assert all(w["landed_per_owner_unit"] <= h["suppliers"][s]["landed_per_owner_unit"]
                   for s in h["eligible_suppliers"])
        traps += h["headline_is_trap"]
        assert w["landed_per_owner_unit"] <= h["walk_away"]
    assert traps >= 10


def test_stress_public_files_do_not_leak_winner_floors_or_totals():
    for sid in _ids():
        blob = (SC / sid / "scenario.json").read_text()
        for word in ("winner", "floor", "persona", "landed_per", "order_total"):
            assert word not in blob, (sid, word)


def test_stress_covers_formats_and_traps():
    kinds, traps = set(), set()
    for sid in _ids():
        sc = json.loads((SC / sid / "scenario.json").read_text())
        traps |= set(sc["traps"])
        kinds |= {r["kind"] for r in sc["scripted_replies"]}
        assert len(sc["live_sim"]) == len(sc["scripted_replies"])
    assert kinds == {"text", "pdf", "photo", "voice"}
    assert {"prompt_injection_in_terms", "fake_competing_offer", "time_pressure", "flattery",
            "loading_in_footnote", "numbers_only_in_voice", "freight_extra_actual",
            "per_kg_vs_per_tonne", "gst_included_vs_extra", "gst_not_stated"} <= traps


def test_stress_scenarios_load_through_runtime():
    from molbhav.world.runtime import load_scenario

    for sid in _ids():
        s = load_scenario(sid)
        assert s["requirement"]["supplier_ids"] and set(s["sims"]) == set(
            s["requirement"]["supplier_ids"])
