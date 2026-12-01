import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W = ROOT / "world"


def load(p):
    return json.loads((W / p).read_text())


def test_catalogue_and_limits_consistent():
    cat = load("catalogue.json")
    skus = {i["sku"] for i in cat}
    assert 25 <= len(cat) <= 35 and len(skus) == len(cat)
    lim = {l["sku"]: l for l in load("buyer.json")["limits"]}
    assert set(lim) == skus
    for l in lim.values():
        assert 0 < l["target"] < l["walk_away"]


def test_tmt_rod_weight_matches_is1786():
    cat = {i["sku"]: i for i in load("catalogue.json")}
    assert abs(cat["TMT-12-FE500D"]["to_unit"]["rod"] * 1000 - 10.656) < 0.01  # 0.888 kg/m x 12 m


def test_suppliers_match_history():
    sup = load("suppliers.json")
    hist = load("history.json")
    assert 8 <= len(sup) <= 10
    for s in sup:
        n = sum(o["supplier_id"] == s["supplier_id"] for o in hist)
        assert s["past_orders"] == n
    assert any(s["past_orders"] == 0 for s in sup)  # strangers exist
    assert {s["lang"] for s in sup} >= {"hi", "mr", "hinglish", "en"}


def test_labelled_inputs():
    sc = W / "scenarios/s00-labelled"
    labels = json.loads((sc / "labels.json").read_text())
    skus = {i["sku"] for i in load("catalogue.json")}
    sids = {s["supplier_id"] for s in load("suppliers.json")}
    kinds = {}
    for l in labels:
        assert (sc / "inputs" / l["file"]).stat().st_size > 0
        assert l["supplier_id"] in sids and l["synthetic"] is True
        kinds[l["kind"]] = kinds.get(l["kind"], 0) + 1
        for ln in l["lines"]:
            assert ln["sku"] is None or ln["sku"] in skus
            assert ln["rate"] is not None
        if l["kind"] == "text":
            text = (sc / "inputs" / l["file"]).read_text().strip()
            for sp in l["spans"].values():
                assert text[sp["start"]:sp["end"]] == sp["text"]
    assert kinds == {"text": 9, "pdf": 4, "photo": 4, "voice": 4}
    hard = {t for l in labels for t in l["tags"]}
    assert {"gst_not_stated", "freight_extra_actual", "rate_per_kg_for_tonne_item",
            "price_changes_in_thread", "ambiguous_item", "prompt_injection"} <= hard
