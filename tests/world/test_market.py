import json
from pathlib import Path

import pytest

from molbhav.world.market import points, reference_range

ROOT = Path(__file__).resolve().parents[2]


def test_every_point_is_dated_cited_and_ordered():
    d = json.loads((ROOT / "world/market/price_points.json").read_text())
    ids = [p["id"] for p in d["points"]]
    assert len(ids) == len(set(ids)) >= 20
    skus = {i["sku"] for i in json.loads((ROOT / "world/catalogue.json").read_text())}
    for p in d["points"]:
        assert p["date"].startswith("2026-") and p["url"].startswith("https://") and p["source"]
        assert p["place"] in ("Pune", "Mumbai") and p["gst"] in ("ex", "not_stated", "incl")
        assert p["kind"] in ("price", "trend", "forecast")
        assert p["sku"] is None or p["sku"] in skus
        if p["kind"] == "price" and p["low"] is not None:
            assert p["low"] <= p["high"] and (p["mid"] is None or p["low"] <= p["mid"] <= p["high"])
        if p["converted_from"]:
            assert "x 1000" in p["converted_from"]


def test_reference_ranges_and_unread_points_excluded_by_default():
    low, high, ids = reference_range("TMT-12-FE500D", "Pune", scope="trade")
    assert (low, high) == (54400, 55500) and ids
    assert reference_range("TMT-12-FE500D", "Mumbai", scope="trade")[:2] == (57000, 58500)
    assert all(p["read_in_full"] for p in points() if p["id"] in reference_range("CEM-ULTRATECH-PPC", "Pune", "not_stated")[2])
    assert any(not p["read_in_full"] for p in points())
    with pytest.raises(LookupError):
        reference_range("PIPE-PVC-25", "Pune")
