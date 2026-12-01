import json

from molbhav.world.generate import generate


def test_generator_deterministic_and_labels_match_text(tmp_path):
    a = generate(3, 8, tmp_path / "a")
    b = generate(3, 8, tmp_path / "b")
    assert a == b
    n_text = 0
    for sid in a:
        la = (tmp_path / "a" / sid / "labels.json").read_text()
        assert la == (tmp_path / "b" / sid / "labels.json").read_text()
        for lab in json.loads(la):
            assert (tmp_path / "a" / sid / "inputs" / lab["file"]).exists()
            if lab["kind"] == "text":
                n_text += 1
                txt = (tmp_path / "a" / sid / "inputs" / lab["file"]).read_text()
                assert lab["lines"][0]["raw_item"] in txt
    assert n_text > 0


def test_negotiation_mode_hidden_expectations_stay_outside_scenarios(tmp_path):
    ids = generate(5, 8, tmp_path / "o", prefix="n", negotiation=True)
    hid = tmp_path / "o" / "_hidden_expected"
    assert sorted(p.stem for p in hid.glob("*.json")) == sorted(ids)
    for sid in ids:
        sc = json.loads((tmp_path / "o" / sid / "scenario.json").read_text())
        blob = json.dumps(sc)
        assert "floor" not in blob and "persona" not in blob
        assert {"blocked_suppliers", "must_ask_gst", "eligible_suppliers", "asserts"} <= set(
            sc["expected"])
    kinds = {json.loads((tmp_path / "o" / s / "labels.json").read_text())[0]["kind"] for s in ids}
    assert "text" in kinds


def test_dev_negotiation_scenarios_exist_and_runtime_loads_them():
    from pathlib import Path

    from molbhav.world.runtime import load_scenario

    root = Path(__file__).resolve().parents[2] / "world/scenarios"
    dev = sorted(p.name for p in root.glob("neg11-*"))
    assert len(dev) == 8
    s = load_scenario(dev[0])
    assert s["requirement"]["supplier_ids"] and s["sims"]
