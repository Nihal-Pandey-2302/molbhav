import importlib.util
import json
from pathlib import Path

import pytest

from molbhav.world.generate import generate

needs_piper = pytest.mark.skipif(
    importlib.util.find_spec("piper") is None,
    reason="piper-tts not installed (uv sync --group world)")



@needs_piper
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


@needs_piper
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


@needs_piper
def test_holdout_seed_from_env_never_appears_in_output(tmp_path, monkeypatch, capsys):
    import os

    from molbhav.cli import main

    seed = "987654321"
    monkeypatch.setenv("MOLBHAV_HOLDOUT_SEED", seed)
    out = tmp_path / "ho"
    assert main(["world", "generate", "--n", "3", "--prefix", "h", "--negotiation",
                 "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert seed not in printed
    ids = printed.split()
    assert len(ids) == 3
    for sid in ids:
        assert (out / sid / "scenario.json").exists()
    for root, _dirs, files in os.walk(out):
        assert seed not in root
        for f in files:
            assert seed not in f
            if f.endswith(".json"):
                assert seed not in (Path(root) / f).read_text()


def test_generate_without_seed_or_env_fails(monkeypatch, tmp_path):
    from molbhav.cli import main

    monkeypatch.delenv("MOLBHAV_HOLDOUT_SEED", raising=False)
    assert main(["world", "generate", "--n", "1", "--out", str(tmp_path)]) == 2
