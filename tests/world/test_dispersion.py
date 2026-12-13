import json
from pathlib import Path

from molbhav.world import build_dispersion as bd


def test_summary_is_computed_from_rows_and_example_reorders():
    out = bd.build()
    for k, pts in (("tmt_12mm_fe500d_per_tonne", out["series"]["tmt"]), ("cement_opc53_per_50kg_bag", out["series"]["cement_opc53"])):
        mids = sorted(p["mid"] for p in pts)
        s = out["summary"][k]
        assert (s["min"], s["max"]) == (mids[0], mids[-1])
        assert s["spread_pct_of_median"] == round(100 * (mids[-1] - mids[0]) / s["median"], 1)
        assert all(p["url"].startswith("https://") and p["date"] >= "2026-11" for p in pts)
    assert out["landed_cost_example"]["headline_winner_differs_from_landed_winner"]
    assert not any("indiamart" in p["url"] or "civilinfo" in p["url"] for v in out["series"].values() for p in v)


def test_committed_file_matches_script():
    f = Path(bd.ROOT / "world/market/dispersion-2026-12.json")
    assert json.loads(f.read_text()) == json.loads(json.dumps(bd.build(), ensure_ascii=False))
