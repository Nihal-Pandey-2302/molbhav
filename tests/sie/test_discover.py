import json

import numpy as np

from molbhav.sie import discover as d


class Fake:
    """bge-m3 stand-in: a vector per text from its words; reranker: saturated 1.0 for every candidate."""

    def encode(self, model, texts, output_types=None, is_query=None):
        vocab = ["tmt", "cement", "tile"]
        return [{"dense": [float(t.lower().count(w)) + 0.01 for w in vocab]} for t in ([texts] if isinstance(texts, str) else texts)]

    def score(self, model, query, texts):
        return {"scores": [{"item_id": str(i), "score": 1.0} for i in range(len(texts))]}


def world(tmp_path):
    (tmp_path / "catalogue.json").write_text(json.dumps([
        {"sku": "TMT-12", "name": "TMT bar 12 mm", "aliases": ["12 sutta saria"]},
        {"sku": "CEM", "name": "PPC cement bag", "aliases": []}]))  # fmt: skip
    (tmp_path / "suppliers.json").write_text(json.dumps([
        {"supplier_id": "S1", "name": "A Steel", "city": "Pune", "lang": "hi", "on_time_rate": 0.9},
        {"supplier_id": "S2", "name": "B Steel", "city": "Pune", "lang": "mr", "on_time_rate": 0.8},
        {"supplier_id": "S3", "name": "C Cement", "city": "Pune", "lang": "en", "on_time_rate": 1.0}]))  # fmt: skip
    (tmp_path / "history.json").write_text(json.dumps([
        {"order_id": "H1", "date": "2026-10-01", "supplier_id": "S2", "lines": [{"sku": "TMT-12"}]},
        {"order_id": "H2", "date": "2026-11-01", "supplier_id": "S2", "lines": [{"sku": "TMT-12"}]}]))  # fmt: skip
    return tmp_path


def test_ranks_by_stock_then_history_with_a_reason_from_records(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_DISCOVER_CACHE", str(tmp_path / "cache"))
    w = world(tmp_path)
    out = d.discover("2 tonne TMT bars", w, stock={"TMT-12": ["S1", "S2"], "CEM": ["S3"]}, skus=["TMT-12"], client=Fake())
    assert [r["supplier_id"] for r in out[:2]] == ["S2", "S1"]  # S2 has sold it to the owner twice
    assert out[0]["reason"].startswith("bought TMT bar 12 mm from them 2 times (last 2026-11-01)")
    assert out[1]["reason"].startswith("stocks TMT bar 12 mm") and out[1]["stocks_request"] is True
    assert out[2]["supplier_id"] == "S3" and out[2]["stocks_request"] is False
    assert "no record of the requested item" in out[2]["reason"]


def test_setting(monkeypatch):
    monkeypatch.delenv("MOLBHAV_DISCOVERY", raising=False)
    assert not d.enabled()
    monkeypatch.setenv("MOLBHAV_DISCOVERY", "on")
    assert d.enabled()
    assert np.isclose(1, 1)


def test_a_supplier_at_the_site_beats_one_in_another_city(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_DISCOVER_CACHE", str(tmp_path / "cache"))
    w = world(tmp_path)
    (w / "suppliers.json").write_text(json.dumps([
        {"supplier_id": "S1", "name": "A Steel", "city": "Mumbai (Vashi)", "lang": "hi", "on_time_rate": 1.0},
        {"supplier_id": "S2", "name": "B Steel", "city": "Pune (Hadapsar)", "lang": "mr", "on_time_rate": 0.9}]))  # fmt: skip
    out = d.discover("2 tonne TMT bars to the Hadapsar site", w, stock={"TMT-12": ["S1", "S2"]}, skus=["TMT-12"], client=Fake())
    assert [r["supplier_id"] for r in out] == ["S2", "S1"]
    assert out[0]["reason"].startswith("Hadapsar, same area as the site") and out[1]["distance_km"] > 100
